from __future__ import annotations

import json
import re
from typing import Any

import httpx
from sqlalchemy.orm import Session

from gitlab_sync import get_setting, mask_token

JIRA_KEY_RE = re.compile(r"\b([A-Z][A-Z0-9]+-\d+)\b")


def is_zz_key(key: str) -> bool:
    return (key or "").strip().upper().startswith("ZZ")


def filter_zz_keys(keys_text: str) -> str:
    found: list[str] = []
    for item in (keys_text or "").replace("，", ",").split(","):
        key = item.strip()
        if key and is_zz_key(key) and key not in found:
            found.append(key)
    return ", ".join(found)


def extract_jira_keys(*texts: str) -> str:
    found: list[str] = []
    for text in texts:
        for item in JIRA_KEY_RE.findall(text or ""):
            if is_zz_key(item) and item not in found:
                found.append(item)
    return ", ".join(found)


def parse_jira_issues(raw: str) -> list[dict[str, str]]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
        if isinstance(data, list):
            return [item for item in data if is_zz_key(str(item.get("key") or ""))]
    except json.JSONDecodeError:
        pass
    return [{"key": "", "summary": raw, "status": "", "url": ""}]


def format_jira_issues(items: list[dict[str, str]]) -> str:
    parts = []
    for item in items:
        key = item.get("key") or ""
        summary = item.get("summary") or ""
        status = item.get("status") or ""
        label = " ".join(part for part in (key, summary) if part)
        if status:
            label = f"{label}（{status}）" if label else status
        if label:
            parts.append(label)
    return "；".join(parts)


def jira_auth(db: Session) -> tuple[str, str, str]:
    return (
        get_setting(db, "jira_url").rstrip("/"),
        get_setting(db, "jira_username"),
        get_setting(db, "jira_password"),
    )


async def test_jira(jira_url: str, username: str, password: str) -> dict[str, Any]:
    base = jira_url.rstrip("/")
    async with httpx.AsyncClient(timeout=15.0, verify=False) as client:
        resp = await client.get(f"{base}/rest/api/2/myself", auth=(username, password))
        if resp.status_code >= 400:
            resp = await client.get(f"{base}/rest/api/3/myself", auth=(username, password))
        if resp.status_code >= 400:
            return {"ok": False, "message": f"Jira 返回 {resp.status_code}: {resp.text[:200]}"}
        data = resp.json()
        name = data.get("displayName") or data.get("name") or username
        return {"ok": True, "message": f"已连接：{name}"}


async def fetch_issue(client: httpx.AsyncClient, base: str, username: str, password: str, key: str) -> dict[str, str]:
    for api in ("2", "3"):
        resp = await client.get(
            f"{base}/rest/api/{api}/issue/{key}",
            params={"fields": "summary,status,assignee"},
            auth=(username, password),
        )
        if resp.status_code < 400:
            data = resp.json()
            fields = data.get("fields") or {}
            status = fields.get("status") or {}
            return {
                "key": data.get("key") or key,
                "summary": fields.get("summary") or "",
                "status": status.get("name") or "",
                "url": f"{base}/browse/{data.get('key') or key}",
            }
    raise RuntimeError(f"{key} 查询失败")


async def resolve_jira_issues(db: Session, keys_text: str) -> str:
    keys = [item.strip() for item in filter_zz_keys(keys_text).split(",") if item.strip()]
    if not keys:
        return ""
    base, username, password = jira_auth(db)
    if not (base and username and password):
        return json.dumps(
            [{"key": key, "summary": "尚未配置 Jira", "status": "", "url": ""} for key in keys],
            ensure_ascii=False,
        )

    items: list[dict[str, str]] = []
    async with httpx.AsyncClient(timeout=20.0, verify=False) as client:
        for key in keys:
            try:
                items.append(await fetch_issue(client, base, username, password, key))
            except Exception as exc:  # noqa: BLE001
                items.append({"key": key, "summary": str(exc)[:120], "status": "查询失败", "url": f"{base}/browse/{key}"})
    return json.dumps(items, ensure_ascii=False)


def jira_settings_out(db: Session) -> dict[str, Any]:
    password = get_setting(db, "jira_password")
    return {
        "jira_url": get_setting(db, "jira_url"),
        "jira_username": get_setting(db, "jira_username"),
        "jira_password_set": bool(password),
        "jira_password_masked": mask_token(password),
    }
