"""任务编排服务：节点注册表、流程 CRUD、执行实例的读与写回。

这里只做「准备与读写」，真正的节点调度在 runner.py 里跑到后台线程。
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Optional

from app.db.database import execute_insert, execute_one, execute_query, execute_update
from app.modules.flow.executors import NODE_EXECUTORS, get_executor


class FlowError(Exception):
    """业务异常，路由层转成 400。"""


class ContentNotFound(FlowError):
    """内容不存在，路由层转成 404。"""


def _load_json(value: Any, default: Any) -> Any:
    if isinstance(value, (dict, list)):
        return value
    if value in (None, ""):
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def _dump_json(value: Any) -> Optional[str]:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False)


def _format_dt(value: Any) -> Optional[str]:
    if value is None:
        return None
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value)


# ===== 节点 =====


def list_nodes() -> list[dict[str, Any]]:
    """节点注册表：库里的定义 + 代码里的执行器，两侧对齐后返回。"""
    rows = execute_query(
        """
        SELECT id, node_key, name, category, description, ai_function,
               default_config, enabled, sort
        FROM task_node
        ORDER BY sort ASC, id ASC
        """
    )

    items: list[dict[str, Any]] = []
    for row in rows:
        node_key = str(row.get("node_key") or "")
        executor = get_executor(node_key)
        config = _load_json(row.get("default_config"), {})
        if not isinstance(config, dict):
            config = {}
        requires = config.get("requires")
        if not isinstance(requires, list):
            requires = list(executor.requires) if executor else []
        items.append(
            {
                "id": row.get("id"),
                "node_key": node_key,
                "name": row.get("name"),
                "category": row.get("category") or "",
                "description": row.get("description") or "",
                "ai_function": row.get("ai_function") or "",
                "enabled": bool(row.get("enabled")),
                "sort": row.get("sort") or 0,
                "requires": [str(item) for item in requires if item],
                "has_executor": executor is not None,
                "config": {key: value for key, value in config.items() if key != "requires"},
            }
        )

    # 库里没有但代码里已实现的执行器，作为「未注册」提示出来，避免静默遗漏
    registered_keys = {item["node_key"] for item in items}
    for node_key, executor in NODE_EXECUTORS.items():
        if node_key in registered_keys:
            continue
        items.append(
            {
                "id": None,
                "node_key": node_key,
                "name": executor.name,
                "category": "unregistered",
                "description": "代码已实现但 task_node 未登记",
                "ai_function": "",
                "enabled": False,
                "sort": 999,
                "requires": list(executor.requires),
                "has_executor": True,
                "config": executor.default_config(),
            }
        )

    return items


def _load_node_map() -> dict[str, dict[str, Any]]:
    items = list_nodes()
    return {item["node_key"]: item for item in items}


def _requires_of(node: dict[str, Any]) -> tuple[str, ...]:
    return tuple(node.get("requires") or ())


def resolve_plan_nodes(requested_keys: list[str]) -> list[dict[str, Any]]:
    """按依赖闭包补齐节点，并按层级排序（同层可并行）。"""
    node_map = _load_node_map()

    keys = [str(key).strip() for key in requested_keys if str(key).strip()]
    if not keys:
        raise FlowError("请至少选择一个处理节点")

    unknown = [key for key in keys if key not in node_map]
    if unknown:
        raise FlowError(f"未知节点：{', '.join(unknown)}")

    disabled = [key for key in keys if not node_map[key].get("enabled")]
    if disabled:
        raise FlowError(f"节点已停用：{', '.join(disabled)}")

    # 闭包补齐前置
    selected: dict[str, dict[str, Any]] = {}
    stack = list(keys)
    while stack:
        key = stack.pop()
        if key in selected:
            continue
        node = node_map.get(key)
        if node is None:
            raise FlowError(f"节点 {key} 未注册")
        if node.get("id") is None:
            raise FlowError(f"节点 {key} 尚未在 task_node 登记，请先执行迁移")
        selected[key] = node
        for parent in _requires_of(node):
            if parent not in selected:
                stack.append(parent)

    # 层级 = 1 + 前置中最大层级
    levels: dict[str, int] = {}

    def level_of(key: str, trail: tuple[str, ...] = ()) -> int:
        if key in levels:
            return levels[key]
        node = selected[key]
        parents = [parent for parent in _requires_of(node) if parent in selected]
        if not parents:
            levels[key] = 1
            return 1
        if key in trail:
            raise FlowError(f"节点依赖存在环：{key}")
        value = 1 + max(level_of(parent, trail + (key,)) for parent in parents)
        levels[key] = value
        return value

    for key in selected:
        level_of(key)

    return sorted(selected.values(), key=lambda item: (levels[item["node_key"]], item.get("sort") or 0))


# ===== 流程 =====


def list_flows(content_type_id: Optional[int] = None) -> list[dict[str, Any]]:
    where = ["scope <> 'adhoc'"]
    params: list[Any] = []
    if content_type_id:
        # 按内容类型查询时，同时保留通用流程（content_type_id 为空）作为兜底，
        # 保证论文 / 小说等没有专属流程的类型也能回退到通用流程。
        where.append("(content_type_id = %s OR content_type_id IS NULL)")
        params.append(content_type_id)

    rows = execute_query(
        f"""
        SELECT id, name, content_type_id, creator_id, scope, is_default, status, remark, created_at
        FROM task_flow
        WHERE {' AND '.join(where)}
        ORDER BY is_default DESC, id ASC
        """,
        tuple(params),
    )

    flows: list[dict[str, Any]] = []
    for row in rows:
        flow_id = row.get("id")
        node_rows = execute_query(
            """
            SELECT fn.node_id, fn.order_index, fn.parallel_group, fn.config_json, fn.enabled,
                   n.node_key, n.name
            FROM task_flow_node fn
            JOIN task_node n ON n.id = fn.node_id
            WHERE fn.flow_id = %s
            ORDER BY fn.order_index ASC, fn.id ASC
            """,
            (flow_id,),
        )
        flows.append(
            {
                "id": flow_id,
                "name": row.get("name"),
                "content_type_id": row.get("content_type_id"),
                "creator_id": row.get("creator_id"),
                "scope": row.get("scope") or "private",
                "is_default": bool(row.get("is_default")),
                "status": row.get("status") or 0,
                "remark": row.get("remark") or "",
                "created_at": _format_dt(row.get("created_at")),
                "nodes": [
                    {
                        "node_id": item.get("node_id"),
                        "node_key": item.get("node_key"),
                        "name": item.get("name"),
                        "order_index": item.get("order_index") or 0,
                        "parallel_group": item.get("parallel_group") or "",
                        "enabled": bool(item.get("enabled")),
                        "config": _load_json(item.get("config_json"), {}),
                    }
                    for item in node_rows
                ],
            }
        )
    return flows


def save_flow(
    payload: dict[str, Any],
    creator_id: Optional[int] = None,
) -> dict[str, Any]:
    name = str(payload.get("name") or "").strip()
    if not name:
        raise FlowError("流程名称不能为空")

    node_keys = [str(key) for key in (payload.get("node_keys") or []) if str(key).strip()]
    if not node_keys:
        raise FlowError("流程至少需要一个节点")

    nodes = resolve_plan_nodes(node_keys)
    content_type_id = payload.get("content_type_id")
    remark = str(payload.get("remark") or "")

    flow_id = payload.get("id")
    if flow_id:
        execute_update(
            """
            UPDATE task_flow
            SET name = %s, content_type_id = %s, remark = %s, updated_at = NOW()
            WHERE id = %s AND scope <> 'adhoc'
            """,
            (name, content_type_id, remark, flow_id),
        )
        execute_update("DELETE FROM task_flow_node WHERE flow_id = %s", (flow_id,))
    else:
        flow_id = execute_insert(
            """
            INSERT INTO task_flow (name, content_type_id, creator_id, scope, is_default, status, remark)
            VALUES (%s, %s, %s, 'private', 0, 1, %s)
            """,
            (name, content_type_id, creator_id, remark),
        )

    level_map = _level_map(nodes)
    for index, node in enumerate(nodes, start=1):
        execute_insert(
            """
            INSERT INTO task_flow_node (flow_id, node_id, order_index, parallel_group, config_json, enabled)
            VALUES (%s, %s, %s, %s, %s, 1)
            """,
            (flow_id, node["id"], index, f"g{level_map[node['node_key']]}", _dump_json(node.get("config") or {})),
        )

    flows = [flow for flow in list_flows() if flow["id"] == flow_id]
    return flows[0] if flows else {}


def delete_flow(flow_id: int) -> None:
    execute_update("UPDATE task_flow SET status = 0, updated_at = NOW() WHERE id = %s", (flow_id,))


def get_flow(flow_id: int) -> dict[str, Any]:
    flows = [flow for flow in list_flows() if flow["id"] == flow_id]
    if not flows:
        raise FlowError("流程不存在")
    return flows[0]


# ===== 执行 =====


def _level_map(nodes: list[dict[str, Any]]) -> dict[str, int]:
    """按依赖闭包里的顺序推算层级，节点列表已按层排序。"""
    node_map = {node["node_key"]: node for node in nodes}
    levels: dict[str, int] = {}
    for node in nodes:
        key = node["node_key"]
        parents = [parent for parent in _requires_of(node) if parent in node_map]
        levels[key] = 1 + max((levels.get(parent, 1) for parent in parents), default=0)
    return levels


def _blocks_text(content_id: int) -> str:
    """拼接论文结构化正文块（文本块 block_type 1/2），作为 content 字段缺失时的兜底正文。"""
    rows = execute_query(
        """
        SELECT text
        FROM content_block
        WHERE content_id = %s AND block_type IN (1, 2)
        ORDER BY seq ASC, id ASC
        """,
        (content_id,),
    )
    return "\n".join(
        str(row.get("text") or "").strip()
        for row in rows
        if str(row.get("text") or "").strip()
    )


def _load_content(content_id: int) -> dict[str, Any]:
    row = execute_one(
        """
        SELECT id, content_type_id, title, summary, content, source, publish_time
        FROM content
        WHERE id = %s
        """,
        (content_id,),
    )
    if not row:
        raise ContentNotFound("内容不存在")

    # 部分内容（尤其论文）正文另存于 content_block；当 content 字段为空或过短时，
    # 回退拼接结构化文本块，保证编排节点能拿到全文而不是标题/摘要。
    content_text = str(row.get("content") or "").strip()
    if len(content_text) < 50:
        blocks_text = _blocks_text(content_id).strip()
        if len(blocks_text) > len(content_text):
            row["content"] = blocks_text
    return row


def prepare_run(
    content_id: int,
    node_keys: list[str],
    params: Optional[dict[str, Any]] = None,
    user_id: Optional[int] = None,
    flow_id: Optional[int] = None,
    trigger_type: str = "manual",
) -> dict[str, Any]:
    """准备一次执行：校验内容与节点、建执行记录与节点记录，返回执行计划。"""
    content = _load_content(content_id)

    if flow_id:
        flow = get_flow(flow_id)
        node_keys = [node["node_key"] for node in flow["nodes"] if node.get("enabled")]
        if not node_keys:
            raise FlowError("该流程没有可用节点")

    nodes = resolve_plan_nodes(node_keys)

    if not flow_id:
        # task_execution.flow_id 非空，临时组合同样落一条 adhoc 流程，便于追溯
        flow_id = execute_insert(
            """
            INSERT INTO task_flow (name, content_type_id, creator_id, scope, is_default, status, remark)
            VALUES (%s, %s, %s, 'adhoc', 0, 0, %s)
            """,
            (
                f"临时组合 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
                content.get("content_type_id"),
                user_id,
                "由内容详情页直接发起的组合",
            ),
        )

    level_map = _level_map(nodes)
    execution_id = execute_insert(
        """
        INSERT INTO task_execution (flow_id, content_id, user_id, trigger_type, status, progress, total_nodes, completed_nodes)
        VALUES (%s, %s, %s, %s, 'pending', 0, %s, 0)
        """,
        (flow_id, content_id, user_id, trigger_type, len(nodes)),
    )

    execution_nodes: list[dict[str, Any]] = []
    for node in nodes:
        node_key = node["node_key"]
        node_config = {}
        if flow_id:
            row = execute_one(
                "SELECT config_json FROM task_flow_node WHERE flow_id = %s AND node_id = %s LIMIT 1",
                (flow_id, node["id"]),
            )
            node_config = _load_json((row or {}).get("config_json"), {})

        execution_node_id = execute_insert(
            """
            INSERT INTO task_execution_node (execution_id, node_id, parallel_group, status)
            VALUES (%s, %s, %s, 'pending')
            """,
            (execution_id, node["id"], f"g{level_map[node_key]}"),
        )
        execution_nodes.append(
            {
                "execution_node_id": execution_node_id,
                "node_id": node["id"],
                "node_key": node_key,
                "name": node["name"],
                "level": level_map[node_key],
                "config": node_config if isinstance(node_config, dict) else {},
                "requires": list(_requires_of(node)),
            }
        )

    return {
        "execution_id": execution_id,
        "flow_id": flow_id,
        "content": {
            "id": content.get("id"),
            "content_type_id": content.get("content_type_id"),
            "title": content.get("title") or "",
            "summary": content.get("summary") or "",
            "content": content.get("content") or "",
            "source": content.get("source") or "",
            "publish_time": _format_dt(content.get("publish_time")) or "",
        },
        "params": params or {},
        "nodes": execution_nodes,
    }


def get_execution(execution_id: int) -> dict[str, Any]:
    execution = execute_one(
        """
        SELECT id, flow_id, content_id, user_id, trigger_type, status, progress,
               total_nodes, completed_nodes, result_json, error_message,
               started_at, completed_at, created_at
        FROM task_execution
        WHERE id = %s
        """,
        (execution_id,),
    )
    if not execution:
        raise FlowError("执行记录不存在")

    node_rows = execute_query(
        """
        SELECT en.id, en.node_id, en.parallel_group, en.status, en.input_data, en.output_data,
               en.llm_provider, en.llm_model, en.request_tokens, en.response_tokens,
               en.response_ms, en.retry_count, en.error_message, en.started_at, en.completed_at,
               n.node_key, n.name
        FROM task_execution_node en
        JOIN task_node n ON n.id = en.node_id
        WHERE en.execution_id = %s
        ORDER BY en.id ASC
        """,
        (execution_id,),
    )

    return {
        "id": execution.get("id"),
        "flow_id": execution.get("flow_id"),
        "content_id": execution.get("content_id"),
        "trigger_type": execution.get("trigger_type") or "manual",
        "status": execution.get("status") or "pending",
        "progress": execution.get("progress") or 0,
        "total_nodes": execution.get("total_nodes") or 0,
        "completed_nodes": execution.get("completed_nodes") or 0,
        "error_message": execution.get("error_message") or "",
        "started_at": _format_dt(execution.get("started_at")),
        "completed_at": _format_dt(execution.get("completed_at")),
        "created_at": _format_dt(execution.get("created_at")),
        "nodes": [
            {
                "execution_node_id": row.get("id"),
                "node_key": row.get("node_key"),
                "name": row.get("name"),
                "parallel_group": row.get("parallel_group") or "",
                "status": row.get("status") or "pending",
                "output": _load_json(row.get("output_data"), {}),
                "provider": row.get("llm_provider") or "",
                "model": row.get("llm_model") or "",
                "request_tokens": row.get("request_tokens") or 0,
                "response_tokens": row.get("response_tokens") or 0,
                "response_ms": row.get("response_ms") or 0,
                "retry_count": row.get("retry_count") or 0,
                "error_message": row.get("error_message") or "",
                "started_at": _format_dt(row.get("started_at")),
                "completed_at": _format_dt(row.get("completed_at")),
            }
            for row in node_rows
        ],
    }


APPLYABLE_NODES = ("summarize", "tag_extract")


def apply_execution_result(execution_id: int, node_keys: Optional[list[str]] = None) -> dict[str, Any]:
    """把执行结果按节点写回 content（人工触发，只覆盖摘要与标签）。"""
    execution = execute_one(
        "SELECT id, content_id FROM task_execution WHERE id = %s",
        (execution_id,),
    )
    if not execution:
        raise FlowError("执行记录不存在")

    content_id = execution.get("content_id")
    wanted = [str(key) for key in (node_keys or APPLYABLE_NODES) if str(key) in APPLYABLE_NODES]
    if not wanted:
        raise FlowError("没有可写回的节点结果")

    rows = execute_query(
        """
        SELECT n.node_key, en.output_data
        FROM task_execution_node en
        JOIN task_node n ON n.id = en.node_id
        WHERE en.execution_id = %s AND en.status = 'completed'
        """,
        (execution_id,),
    )
    outputs = {row.get("node_key"): _load_json(row.get("output_data"), {}) for row in rows}

    updates: dict[str, Any] = {}
    if "summarize" in wanted:
        summary_output = outputs.get("summarize") or {}
        short = (summary_output.get("summary_short") or "").strip()
        long_text = (summary_output.get("summary_long") or "").strip()
        # 长短摘要各写各的列，再让 summary 跟随首选版本（长摘要优先），供列表与旧页面继续使用
        if short:
            updates["summary_short"] = short
        if long_text:
            updates["summary_long"] = long_text
        primary = long_text or short
        if primary:
            updates["summary"] = primary

    if "tag_extract" in wanted:
        tag_output = outputs.get("tag_extract") or {}
        keywords = [str(item) for item in (tag_output.get("keywords") or []) if item]
        if keywords:
            updates["tags"] = json.dumps(keywords, ensure_ascii=False)

    if not updates:
        raise FlowError("选中的节点没有可写回的结果")

    set_clause = ", ".join(f"{column} = %s" for column in updates)
    execute_update(
        f"UPDATE content SET {set_clause}, updated_at = NOW() WHERE id = %s",
        tuple(updates.values()) + (content_id,),
    )

    return {
        "content_id": content_id,
        "updated": sorted(updates.keys()),
        "summary": updates.get("summary") or "",
        "summary_short": updates.get("summary_short") or "",
        "summary_long": updates.get("summary_long") or "",
        "tags": _load_json(updates.get("tags"), []),
    }
