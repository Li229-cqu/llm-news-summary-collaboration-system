"""任务编排模块的数据模型。"""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class NodeItem(BaseModel):
    id: Optional[int] = None
    node_key: str
    name: str
    category: str = ""
    description: str = ""
    ai_function: str = ""
    enabled: bool = True
    sort: int = 0
    requires: list[str] = Field(default_factory=list)
    has_executor: bool = False
    config: dict[str, Any] = Field(default_factory=dict)


class NodeListResponse(BaseModel):
    items: list[NodeItem] = Field(default_factory=list)
    total: int = 0


class FlowNodeItem(BaseModel):
    node_id: Optional[int] = None
    node_key: str
    name: str
    order_index: int = 0
    parallel_group: str = ""
    enabled: bool = True
    config: dict[str, Any] = Field(default_factory=dict)


class FlowItem(BaseModel):
    id: int
    name: str
    content_type_id: Optional[int] = None
    creator_id: Optional[int] = None
    scope: str = "private"
    is_default: bool = False
    status: int = 1
    remark: str = ""
    created_at: Optional[str] = None
    nodes: list[FlowNodeItem] = Field(default_factory=list)


class FlowListResponse(BaseModel):
    items: list[FlowItem] = Field(default_factory=list)
    total: int = 0


class FlowSaveRequest(BaseModel):
    id: Optional[int] = None
    name: str
    content_type_id: Optional[int] = None
    remark: str = ""
    node_keys: list[str] = Field(default_factory=list)


class RunRequest(BaseModel):
    content_id: int
    node_keys: list[str] = Field(default_factory=list)
    params: dict[str, Any] = Field(default_factory=dict)


class FlowRunRequest(BaseModel):
    content_id: int
    params: dict[str, Any] = Field(default_factory=dict)


class RunResponse(BaseModel):
    execution_id: int
    flow_id: int
    total_nodes: int


class ExecutionNodeItem(BaseModel):
    execution_node_id: int
    node_key: str
    name: str
    parallel_group: str = ""
    status: str = "pending"
    output: dict[str, Any] = Field(default_factory=dict)
    provider: str = ""
    model: str = ""
    request_tokens: int = 0
    response_tokens: int = 0
    response_ms: int = 0
    retry_count: int = 0
    error_message: str = ""
    started_at: Optional[str] = None
    completed_at: Optional[str] = None


class ExecutionDetail(BaseModel):
    id: int
    flow_id: Optional[int] = None
    content_id: Optional[int] = None
    trigger_type: str = "manual"
    status: str = "pending"
    progress: int = 0
    total_nodes: int = 0
    completed_nodes: int = 0
    error_message: str = ""
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    created_at: Optional[str] = None
    nodes: list[ExecutionNodeItem] = Field(default_factory=list)


class ApplyRequest(BaseModel):
    node_keys: list[str] = Field(default_factory=list)


class ApplyResult(BaseModel):
    content_id: int
    updated: list[str] = Field(default_factory=list)
    summary: str = ""
    summary_short: str = ""
    summary_long: str = ""
    tags: list[str] = Field(default_factory=list)
