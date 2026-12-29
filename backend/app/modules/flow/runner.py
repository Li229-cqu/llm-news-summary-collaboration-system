"""执行器运行时：把「已准备好的执行计划」放到后台线程里跑。

调度规则：
- 按依赖层级分层，同层节点用线程池并发，层与层之间串行；
- 单节点失败不中断整批：记 failed，依赖它的下游记 skipped；
- 每个节点的输入输出与耗时写回 task_execution_node，便于前端和排查。
"""

from __future__ import annotations

import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from app.db.database import execute_update
from app.modules.flow.executors import ExecContext, NodeExecutionError, get_executor

logger = logging.getLogger(__name__)

MAX_WORKERS = 4
NODE_TIMEOUT_RETRY = 1


def _dump(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False)


def _mark_node(
    execution_node_id: int,
    status: str,
    *,
    output: dict[str, Any] | None = None,
    error: str = "",
    response_ms: int = 0,
    retry_count: int = 0,
) -> None:
    execute_update(
        """
        UPDATE task_execution_node
        SET status = %s,
            output_data = %s,
            error_message = %s,
            response_ms = %s,
            retry_count = %s,
            completed_at = NOW()
        WHERE id = %s
        """,
        (
            status,
            _dump(output) if output is not None else None,
            (error or "")[:1000] or None,
            int(response_ms),
            int(retry_count),
            execution_node_id,
        ),
    )


def _run_single_node(
    node: dict[str, Any],
    ctx: ExecContext,
    finished: dict[str, str],
) -> dict[str, Any]:
    """执行单个节点，返回 {node_key, status, output, error, response_ms}。"""
    node_key = node["node_key"]
    executor = get_executor(node_key)
    if executor is None:
        _mark_node(node["execution_node_id"], "failed", error="缺少执行器实现")
        return {"node_key": node_key, "status": "failed", "error": "缺少执行器实现", "output": None}

    missing = [parent for parent in node.get("requires") or [] if finished.get(parent) != "completed"]
    if missing:
        message = f"前置节点未完成：{', '.join(missing)}"
        _mark_node(node["execution_node_id"], "skipped", error=message)
        return {"node_key": node_key, "status": "skipped", "error": message, "output": None}

    config = ctx.merged_config(node.get("config") or {}, executor.default_config())
    execute_update(
        "UPDATE task_execution_node SET status = 'running', started_at = NOW() WHERE id = %s",
        (node["execution_node_id"],),
    )

    started = time.perf_counter()
    last_error = ""
    for attempt in range(NODE_TIMEOUT_RETRY + 1):
        try:
            output = executor.run(ctx, config)
            elapsed = int((time.perf_counter() - started) * 1000)
            _mark_node(
                node["execution_node_id"],
                "completed",
                output=output,
                response_ms=elapsed,
                retry_count=attempt,
            )
            return {
                "node_key": node_key,
                "status": "completed",
                "output": output,
                "error": "",
                "response_ms": elapsed,
            }
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc) or exc.__class__.__name__
            logger.warning("节点 %s 第 %s 次执行失败：%s", node_key, attempt + 1, last_error)
            if attempt < NODE_TIMEOUT_RETRY:
                time.sleep(1.0)
                continue
            elapsed = int((time.perf_counter() - started) * 1000)
            _mark_node(
                node["execution_node_id"],
                "failed",
                error=last_error,
                response_ms=elapsed,
                retry_count=attempt,
            )
            return {
                "node_key": node_key,
                "status": "failed",
                "output": None,
                "error": last_error,
                "response_ms": elapsed,
            }

    return {"node_key": node_key, "status": "failed", "output": None, "error": last_error}


def execute_plan(plan: dict[str, Any]) -> None:
    """同步执行一次计划；由 start_execution 放到后台线程调用。"""
    execution_id = plan["execution_id"]
    content = plan["content"]
    nodes: list[dict[str, Any]] = plan["nodes"]

    execute_update(
        "UPDATE task_execution SET status = 'running', started_at = NOW() WHERE id = %s",
        (execution_id,),
    )

    ctx = ExecContext(
        content_id=int(content["id"]),
        content_type_id=content.get("content_type_id"),
        title=content.get("title") or "",
        summary=content.get("summary") or "",
        content=content.get("content") or "",
        source=content.get("source") or "",
        publish_time=content.get("publish_time") or "",
        params=plan.get("params") or {},
    )

    levels: dict[int, list[dict[str, Any]]] = {}
    for node in nodes:
        levels.setdefault(int(node["level"]), []).append(node)

    finished: dict[str, str] = {}
    total = len(nodes)
    completed = 0
    failures: list[str] = []

    for level in sorted(levels.keys()):
        batch = levels[level]
        if len(batch) == 1:
            result = _run_single_node(batch[0], ctx, finished)
            results = [result]
        else:
            with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(batch))) as pool:
                futures = [pool.submit(_run_single_node, node, ctx, finished) for node in batch]
                results = [future.result() for future in futures]

        for result in results:
            finished[result["node_key"]] = result["status"]
            if result["status"] == "completed":
                completed += 1
            elif result["status"] == "failed":
                failures.append(f"{result['node_key']}：{result['error']}")

        progress = int(completed / total * 100) if total else 0
        execute_update(
            "UPDATE task_execution SET completed_nodes = %s, progress = %s WHERE id = %s",
            (completed, min(progress, 100), execution_id),
        )

    status = "completed" if not failures else "failed"
    error_message = "；".join(failures)[:2000] if failures else None
    execute_update(
        """
        UPDATE task_execution
        SET status = %s, progress = %s, completed_nodes = %s,
            error_message = %s, completed_at = NOW()
        WHERE id = %s
        """,
        (
            status,
            100 if not failures else int(completed / total * 100) if total else 0,
            completed,
            error_message,
            execution_id,
        ),
    )


def start_execution(plan: dict[str, Any]) -> None:
    """后台线程执行，接口立即返回 execution_id 供前端轮询。"""
    thread = threading.Thread(
        target=_execute_safely,
        args=(plan,),
        name=f"flow-exec-{plan.get('execution_id')}",
        daemon=True,
    )
    thread.start()


def _execute_safely(plan: dict[str, Any]) -> None:
    try:
        execute_plan(plan)
    except Exception as exc:  # noqa: BLE001
        logger.exception("执行计划失败：%s", exc)
        execute_update(
            """
            UPDATE task_execution
            SET status = 'failed', error_message = %s, completed_at = NOW()
            WHERE id = %s
            """,
            (str(exc)[:1000], plan.get("execution_id")),
        )
