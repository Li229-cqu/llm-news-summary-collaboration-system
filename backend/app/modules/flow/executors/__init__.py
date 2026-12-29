"""节点执行器注册表。

新增节点只需在这里登记一次，路由与执行器自动可发现。
"""

from __future__ import annotations

from app.modules.flow.executors.base import ExecContext, NodeExecutionError, NodeExecutor
from app.modules.flow.executors.nodes import (
    CleanTextExecutor,
    CommentSummaryExecutor,
    EditSuggestionsExecutor,
    QualityCheckExecutor,
    SummarizeExecutor,
    TagExtractExecutor,
)

_EXECUTOR_CLASSES: tuple[type[NodeExecutor], ...] = (
    CleanTextExecutor,
    SummarizeExecutor,
    TagExtractExecutor,
    QualityCheckExecutor,
    EditSuggestionsExecutor,
    CommentSummaryExecutor,
)

NODE_EXECUTORS: dict[str, NodeExecutor] = {
    executor.key: executor for executor in (cls() for cls in _EXECUTOR_CLASSES)
}


def get_executor(node_key: str) -> NodeExecutor | None:
    return NODE_EXECUTORS.get(node_key)


def list_executor_keys() -> list[str]:
    return list(NODE_EXECUTORS.keys())


__all__ = [
    "NODE_EXECUTORS",
    "ExecContext",
    "NodeExecutionError",
    "NodeExecutor",
    "get_executor",
    "list_executor_keys",
]
