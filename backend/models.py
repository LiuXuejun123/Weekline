from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db import Base


class Baseline(Base):
    __tablename__ = "baselines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    branch_name: Mapped[str] = mapped_column(String(200), default="")
    project_name: Mapped[str] = mapped_column(String(300), default="")
    group_name: Mapped[str] = mapped_column(String(120), default="")
    color: Mapped[str] = mapped_column(String(20), default="#4a6274")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    nodes: Mapped[list["Node"]] = relationship(
        back_populates="baseline",
        cascade="all, delete-orphan",
        order_by="Node.release_date",
    )


class Node(Base):
    __tablename__ = "nodes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    baseline_id: Mapped[int] = mapped_column(ForeignKey("baselines.id", ondelete="CASCADE"), nullable=False)
    software_version: Mapped[str] = mapped_column(String(80), nullable=False)
    hardware_version: Mapped[str] = mapped_column(String(80), default="")
    freeze_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    release_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    is_tbd: Mapped[int] = mapped_column(Integer, default=0)
    planned_merge_content: Mapped[str] = mapped_column(Text, default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    baseline: Mapped[Baseline] = relationship(back_populates="nodes")
    merge_requests: Mapped[list["MergeRequest"]] = relationship(
        back_populates="node",
        cascade="all, delete-orphan",
    )
    repos: Mapped[list["NodeRepo"]] = relationship(
        back_populates="node",
        cascade="all, delete-orphan",
        order_by="NodeRepo.id",
    )


class Connection(Base):
    __tablename__ = "connections"
    __table_args__ = (
        UniqueConstraint("from_node_id", "to_node_id", "kind", name="uq_connection"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    from_node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False)
    to_node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # branch_out | merge_in
    label: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class MergeRequest(Base):
    __tablename__ = "merge_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(300), default="")
    content: Mapped[str] = mapped_column(Text, default="")
    people: Mapped[str] = mapped_column(String(300), default="")
    owner: Mapped[str] = mapped_column(String(120), default="")
    target_branch: Mapped[str] = mapped_column(String(200), default="")
    repo_name: Mapped[str] = mapped_column(String(120), default="")
    pipeline_status: Mapped[str] = mapped_column(String(40), default="")
    liked: Mapped[int] = mapped_column(Integer, default=0)
    liked_by: Mapped[str] = mapped_column(String(300), default="")
    related_issues: Mapped[str] = mapped_column(String(300), default="")
    jira_keys: Mapped[str] = mapped_column(String(300), default="")
    jira_issues: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(String(500), default="")
    gitlab_project: Mapped[str] = mapped_column(String(300), default="")
    gitlab_iid: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="pending_review")
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    sync_error: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    node: Mapped[Node] = relationship(back_populates="merge_requests")


class NodeRepo(Base):
    __tablename__ = "node_repos"
    __table_args__ = (UniqueConstraint("node_id", "name", name="uq_node_repo"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    node: Mapped[Node] = relationship(back_populates="repos")


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
