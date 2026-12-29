from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session, joinedload

from db import Base, SessionLocal, engine, get_db
from changes_io import export_csv, import_csv
from gitlab_sync import (
    get_setting,
    mask_token,
    parse_mr_url,
    set_setting,
    sync_all,
    sync_one,
    test_gitlab,
)
from jira_sync import extract_jira_keys, jira_settings_out, resolve_jira_issues, test_jira
from models import Baseline, Connection, MergeRequest, Node
from schemas import (
    BaselineIn,
    BaselineOut,
    BaselineUpdate,
    BranchOutIn,
    ConnectionIn,
    ConnectionOut,
    MergeRequestIn,
    MergeRequestOut,
    MergeRequestUpdate,
    NodeIn,
    NodeOut,
    NodeUpdate,
    SettingsIn,
    SettingsOut,
    TimelineOut,
)
from seed import seed_if_empty

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
VALID_MR_STATUS = {"pending_review", "review_done", "merged"}
VALID_CONN_KIND = {"branch_out", "merge_in"}


def backfill_demo_changes(db: Session) -> None:
    samples = {
        "感知模型 5.1 合入": {
            "owner": "张工",
            "target_branch": "release/asd-5.0",
            "jira_keys": "ASD-128, ASD-141",
            "jira_issues": '[{"key":"ASD-128","summary":"感知模型 5.1 漏检问题","status":"处理中","url":""},{"key":"ASD-141","summary":"夜间场景召回不足","status":"待验证","url":""}]',
        },
        "规划控制策略更新": {
            "owner": "王工",
            "target_branch": "release/asd-5.0",
            "jira_keys": "ASD-133",
            "jira_issues": '[{"key":"ASD-133","summary":"路口博弈策略更新","status":"已解决","url":""}]',
        },
        "诊断日志格式统一": {
            "owner": "陈工",
            "target_branch": "release/asd-5.0",
            "jira_keys": "ASD-119",
            "jira_issues": '[{"key":"ASD-119","summary":"诊断日志字段不统一","status":"关闭","url":""}]',
        },
    }
    changed = False
    for title, values in samples.items():
        rows = db.query(MergeRequest).filter(MergeRequest.title == title).all()
        for row in rows:
            if row.jira_keys:
                continue
            for key, value in values.items():
                setattr(row, key, value)
            changed = True
    if changed:
        db.commit()


def node_to_out(node: Node) -> NodeOut:
    data = NodeOut.model_validate(node)
    data.is_tbd = bool(node.is_tbd)
    data.merge_requests = [MergeRequestOut.model_validate(mr) for mr in node.merge_requests]
    return data


def sort_baseline_nodes(db: Session, baseline_id: int) -> None:
    nodes = db.query(Node).filter(Node.baseline_id == baseline_id).all()
    dated = [n for n in nodes if n.release_date]
    undated = [n for n in nodes if not n.release_date]
    dated.sort(key=lambda n: (n.release_date or "", n.freeze_date or "", n.id))
    undated.sort(key=lambda n: n.id)
    # Dates themselves stay as entered; ordering is derived at query time.
    _ = dated + undated


async def poll_loop():
    while True:
        interval = 120
        db = SessionLocal()
        try:
            interval = int(get_setting(db, "poll_interval_seconds", "120") or 120)
            token = get_setting(db, "gitlab_token")
            if token:
                await sync_all(db)
        except Exception:
            db.rollback()
        finally:
            db.close()
        await asyncio.sleep(max(30, interval))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        columns = [row[1] for row in conn.execute(text("PRAGMA table_info(baselines)"))]
        if "project_name" not in columns:
            conn.execute(text("ALTER TABLE baselines ADD COLUMN project_name VARCHAR(300) DEFAULT ''"))
        mr_columns = [row[1] for row in conn.execute(text("PRAGMA table_info(merge_requests)"))]
        for column, ddl in (
            ("owner", "ALTER TABLE merge_requests ADD COLUMN owner VARCHAR(120) DEFAULT ''"),
            ("target_branch", "ALTER TABLE merge_requests ADD COLUMN target_branch VARCHAR(200) DEFAULT ''"),
            ("jira_keys", "ALTER TABLE merge_requests ADD COLUMN jira_keys VARCHAR(300) DEFAULT ''"),
            ("jira_issues", "ALTER TABLE merge_requests ADD COLUMN jira_issues TEXT DEFAULT ''"),
        ):
            if column not in mr_columns:
                conn.execute(text(ddl))
    db = SessionLocal()
    try:
        seed_if_empty(db)
        backfill_demo_changes(db)
        if not get_setting(db, "poll_interval_seconds"):
            set_setting(db, "poll_interval_seconds", "120")
            db.commit()
    finally:
        db.close()
    task = asyncio.create_task(poll_loop())
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(title="软件版本管理系统", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {"ok": True, "time": datetime.utcnow().isoformat(timespec="seconds")}


@app.get("/api/timeline", response_model=TimelineOut)
def get_timeline(db: Session = Depends(get_db)):
    baselines = db.query(Baseline).order_by(Baseline.sort_order, Baseline.id).all()
    nodes = (
        db.query(Node)
        .options(joinedload(Node.merge_requests))
        .all()
    )
    nodes_sorted = sorted(
        nodes,
        key=lambda n: (
            n.baseline_id,
            n.release_date is None,
            n.release_date or "9999-99-99",
            n.freeze_date or "",
            n.id,
        ),
    )
    connections = db.query(Connection).order_by(Connection.id).all()
    return TimelineOut(
        baselines=[BaselineOut.model_validate(b) for b in baselines],
        nodes=[node_to_out(n) for n in nodes_sorted],
        connections=[ConnectionOut.model_validate(c) for c in connections],
    )


@app.post("/api/baselines", response_model=BaselineOut)
def create_baseline(payload: BaselineIn, db: Session = Depends(get_db)):
    max_order = db.query(Baseline).count()
    row = Baseline(
        name=payload.name.strip(),
        branch_name=payload.branch_name.strip(),
        project_name=payload.project_name.strip(),
        group_name=payload.group_name.strip(),
        color=payload.color or "#4a6274",
        sort_order=payload.sort_order if payload.sort_order is not None else max_order,
    )
    if not row.name:
        raise HTTPException(400, "基线名称不能为空")
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@app.patch("/api/baselines/{baseline_id}", response_model=BaselineOut)
def update_baseline(baseline_id: int, payload: BaselineUpdate, db: Session = Depends(get_db)):
    row = db.get(Baseline, baseline_id)
    if not row:
        raise HTTPException(404, "基线不存在")
    data = payload.model_dump(exclude_unset=True)
    for key, value in data.items():
        if isinstance(value, str):
            value = value.strip()
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return row


@app.post("/api/baselines/{baseline_id}/move")
def move_baseline(baseline_id: int, direction: str, db: Session = Depends(get_db)):
    rows = db.query(Baseline).order_by(Baseline.sort_order, Baseline.id).all()
    index = next((i for i, item in enumerate(rows) if item.id == baseline_id), None)
    if index is None:
        raise HTTPException(404, "基线不存在")
    swap_with = index - 1 if direction == "up" else index + 1
    if swap_with < 0 or swap_with >= len(rows):
        return {"ok": True}
    rows[index].sort_order, rows[swap_with].sort_order = rows[swap_with].sort_order, rows[index].sort_order
    if rows[index].sort_order == rows[swap_with].sort_order:
        rows[index].sort_order = swap_with
        rows[swap_with].sort_order = index
    db.commit()
    return {"ok": True}


@app.delete("/api/baselines/{baseline_id}")
def delete_baseline(baseline_id: int, db: Session = Depends(get_db)):
    row = db.get(Baseline, baseline_id)
    if not row:
        raise HTTPException(404, "基线不存在")
    node_ids = [n.id for n in row.nodes]
    if node_ids:
        db.query(Connection).filter(
            (Connection.from_node_id.in_(node_ids)) | (Connection.to_node_id.in_(node_ids))
        ).delete(synchronize_session=False)
    db.delete(row)
    db.commit()
    return {"ok": True}


@app.post("/api/nodes", response_model=NodeOut)
def create_node(payload: NodeIn, db: Session = Depends(get_db)):
    baseline = db.get(Baseline, payload.baseline_id)
    if not baseline:
        raise HTTPException(404, "基线不存在")
    if not payload.software_version.strip():
        raise HTTPException(400, "软件版本号不能为空")
    if not payload.is_tbd and not payload.release_date:
        raise HTTPException(400, "请填写发版时间，或标记为 TBD")
    if payload.freeze_date and payload.release_date and payload.freeze_date > payload.release_date:
        raise HTTPException(400, "冻结时间不能晚于发版时间")
    row = Node(
        baseline_id=payload.baseline_id,
        software_version=payload.software_version.strip(),
        hardware_version=payload.hardware_version.strip(),
        freeze_date=payload.freeze_date or None,
        release_date=payload.release_date or None,
        is_tbd=1 if payload.is_tbd else 0,
        planned_merge_content=payload.planned_merge_content or "",
        notes=payload.notes or "",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    sort_baseline_nodes(db, row.baseline_id)
    db.refresh(row)
    return node_to_out(row)


@app.get("/api/nodes/{node_id}", response_model=NodeOut)
def get_node(node_id: int, db: Session = Depends(get_db)):
    row = db.query(Node).options(joinedload(Node.merge_requests)).filter(Node.id == node_id).first()
    if not row:
        raise HTTPException(404, "节点不存在")
    return node_to_out(row)


@app.patch("/api/nodes/{node_id}", response_model=NodeOut)
def update_node(node_id: int, payload: NodeUpdate, db: Session = Depends(get_db)):
    row = db.query(Node).options(joinedload(Node.merge_requests)).filter(Node.id == node_id).first()
    if not row:
        raise HTTPException(404, "节点不存在")
    data = payload.model_dump(exclude_unset=True)
    if "is_tbd" in data:
        data["is_tbd"] = 1 if data["is_tbd"] else 0
    for key, value in data.items():
        if isinstance(value, str):
            value = value.strip()
        setattr(row, key, value)
    if not row.is_tbd and not row.release_date:
        raise HTTPException(400, "请填写发版时间，或标记为 TBD")
    if row.freeze_date and row.release_date and row.freeze_date > row.release_date:
        raise HTTPException(400, "冻结时间不能晚于发版时间")
    db.commit()
    sort_baseline_nodes(db, row.baseline_id)
    db.refresh(row)
    return node_to_out(row)


@app.delete("/api/nodes/{node_id}")
def delete_node(node_id: int, db: Session = Depends(get_db)):
    row = db.get(Node, node_id)
    if not row:
        raise HTTPException(404, "节点不存在")
    db.query(Connection).filter(
        (Connection.from_node_id == node_id) | (Connection.to_node_id == node_id)
    ).delete(synchronize_session=False)
    db.delete(row)
    db.commit()
    return {"ok": True}


@app.post("/api/nodes/{node_id}/branch-out")
def branch_out(node_id: int, payload: BranchOutIn, db: Session = Depends(get_db)):
    src = db.get(Node, node_id)
    if not src:
        raise HTTPException(404, "节点不存在")
    src_baseline = db.get(Baseline, src.baseline_id)
    if not payload.baseline_name.strip():
        raise HTTPException(400, "基线名称不能为空")
    if not payload.branch_name.strip():
        raise HTTPException(400, "新分支名称不能为空")
    if not payload.software_version.strip():
        raise HTTPException(400, "软件版本号不能为空")
    if not payload.is_tbd and not payload.release_date:
        raise HTTPException(400, "请填写发版时间，或标记为 TBD")
    if payload.freeze_date and payload.release_date and payload.freeze_date > payload.release_date:
        raise HTTPException(400, "冻结时间不能晚于发版时间")

    ordered = db.query(Baseline).order_by(Baseline.sort_order, Baseline.id).all()
    index = next(i for i, item in enumerate(ordered) if item.id == src_baseline.id)
    new_baseline = Baseline(
        name=payload.baseline_name.strip(),
        branch_name=payload.branch_name.strip(),
        project_name=payload.project_name.strip(),
        group_name=src_baseline.group_name,
        color=src_baseline.color,
        sort_order=index + 1,
    )
    ordered.insert(index + 1, new_baseline)
    db.add(new_baseline)
    for position, item in enumerate(ordered):
        item.sort_order = position
    db.flush()

    new_node = Node(
        baseline_id=new_baseline.id,
        software_version=payload.software_version.strip(),
        hardware_version=payload.hardware_version.strip(),
        freeze_date=payload.freeze_date or None,
        release_date=payload.release_date or None,
        is_tbd=1 if payload.is_tbd else 0,
        planned_merge_content=payload.planned_merge_content or "",
    )
    db.add(new_node)
    db.flush()
    connection = Connection(
        from_node_id=src.id,
        to_node_id=new_node.id,
        kind="branch_out",
        label=payload.branch_name.strip(),
    )
    db.add(connection)
    db.commit()
    return {
        "baseline_id": new_baseline.id,
        "node_id": new_node.id,
        "connection_id": connection.id,
    }


@app.post("/api/connections", response_model=ConnectionOut)
def create_connection(payload: ConnectionIn, db: Session = Depends(get_db)):
    if payload.kind not in VALID_CONN_KIND:
        raise HTTPException(400, "连接类型必须是 branch_out 或 merge_in")
    if payload.from_node_id == payload.to_node_id:
        raise HTTPException(400, "不能连接到自身")
    src = db.get(Node, payload.from_node_id)
    dst = db.get(Node, payload.to_node_id)
    if not src or not dst:
        raise HTTPException(404, "节点不存在")
    exists = (
        db.query(Connection)
        .filter(
            Connection.from_node_id == payload.from_node_id,
            Connection.to_node_id == payload.to_node_id,
            Connection.kind == payload.kind,
        )
        .first()
    )
    if exists:
        return exists
    row = Connection(
        from_node_id=payload.from_node_id,
        to_node_id=payload.to_node_id,
        kind=payload.kind,
        label=payload.label or "",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@app.delete("/api/connections/{connection_id}")
def delete_connection(connection_id: int, db: Session = Depends(get_db)):
    row = db.get(Connection, connection_id)
    if not row:
        raise HTTPException(404, "连接不存在")
    db.delete(row)
    db.commit()
    return {"ok": True}


@app.post("/api/nodes/{node_id}/mrs", response_model=MergeRequestOut)
async def add_merge_request(node_id: int, payload: MergeRequestIn, db: Session = Depends(get_db)):
    node = db.get(Node, node_id)
    if not node:
        raise HTTPException(404, "节点不存在")
    status = payload.status if payload.status in VALID_MR_STATUS else "pending_review"
    parsed = parse_mr_url(payload.url) if payload.url else None
    title = payload.title.strip() or payload.content.strip()
    jira_keys = payload.jira_keys.strip() or extract_jira_keys(title, payload.content, payload.related_issues)
    row = MergeRequest(
        node_id=node_id,
        title=title,
        content=(payload.content or payload.title).strip(),
        people=payload.people.strip(),
        owner=payload.owner.strip() or payload.people.strip(),
        target_branch=payload.target_branch.strip(),
        related_issues=payload.related_issues.strip(),
        jira_keys=jira_keys,
        url=payload.url.strip(),
        gitlab_project=parsed["project"] if parsed else "",
        gitlab_iid=parsed["iid"] if parsed else None,
        status=status,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    token = get_setting(db, "gitlab_token")
    gitlab_url = get_setting(db, "gitlab_url")
    if token and row.url:
        await sync_one(db, row, gitlab_url, token)
    elif row.jira_keys:
        row.jira_issues = await resolve_jira_issues(db, row.jira_keys)
    db.commit()
    db.refresh(row)
    return row


@app.patch("/api/mrs/{mr_id}", response_model=MergeRequestOut)
def update_merge_request(mr_id: int, payload: MergeRequestUpdate, db: Session = Depends(get_db)):
    row = db.get(MergeRequest, mr_id)
    if not row:
        raise HTTPException(404, "MR 不存在")
    data = payload.model_dump(exclude_unset=True)
    if "status" in data and data["status"] not in VALID_MR_STATUS:
        raise HTTPException(400, "无效的 MR 状态")
    for key, value in data.items():
        if isinstance(value, str):
            value = value.strip()
        setattr(row, key, value)
    if payload.url:
        parsed = parse_mr_url(payload.url)
        if parsed:
            row.gitlab_project = parsed["project"]
            row.gitlab_iid = parsed["iid"]
    db.commit()
    db.refresh(row)
    return row


@app.post("/api/mrs/{mr_id}/refresh-jira", response_model=MergeRequestOut)
async def refresh_mr_jira(mr_id: int, db: Session = Depends(get_db)):
    row = db.get(MergeRequest, mr_id)
    if not row:
        raise HTTPException(404, "MR 不存在")
    if not row.jira_keys:
        row.jira_keys = extract_jira_keys(row.title, row.content, row.related_issues)
    row.jira_issues = await resolve_jira_issues(db, row.jira_keys)
    db.commit()
    db.refresh(row)
    return row


@app.get("/api/changes/export")
def export_changes(node_id: int | None = None, db: Session = Depends(get_db)):
    filename = "change-records.csv" if node_id is None else f"change-records-node-{node_id}.csv"
    return Response(
        content=export_csv(db, node_id),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/changes/import")
async def import_changes(
    file: UploadFile = File(...),
    node_id: int | None = None,
    db: Session = Depends(get_db),
):
    raw = (await file.read()).decode("utf-8-sig")
    result = import_csv(db, raw, default_node_id=node_id)
    return result


@app.delete("/api/mrs/{mr_id}")
def delete_merge_request(mr_id: int, db: Session = Depends(get_db)):
    row = db.get(MergeRequest, mr_id)
    if not row:
        raise HTTPException(404, "MR 不存在")
    db.delete(row)
    db.commit()
    return {"ok": True}


@app.post("/api/mrs/sync")
async def sync_mrs(db: Session = Depends(get_db)):
    return await sync_all(db)


@app.get("/api/settings", response_model=SettingsOut)
def read_settings(db: Session = Depends(get_db)):
    token = get_setting(db, "gitlab_token")
    jira = jira_settings_out(db)
    return SettingsOut(
        gitlab_url=get_setting(db, "gitlab_url"),
        gitlab_token_set=bool(token),
        gitlab_token_masked=mask_token(token),
        poll_interval_seconds=int(get_setting(db, "poll_interval_seconds", "120") or 120),
        last_sync_at=get_setting(db, "last_sync_at") or None,
        last_sync_message=get_setting(db, "last_sync_message"),
        jira_url=jira["jira_url"],
        jira_username=jira["jira_username"],
        jira_password_set=jira["jira_password_set"],
        jira_password_masked=jira["jira_password_masked"],
    )


@app.put("/api/settings", response_model=SettingsOut)
def update_settings(payload: SettingsIn, db: Session = Depends(get_db)):
    set_setting(db, "gitlab_url", payload.gitlab_url.strip().rstrip("/"))
    if payload.gitlab_token is not None and payload.gitlab_token.strip() and "*" not in payload.gitlab_token:
        set_setting(db, "gitlab_token", payload.gitlab_token.strip())
    interval = max(30, int(payload.poll_interval_seconds or 120))
    set_setting(db, "poll_interval_seconds", str(interval))
    set_setting(db, "jira_url", payload.jira_url.strip().rstrip("/"))
    set_setting(db, "jira_username", payload.jira_username.strip())
    if payload.jira_password is not None and payload.jira_password.strip() and "*" not in payload.jira_password:
        set_setting(db, "jira_password", payload.jira_password.strip())
    db.commit()
    return read_settings(db)


@app.post("/api/settings/test-jira")
async def settings_test_jira(db: Session = Depends(get_db)):
    url = get_setting(db, "jira_url")
    username = get_setting(db, "jira_username")
    password = get_setting(db, "jira_password")
    if not url or not username or not password:
        raise HTTPException(400, "请先保存 Jira 地址、用户名和密码")
    return await test_jira(url, username, password)


@app.post("/api/settings/test-gitlab")
async def settings_test_gitlab(db: Session = Depends(get_db)):
    url = get_setting(db, "gitlab_url")
    token = get_setting(db, "gitlab_token")
    if not url or not token:
        raise HTTPException(400, "请先保存 GitLab 地址和 Token")
    return await test_gitlab(url, token)


@app.get("/")
def index():
    return FileResponse(FRONTEND / "index.html")


if FRONTEND.exists():
    app.mount("/static", StaticFiles(directory=FRONTEND), name="static")
