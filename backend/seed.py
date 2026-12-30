from sqlalchemy.orm import Session

from models import Baseline, Connection, MergeRequest, Node, NodeRepo


DEMO_BASELINES = [
    {"name": "master主干", "branch_name": "master", "project_name": "software/master", "group_name": "主干", "color": "#c05621"},
    {"name": "ASD 5.0", "branch_name": "release/asd-5.0", "project_name": "asd/perception、asd/planning、asd/diag", "group_name": "ASD", "color": "#2b6cb0"},
    {"name": "ASD 4.3", "branch_name": "release/asd-4.3", "project_name": "asd/asd-4.3", "group_name": "ASD", "color": "#8a6d3b"},
]


def _node(baseline_id, sw, hw, freeze, release, planned="", tbd=False):
    return Node(
        baseline_id=baseline_id,
        software_version=sw,
        hardware_version=hw,
        freeze_date=freeze,
        release_date=release,
        is_tbd=1 if tbd else 0,
        planned_merge_content=planned,
    )


def seed_if_empty(db: Session) -> None:
    if db.query(Baseline).count() > 0:
        return

    baselines = []
    for index, item in enumerate(DEMO_BASELINES):
        row = Baseline(
            name=item["name"],
            branch_name=item["branch_name"],
            project_name=item.get("project_name", ""),
            group_name=item["group_name"],
            color=item["color"],
            sort_order=index,
        )
        db.add(row)
        baselines.append(row)
    db.flush()

    by_name = {b.name: b for b in baselines}

    nodes = [
        _node(by_name["master主干"].id, "V50.k", "MASTER-HW", "2026-12-08", "2026-12-10", "主干 V50.k 联调"),
        _node(by_name["master主干"].id, "V51.k", "MASTER-HW", "2026-12-18", "2026-12-20", "主干 V51.k 联调"),
        _node(by_name["master主干"].id, "V52.k", "MASTER-HW", "2026-12-22", "2026-12-24", "主干 V52.k 联调"),
        _node(by_name["master主干"].id, "V53.k", "MASTER-HW", "2026-12-29", "2026-12-31", "主干 V53.k 联调"),
        _node(by_name["master主干"].id, "V1.k", "MASTER-HW", "2027-01-05", "2027-01-07", "主干 V1.k 联调"),
        _node(by_name["ASD 5.0"].id, "V41.g9", "ASD50-HW", "2026-12-09", "2026-12-11", "ASD 5.0 起步版本"),
        _node(by_name["ASD 5.0"].id, "V51.5-demo", "ASD50-HW", "2026-12-18", "2026-12-21", "demo 合入感知与规划"),
        _node(by_name["ASD 5.0"].id, "V51.51", "ASD50-HW", "2026-12-21", "2026-12-23", "V51.51 功能冻结"),
        _node(by_name["ASD 5.0"].id, "V51.52", "ASD50-HW", "2026-12-23", "2026-12-25", "V51.52"),
        _node(by_name["ASD 5.0"].id, "V51.53", "ASD50-HW", "2026-12-28", "2026-12-30", "V51.53"),
        _node(by_name["ASD 5.0"].id, "V48.g3", "ASD50-HW", "2027-01-05", "2027-01-08", "V48.g3"),
        _node(by_name["ASD 4.3"].id, "V50.c", "ASD43-HW", "2026-12-08", "2026-12-10", "V50.c"),
        _node(by_name["ASD 4.3"].id, "V51.c", "ASD43-HW", "2026-12-18", "2026-12-20", "V51.c"),
        _node(by_name["ASD 4.3"].id, "V52.c", "ASD43-HW", "2026-12-22", "2026-12-24", "V52.c"),
        _node(by_name["ASD 4.3"].id, "V53.c", "ASD43-HW", "2026-12-29", "2026-12-31", "V53.c"),
        _node(by_name["ASD 4.3"].id, "TBD", "ASD43-HW", None, None, "后续版本待定", tbd=True),
    ]
    db.add_all(nodes)
    db.flush()

    def find(baseline_name, version):
        baseline = by_name[baseline_name]
        for node in nodes:
            if node.baseline_id == baseline.id and node.software_version == version:
                return node
        raise RuntimeError(f"missing node {baseline_name} {version}")

    db.add_all(
        [
            Connection(
                from_node_id=find("ASD 5.0", "V51.5-demo").id,
                to_node_id=find("ASD 4.3", "V51.c").id,
                kind="merge_in",
                label="合入 ASD 4.3",
            ),
            Connection(
                from_node_id=find("master主干", "V53.k").id,
                to_node_id=find("ASD 5.0", "V51.53").id,
                kind="branch_out",
                label="切出 ASD 5.0",
            ),
        ]
    )

    demo_node = find("ASD 5.0", "V51.5-demo")
    demo_node.planned_merge_content = (
        "1. 感知模型 5.1 合入\n"
        "2. 规划控制策略更新\n"
        "3. 诊断日志格式统一\n"
        "4. 修复 W51 遗留问题"
    )
    db.add_all(
        [
            MergeRequest(
                node_id=demo_node.id,
                title="感知模型 5.1 合入",
                content="感知模型 5.1 合入",
                people="作者:张工 / Review:李工",
                owner="张工",
                target_branch="release/asd-5.0",
                related_issues="#128, #141",
                repo_name="safety",
                jira_keys="ZZ-128, ZZ-141",
                jira_issues='[{"key":"ZZ-128","summary":"感知模型 5.1 漏检问题","status":"处理中","url":""},{"key":"ZZ-141","summary":"夜间场景召回不足","status":"待验证","url":""}]',
                url="https://gitlab.example.com/asd/perception/-/merge_requests/86",
                status="pending_review",
            ),
            MergeRequest(
                node_id=demo_node.id,
                title="规划控制策略更新",
                content="规划控制策略更新",
                people="作者:王工 / Review:赵工",
                owner="王工",
                target_branch="release/asd-5.0",
                related_issues="#133",
                repo_name="vehicle confirm",
                jira_keys="ZZ-133",
                jira_issues='[{"key":"ZZ-133","summary":"路口博弈策略更新","status":"已解决","url":""}]',
                url="https://gitlab.example.com/asd/planning/-/merge_requests/54",
                status="review_done",
            ),
            MergeRequest(
                node_id=demo_node.id,
                title="诊断日志格式统一",
                content="诊断日志格式统一",
                people="作者:陈工 / Review:李工",
                owner="陈工",
                target_branch="release/asd-5.0",
                related_issues="#119",
                repo_name="traffic land",
                jira_keys="ZZ-119",
                jira_issues='[{"key":"ZZ-119","summary":"诊断日志字段不统一","status":"关闭","url":""}]',
                url="https://gitlab.example.com/asd/diag/-/merge_requests/21",
                status="merged",
            ),
        ]
    )
    db.add_all(
        [
            NodeRepo(node_id=demo_node.id, name="safety"),
            NodeRepo(node_id=demo_node.id, name="safety shadow"),
            NodeRepo(node_id=demo_node.id, name="vehicle confirm"),
            NodeRepo(node_id=demo_node.id, name="traffic land"),
        ]
    )
    db.commit()
