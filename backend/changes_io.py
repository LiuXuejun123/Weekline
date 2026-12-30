from __future__ import annotations

import csv
import io
from typing import Any

from sqlalchemy.orm import Session, joinedload

from jira_sync import filter_zz_keys, format_jira_issues, parse_jira_issues
from models import Baseline, MergeRequest, Node

EXPORT_HEADERS = [
    "基线名称",
    "软件版本号",
    "硬件版本号",
    "发版时间",
    "MR标题",
    "目标分支",
    "关联仓库",
    "负责人",
    "MR连接",
    "关联问题单号",
    "Jira问题单号",
    "Jira问题",
    "CI状态",
    "点赞",
    "状态",
]

STATUS_LABEL = {
    "pending_review": "待 Review",
    "review_done": "Review 完成",
    "merged": "合入完成",
}
STATUS_VALUE = {value: key for key, value in STATUS_LABEL.items()}


def change_rows(db: Session, node_id: int | None = None) -> list[dict[str, str]]:
    query = (
        db.query(MergeRequest)
        .options(joinedload(MergeRequest.node).joinedload(Node.baseline))
        .order_by(MergeRequest.node_id, MergeRequest.id)
    )
    if node_id is not None:
        query = query.filter(MergeRequest.node_id == node_id)
    rows = []
    for mr in query.all():
        node = mr.node
        baseline = node.baseline if node else None
        rows.append(
            {
                "基线名称": baseline.name if baseline else "",
                "软件版本号": node.software_version if node else "",
                "硬件版本号": node.hardware_version if node else "",
                "发版时间": (node.release_date or "TBD") if node else "",
                "MR标题": mr.title or mr.content,
                "目标分支": mr.target_branch,
                "关联仓库": mr.repo_name,
                "负责人": mr.owner or mr.people,
                "MR连接": mr.url,
                "关联问题单号": mr.related_issues,
                "Jira问题单号": filter_zz_keys(mr.jira_keys),
                "Jira问题": format_jira_issues(parse_jira_issues(mr.jira_issues)),
                "CI状态": mr.pipeline_status,
                "点赞": "是" if mr.liked else "否",
                "状态": STATUS_LABEL.get(mr.status, mr.status),
            }
        )
    return rows


def export_csv(db: Session, node_id: int | None = None) -> str:
    buffer = io.StringIO()
    buffer.write("\ufeff")
    writer = csv.DictWriter(buffer, fieldnames=EXPORT_HEADERS)
    writer.writeheader()
    for row in change_rows(db, node_id):
        writer.writerow(row)
    return buffer.getvalue()


def _find_node(db: Session, baseline_name: str, software_version: str) -> Node | None:
    return (
        db.query(Node)
        .join(Baseline)
        .filter(Baseline.name == baseline_name, Node.software_version == software_version)
        .first()
    )


def import_csv(db: Session, content: str, default_node_id: int | None = None) -> dict[str, Any]:
    text = content.lstrip("\ufeff")
    reader = csv.DictReader(io.StringIO(text))
    created = 0
    skipped = 0
    errors: list[str] = []
    for index, raw in enumerate(reader, start=2):
        row = {str(key).strip(): (value or "").strip() for key, value in raw.items() if key}
        title = row.get("MR标题") or row.get("title") or ""
        url = row.get("MR连接") or row.get("url") or ""
        if not title and not url:
            skipped += 1
            continue
        node = None
        if default_node_id is not None:
            node = db.get(Node, default_node_id)
        if node is None:
            node = _find_node(db, row.get("基线名称", ""), row.get("软件版本号", ""))
        if node is None:
            errors.append(f"第 {index} 行找不到对应节点")
            continue
        jira_summary = row.get("Jira问题") or ""
        db.add(
            MergeRequest(
                node_id=node.id,
                title=title,
                content=title,
                owner=row.get("负责人", ""),
                people=row.get("负责人", ""),
                target_branch=row.get("目标分支", ""),
                repo_name=row.get("关联仓库", ""),
                url=url,
                related_issues=row.get("关联问题单号", ""),
                jira_keys=filter_zz_keys(row.get("Jira问题单号", "")),
                jira_issues=jira_summary,
                status="pending_review",
            )
        )
        created += 1
    db.commit()
    return {"created": created, "skipped": skipped, "errors": errors}
