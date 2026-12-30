from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class BaselineIn(BaseModel):
    name: str
    branch_name: str = ""
    project_name: str = ""
    group_name: str = ""
    color: str = "#4a6274"
    sort_order: Optional[int] = None


class BaselineUpdate(BaseModel):
    name: Optional[str] = None
    branch_name: Optional[str] = None
    project_name: Optional[str] = None
    group_name: Optional[str] = None
    color: Optional[str] = None
    sort_order: Optional[int] = None


class BaselineOut(BaseModel):
    id: int
    name: str
    branch_name: str
    project_name: str = ""
    group_name: str
    color: str
    sort_order: int

    class Config:
        from_attributes = True


class NodeIn(BaseModel):
    baseline_id: int
    software_version: str
    hardware_version: str = ""
    freeze_date: Optional[str] = None
    release_date: Optional[str] = None
    is_tbd: bool = False
    planned_merge_content: str = ""
    notes: str = ""


class NodeUpdate(BaseModel):
    software_version: Optional[str] = None
    hardware_version: Optional[str] = None
    freeze_date: Optional[str] = None
    release_date: Optional[str] = None
    is_tbd: Optional[bool] = None
    planned_merge_content: Optional[str] = None
    notes: Optional[str] = None
    baseline_id: Optional[int] = None


class MergeRequestOut(BaseModel):
    id: int
    node_id: int
    title: str
    content: str
    people: str
    owner: str = ""
    target_branch: str = ""
    repo_name: str = ""
    pipeline_status: str = ""
    liked: bool = False
    liked_by: str = ""
    related_issues: str
    jira_keys: str = ""
    jira_issues: str = ""
    url: str
    gitlab_project: str
    gitlab_iid: Optional[int]
    status: str
    last_synced_at: Optional[datetime]
    sync_error: str

    class Config:
        from_attributes = True


class NodeRepoOut(BaseModel):
    id: int
    node_id: int
    name: str

    class Config:
        from_attributes = True


class NodeOut(BaseModel):
    id: int
    baseline_id: int
    software_version: str
    hardware_version: str
    freeze_date: Optional[str]
    release_date: Optional[str]
    is_tbd: bool
    planned_merge_content: str
    notes: str
    merge_requests: list[MergeRequestOut] = Field(default_factory=list)
    repos: list["NodeRepoOut"] = Field(default_factory=list)

    class Config:
        from_attributes = True


class BranchOutIn(BaseModel):
    baseline_name: str
    branch_name: str
    project_name: str = ""
    software_version: str
    hardware_version: str = ""
    freeze_date: Optional[str] = None
    release_date: Optional[str] = None
    is_tbd: bool = False
    planned_merge_content: str = ""


class ConnectionIn(BaseModel):
    from_node_id: int
    to_node_id: int
    kind: str
    label: str = ""


class ConnectionOut(BaseModel):
    id: int
    from_node_id: int
    to_node_id: int
    kind: str
    label: str

    class Config:
        from_attributes = True


class MergeRequestIn(BaseModel):
    title: str = ""
    content: str = ""
    people: str = ""
    owner: str = ""
    target_branch: str = ""
    repo_name: str = ""
    related_issues: str = ""
    jira_keys: str = ""
    url: str = ""
    status: str = "pending_review"


class MergeRequestMoveIn(BaseModel):
    node_id: Optional[int] = None


class MergeRequestUpdate(BaseModel):
    title: Optional[str] = None
    content: Optional[str] = None
    people: Optional[str] = None
    owner: Optional[str] = None
    target_branch: Optional[str] = None
    repo_name: Optional[str] = None
    related_issues: Optional[str] = None
    jira_keys: Optional[str] = None
    url: Optional[str] = None
    status: Optional[str] = None


class SettingsIn(BaseModel):
    gitlab_url: str = ""
    gitlab_token: Optional[str] = None
    poll_interval_seconds: int = 120
    jira_url: str = ""
    jira_username: str = ""
    jira_password: Optional[str] = None
    name_map: dict[str, str] = Field(default_factory=dict)


class SettingsOut(BaseModel):
    gitlab_url: str
    gitlab_token_set: bool
    gitlab_token_masked: str
    poll_interval_seconds: int
    last_sync_at: Optional[str] = None
    last_sync_message: str = ""
    jira_url: str = ""
    jira_username: str = ""
    jira_password_set: bool = False
    jira_password_masked: str = ""
    name_map: dict[str, str] = Field(default_factory=dict)


class NodeRepoIn(BaseModel):
    name: str


class TimelineOut(BaseModel):
    baselines: list[BaselineOut]
    nodes: list[NodeOut]
    connections: list[ConnectionOut]
