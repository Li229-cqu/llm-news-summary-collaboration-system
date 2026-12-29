"""任务编排路由：节点注册表、流程管理、执行与写回。

前缀与现有 AI 模块共用 /api/ai，路径上不冲突。
"""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Query

from app.common.auth import get_current_user, require_editor_or_admin
from app.common.exceptions import AppException
from app.common.response import ApiResponse, success_response
from app.modules.auth.schema import UserInfo
from app.modules.flow import runner, service
from app.modules.flow.schemas import (
    ApplyRequest,
    ApplyResult,
    ExecutionDetail,
    FlowListResponse,
    FlowRunRequest,
    FlowSaveRequest,
    NodeListResponse,
    RunRequest,
    RunResponse,
)

router = APIRouter(prefix="/api/ai", tags=["flow"])


def _user_id(user: Optional[UserInfo]) -> Optional[int]:
    value = getattr(user, "id", None)
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _to_app_error(exc: service.FlowError) -> AppException:
    if isinstance(exc, service.ContentNotFound):
        return AppException(code=404, message=str(exc))
    return AppException(code=400, message=str(exc))


@router.get("/nodes", response_model=ApiResponse[NodeListResponse])
async def node_list() -> ApiResponse[NodeListResponse]:
    """节点注册表：库里定义 + 代码执行器对齐情况。"""
    items = service.list_nodes()
    return success_response({"items": items, "total": len(items)})


@router.get("/flows", response_model=ApiResponse[FlowListResponse])
async def flow_list(
    content_type_id: Optional[int] = Query(default=None),
) -> ApiResponse[FlowListResponse]:
    items = service.list_flows(content_type_id)
    return success_response({"items": items, "total": len(items)})


@router.post("/flows", response_model=ApiResponse[Any])
async def flow_save(
    payload: FlowSaveRequest,
    current_user: UserInfo = Depends(require_editor_or_admin),
) -> ApiResponse[Any]:
    try:
        flow = service.save_flow(payload.model_dump(), creator_id=_user_id(current_user))
    except service.FlowError as exc:
        raise _to_app_error(exc) from exc
    return success_response(flow)


@router.delete("/flows/{flow_id}", response_model=ApiResponse[Any])
async def flow_delete(
    flow_id: int,
    _: UserInfo = Depends(require_editor_or_admin),
) -> ApiResponse[Any]:
    try:
        service.delete_flow(flow_id)
    except service.FlowError as exc:
        raise _to_app_error(exc) from exc
    return success_response({"id": flow_id, "status": 0})


@router.post("/flows/{flow_id}/run", response_model=ApiResponse[RunResponse])
async def flow_run(
    flow_id: int,
    payload: FlowRunRequest,
    current_user: UserInfo = Depends(get_current_user),
) -> ApiResponse[RunResponse]:
    try:
        plan = service.prepare_run(
            content_id=payload.content_id,
            node_keys=[],
            params=payload.params,
            user_id=_user_id(current_user),
            flow_id=flow_id,
            trigger_type="flow",
        )
    except service.FlowError as exc:
        raise _to_app_error(exc) from exc

    runner.start_execution(plan)
    return success_response(
        {
            "execution_id": plan["execution_id"],
            "flow_id": plan["flow_id"],
            "total_nodes": len(plan["nodes"]),
        }
    )


@router.post("/pipeline/run", response_model=ApiResponse[RunResponse])
async def pipeline_run(
    payload: RunRequest,
    current_user: UserInfo = Depends(get_current_user),
) -> ApiResponse[RunResponse]:
    """临时组合执行：详情页勾选任务即跑，不依赖预先配置的流程。"""
    try:
        plan = service.prepare_run(
            content_id=payload.content_id,
            node_keys=payload.node_keys,
            params=payload.params,
            user_id=_user_id(current_user),
            trigger_type="manual",
        )
    except service.FlowError as exc:
        raise _to_app_error(exc) from exc

    runner.start_execution(plan)
    return success_response(
        {
            "execution_id": plan["execution_id"],
            "flow_id": plan["flow_id"],
            "total_nodes": len(plan["nodes"]),
        }
    )


@router.get("/executions/{execution_id}", response_model=ApiResponse[ExecutionDetail])
async def execution_detail(execution_id: int) -> ApiResponse[ExecutionDetail]:
    try:
        detail = service.get_execution(execution_id)
    except service.FlowError as exc:
        raise _to_app_error(exc) from exc
    return success_response(detail)


@router.post("/executions/{execution_id}/apply", response_model=ApiResponse[ApplyResult])
async def execution_apply(
    execution_id: int,
    payload: ApplyRequest,
    _: UserInfo = Depends(get_current_user),
) -> ApiResponse[ApplyResult]:
    """把执行结果写回内容（只覆盖摘要与标签，人工触发）。"""
    try:
        result = service.apply_execution_result(execution_id, payload.node_keys)
    except service.FlowError as exc:
        raise _to_app_error(exc) from exc
    return success_response(result)
