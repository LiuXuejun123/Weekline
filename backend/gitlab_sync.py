from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from urllib.parse import quote, urlparse

import httpx
from sqlalchemy.orm import Session

from models import MergeRequest, Setting

MR_URL_RE = re.compile(
    r"^(?P<base>https?://[^/]+)/(?P<project>.+?)/-?/merge_requests/(?P<iid>\d+)/?$",
    re.IGNORECASE,
)
ISSUE_RE = re.compile(r"(?:#|issues/)(\d+)", re.IGNORECASE)


def get_setting(db: Session, key: str, default: str = "") -> str:
    row = db.get(Setting, key)
    return row.value if row and row.value is not None else default


def set_setting(db: Session, key: str, value: str) -> None:
    row = db.get(Setting, key)
    if row:
        row.value = value
    else:
        db.add(Setting(key=key, value=value))


def mask_token(token: str) -> str:
    if not token:
        return ""
    if len(token) <= 8:
        return "*" * len(token)
    return token[:4] + "*" * (len(token) - 8) + token[-4:]


def parse_mr_url(url: str) -> dict[str, Any] | None:
    if not url:
        return None
    cleaned = url.strip()
    match = MR_URL_RE.match(cleaned)
    if not match:
        parsed = urlparse(cleaned)
        path = parsed.path or ""
        loose = re.search(r"/(.+?)/-/merge_requests/(\d+)", path)
        if not loose:
            loose = re.search(r"/(.+?)/merge_requests/(\d+)", path)
        if not loose or not parsed.scheme or not parsed.netloc:
            return None
        return {
            "base": f"{parsed.scheme}://{parsed.netloc}",
            "project": loose.group(1).strip("/"),
            "iid": int(loose.group(2)),
        }
    return {
        "base": match.group("base"),
        "project": match.group("project").strip("/"),
        "iid": int(match.group("iid")),
    }


def extract_issues(*texts: str) -> str:
    found: list[str] = []
    for text in texts:
        for item in ISSUE_RE.findall(text or ""):
            label = f"#{item}"
            if label not in found:
                found.append(label)
    return ", ".join(found)


def owner_from_mr(mr: dict[str, Any]) -> str:
    assignees = mr.get("assignees") or []
    if assignees and isinstance(assignees[0], dict) and assignees[0].get("name"):
        return assignees[0]["name"]
    assignee = mr.get("assignee") or {}
    if isinstance(assignee, dict) and assignee.get("name"):
        return assignee["name"]
    author = mr.get("author") or {}
    return author.get("name") or ""


def gitlab_headers(token: str) -> dict[str, str]:
    return {"PRIVATE-TOKEN": token, "Accept": "application/json"}


LIKE_NAMES = {"thumbsup", "+1", "thumbs_up", "thumbup"}


def pipeline_status_from_mr(mr: dict[str, Any]) -> str:
    for key in ("head_pipeline", "pipeline"):
        item = mr.get(key) or {}
        if isinstance(item, dict) and item.get("status"):
            return str(item.get("status") or "")
    return ""


def likes_from_awards(awards: list[Any] | None) -> list[str]:
    names: list[str] = []
    for item in awards or []:
        if not isinstance(item, dict):
            continue
        if (item.get("name") or "").lower() not in LIKE_NAMES:
            continue
        user = item.get("user") or {}
        name = ""
        if isinstance(user, dict):
            name = user.get("name") or user.get("username") or ""
        if name and name not in names:
            names.append(name)
    return names


def map_mr_status(mr: dict[str, Any], liked: bool = False) -> str:
    state = (mr.get("state") or "").lower()
    if state == "merged":
        return "merged"
    return "review_done" if liked else "pending_review"


def people_from_mr(mr: dict[str, Any]) -> str:
    names: list[str] = []
    author = mr.get("author") or {}
    if author.get("name"):
        names.append(f"作者:{author['name']}")
    for key, prefix in (("reviewers", "Review"), ("assignees", "指派")):
        for person in mr.get(key) or []:
            name = person.get("name") if isinstance(person, dict) else None
            if name:
                label = f"{prefix}:{name}"
                if label not in names:
                    names.append(label)
    return " / ".join(names)


async def test_gitlab(gitlab_url: str, token: str) -> dict[str, Any]:
    base = gitlab_url.rstrip("/")
    async with httpx.AsyncClient(timeout=15.0, verify=False) as client:
        resp = await client.get(f"{base}/api/v4/user", headers=gitlab_headers(token))
        if resp.status_code >= 400:
            return {"ok": False, "message": f"GitLab 返回 {resp.status_code}: {resp.text[:200]}"}
        data = resp.json()
        return {"ok": True, "message": f"已连接：{data.get('name') or data.get('username')}"}


async def fetch_mr(
    client: httpx.AsyncClient, base: str, token: str, project: str, iid: int
) -> tuple[dict[str, Any], list[Any], str]:
    encoded = quote(project, safe="")
    headers = gitlab_headers(token)
    mr_resp = await client.get(f"{base}/api/v4/projects/{encoded}/merge_requests/{iid}", headers=headers)
    mr_resp.raise_for_status()
    mr = mr_resp.json()

    awards: list[Any] = []
    try:
        award_resp = await client.get(
            f"{base}/api/v4/projects/{encoded}/merge_requests/{iid}/award_emoji",
            headers=headers,
        )
        if award_resp.status_code < 400:
            data = award_resp.json()
            if isinstance(data, list):
                awards = data
    except httpx.HTTPError:
        awards = []

    pipeline_status = pipeline_status_from_mr(mr)
    if not pipeline_status:
        try:
            pipe_resp = await client.get(
                f"{base}/api/v4/projects/{encoded}/merge_requests/{iid}/pipelines",
                headers=headers,
            )
            if pipe_resp.status_code < 400:
                pipes = pipe_resp.json()
                if isinstance(pipes, list) and pipes and isinstance(pipes[0], dict):
                    pipeline_status = str(pipes[0].get("status") or "")
        except httpx.HTTPError:
            pipeline_status = pipeline_status or ""
    return mr, awards, pipeline_status


async def sync_one(db: Session, item: MergeRequest, default_base: str, token: str) -> None:
    parsed = parse_mr_url(item.url)
    project = item.gitlab_project or (parsed["project"] if parsed else "")
    iid = item.gitlab_iid or (parsed["iid"] if parsed else None)
    base = (parsed["base"] if parsed else default_base).rstrip("/")
    if not (base and token and project and iid):
        item.sync_error = "缺少 GitLab 地址、Token 或 MR 链接"
        return

    try:
        async with httpx.AsyncClient(timeout=20.0, verify=False) as client:
            mr, awards, pipeline_status = await fetch_mr(client, base, token, project, int(iid))
        liked_names = likes_from_awards(awards)
        liked = bool(liked_names) or int(mr.get("upvotes") or 0) > 0
        item.gitlab_project = project
        item.gitlab_iid = int(iid)
        item.title = mr.get("title") or item.title
        item.content = mr.get("title") or item.content
        item.people = people_from_mr(mr) or item.people
        item.owner = owner_from_mr(mr) or item.owner
        item.target_branch = mr.get("target_branch") or item.target_branch
        item.pipeline_status = pipeline_status
        item.liked = 1 if liked else 0
        item.liked_by = ", ".join(liked_names)
        item.related_issues = extract_issues(mr.get("title") or "", mr.get("description") or "") or item.related_issues
        from jira_sync import extract_jira_keys, filter_zz_keys, resolve_jira_issues

        extracted = extract_jira_keys(mr.get("title") or "", mr.get("description") or "")
        item.jira_keys = extracted or filter_zz_keys(item.jira_keys)
        if item.jira_keys:
            item.jira_issues = await resolve_jira_issues(db, item.jira_keys)
        else:
            item.jira_issues = ""
        item.url = mr.get("web_url") or item.url
        item.status = map_mr_status(mr, liked)
        item.last_synced_at = datetime.utcnow()
        item.sync_error = ""
    except Exception as exc:  # noqa: BLE001
        item.sync_error = str(exc)[:280]
        item.last_synced_at = datetime.utcnow()


async def sync_all(db: Session) -> dict[str, Any]:
    gitlab_url = get_setting(db, "gitlab_url")
    token = get_setting(db, "gitlab_token")
    items = db.query(MergeRequest).filter(MergeRequest.url != "").all()
    if not items:
        set_setting(db, "last_sync_at", datetime.utcnow().isoformat(timespec="seconds"))
        set_setting(db, "last_sync_message", "没有需要同步的 MR")
        db.commit()
        return {"synced": 0, "failed": 0, "message": "没有需要同步的 MR"}
    if not token:
        set_setting(db, "last_sync_message", "尚未配置 GitLab Token")
        db.commit()
        return {"synced": 0, "failed": len(items), "message": "尚未配置 GitLab Token"}

    synced = 0
    failed = 0
    for item in items:
        await sync_one(db, item, gitlab_url, token)
        if item.sync_error:
            failed += 1
        else:
            synced += 1
    message = f"同步完成：成功 {synced}，失败 {failed}"
    set_setting(db, "last_sync_at", datetime.utcnow().isoformat(timespec="seconds"))
    set_setting(db, "last_sync_message", message)
    db.commit()
    return {"synced": synced, "failed": failed, "message": message}
