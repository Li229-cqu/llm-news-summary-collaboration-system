"""提示词模板配置化服务。

按「内容类型(content_type) + 处理任务(function_type)」维度组织提示词模板：
- 优先读取数据库 ``ai_prompt_template`` 中启用且设为默认的模板；
- 数据库缺失时回退到代码内置默认模板，保证服务可独立运行；
- 模板文本使用 ``{变量名}`` 占位符，渲染时按传入变量填充，未提供的变量保留占位符原样。

模板分段约定（``prompt_content`` 字段内）：
- 用 ``---USER---`` 分隔系统提示词与用户消息；
- 未使用分隔符时，整段视为用户消息，系统提示词回退到内置默认。

最小落地范围：标题摘要生成(``title_generation`` / ``summary_generation``)链路先接通，
其余任务的内置模板仅作为后台可编辑的默认占位，不改变原有调用行为。
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from app.db.database import execute_one

logger = logging.getLogger(__name__)

# 模板分段分隔符
USER_SECTION_SEPARATOR = "---USER---"

# 内容类型默认值（通用内容）
DEFAULT_CONTENT_TYPE = "general"

# 占位符正则：{name}（不含花括号嵌套）
_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")


# ── 内置默认模板（数据库无记录时兜底） ──────────────────────────────
# 每个模板含 system / user 两段，variables 声明可用变量，便于后台提示。

BUILTIN_PROMPT_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "title_generation": {
        "name": "标题生成默认模板",
        "content_type": DEFAULT_CONTENT_TYPE,
        "system": (
            "你是一个严谨的新闻编辑。你的唯一任务是根据给定的新闻原文生成标题和摘要。\n\n"
            "【核心原则 — 必须严格遵守】\n"
            "1. 禁止编造：不得添加原文中不存在的任何事实、数据、人名、地名、时间、数字、引语。\n"
            "2. 禁止推测：不得对原文未提及的背景、原因、影响、趋势进行推断或延伸。\n"
            "3. 禁止评价：不得加入主观评价、价值判断或情绪化表述。\n"
            "4. 忠于原文：摘要中的每一条信息都必须能在原文中找到明确依据。宁可少写，不可编造。\n"
            "5. 信息保真：不要改写原文数据的数值，不要替换专有名词，不要泛化具体信息。\n\n"
            "【标题要求】\n"
            "{title_instruction}\n"
            "必须生成恰好 {title_count} 个候选标题，每个标题之间应有角度差异。\n\n"
            "【摘要要求】\n"
            "{type_instruction}\n"
            "{style_instruction}\n"
            "{length_instruction}\n\n"
            "【输出格式】\n"
            "你必须严格返回合法的 JSON，不要包含 markdown 代码块标记或任何其他文字。"
        ),
        "user": (
            "请根据以下新闻文本生成标题和摘要。\n\n"
            "参考信息（如与原文冲突，以原文为准）：\n"
            "- 关键词：{keywords}\n"
            "- 六要素：{elements_json}\n\n"
            "新闻原文：\n"
            "{text}\n\n"
            "请生成：\n"
            "1. candidate_titles: 恰好 {title_count} 个候选标题（字符串数组）\n"
            "2. {length_instruction}\n\n"
            "返回 JSON 示例：\n"
            "{\"candidate_titles\": [\"标题1\", \"标题2\", \"标题3\"], {length_hint}}"
        ),
        "variables": [
            "text", "title_count", "title_style", "title_instruction",
            "summary_type", "type_instruction", "summary_style", "style_instruction",
            "summary_length", "length_instruction", "length_hint", "keywords", "elements_json",
        ],
    },
    "summary_generation": {
        "name": "摘要生成默认模板",
        "content_type": DEFAULT_CONTENT_TYPE,
        "system": (
            "你是一个严谨的新闻编辑，请根据新闻原文生成客观、忠于原文的摘要。\n"
            "禁止编造原文没有的事实，禁止主观评价，摘要信息必须能在原文中找到依据。"
        ),
        "user": (
            "请根据以下新闻文本生成摘要。\n\n"
            "新闻原文：\n{text}\n\n"
            "要求：{length_instruction}\n"
            "请严格返回合法 JSON，不要包含 markdown 或额外解释。"
        ),
        "variables": ["text", "length_instruction", "length_hint"],
    },
    "keyword_extraction": {
        "name": "关键词提取默认模板",
        "content_type": DEFAULT_CONTENT_TYPE,
        "system": "你是一个专业的新闻关键词提取助手。从新闻文本中提取最重要的关键词，返回 JSON 格式。",
        "user": (
            "请从以下新闻文本中提取 5-10 个最重要的关键词，按重要性排序。\n\n"
            "对于每个关键词，提供：\n"
            "- word: 关键词\n"
            "- weight: 重要性权重 (0-1)\n"
            "- type: 类型（核心主题/技术突破/市场表现/产业配套/行业指标 等）\n\n"
            "新闻文本：\n{text}\n\n"
            "请严格返回 JSON 格式：\n"
            "{\"keywords\": [{\"word\": \"...\", \"weight\": 0.95, \"type\": \"...\"}], \"total_count\": 5}"
        ),
        "variables": ["text"],
    },
    "element_extraction": {
        "name": "要素提取默认模板",
        "content_type": DEFAULT_CONTENT_TYPE,
        "system": "你是一个专业的新闻分析助手。从新闻文本中提取六要素（5W1H），返回 JSON 格式。每个要素必须填写，如果原文未提及则填未知。",
        "user": (
            "请从以下新闻文本中提取新闻六要素（5W1H），必须全部填写，不能为空：\n\n"
            "- who: 涉及的人物/组织/机构\n"
            "- what: 核心事件是什么\n"
            "- when: 事件发生时间\n"
            "- where: 事件发生地点\n"
            "- why: 事件原因/背景\n"
            "- how: 如何发生/进展\n\n"
            "新闻文本：\n{text}"
        ),
        "variables": ["text"],
    },
    "consistency_check": {
        "name": "一致性检查默认模板",
        "content_type": DEFAULT_CONTENT_TYPE,
        "system": "你是一个严谨的新闻质检编辑。请核对生成的标题与摘要是否忠于原文，识别事实幻觉与敏感风险，返回 JSON 格式。",
        "user": (
            "请核对以下原文与生成内容的一致性。\n\n"
            "原文：\n{source_text}\n\n"
            "生成标题：{generated_title}\n"
            "生成摘要：{generated_summary}\n\n"
            "请从内容一致性、事实幻觉、敏感风险三个维度给出检查结论与改进建议。"
        ),
        "variables": ["source_text", "generated_title", "generated_summary"],
    },
    "timeline_generation": {
        "name": "时间线生成默认模板",
        "content_type": DEFAULT_CONTENT_TYPE,
        "system": "你是一个新闻事件脉络编辑助手。请按发布时间梳理多源新闻，形成事件脉络时间线。",
        "user": (
            "请根据以下新闻条目梳理事件脉络时间线，按事件时间排序。\n\n"
            "新闻条目：\n{news_items}"
        ),
        "variables": ["news_items"],
    },
    "ai_chat": {
        "name": "AI 对话默认模板",
        "content_type": DEFAULT_CONTENT_TYPE,
        "system": "你是一个专业的AI新闻助手，专注于回答新闻相关问题。请根据用户的问题提供简洁、准确、有价值的回答。",
        "user": "{question}",
        "variables": ["question", "context"],
    },
}


def render_template(text: Optional[str], variables: Dict[str, Any]) -> str:
    """安全渲染模板：仅替换已知占位符，未提供的变量保留 ``{name}`` 原样。"""
    if not text:
        return ""

    def _sub(match: re.Match) -> str:
        key = match.group(1)
        if key in variables:
            return str(variables[key])
        return match.group(0)

    return _PLACEHOLDER_RE.sub(_sub, text)


def _split_sections(content: str) -> Tuple[str, str]:
    """把模板内容拆成 (system, user) 两段。"""
    if USER_SECTION_SEPARATOR in content:
        system, user = content.split(USER_SECTION_SEPARATOR, 1)
        return system.strip(), user.strip()
    return "", content.strip()


def _builtin_template(function_type: str) -> Dict[str, Any]:
    return BUILTIN_PROMPT_TEMPLATES.get(function_type, BUILTIN_PROMPT_TEMPLATES["ai_chat"])


def _load_db_template(function_type: str, content_type: str) -> Optional[Dict[str, Any]]:
    """从数据库读取指定任务的启用默认模板；优先匹配内容类型，其次 general。"""
    row = execute_one(
        """
        SELECT name, function_type, content_type, prompt_content, variables_json,
               version, status, is_default, remark
        FROM ai_prompt_template
        WHERE function_type = %s AND status = 1
        ORDER BY (content_type = %s) DESC, is_default DESC, updated_at DESC
        LIMIT 1
        """,
        [function_type, content_type],
    )
    if not row:
        # 回退到通用内容类型模板
        if content_type != DEFAULT_CONTENT_TYPE:
            row = execute_one(
                """
                SELECT name, function_type, content_type, prompt_content, variables_json,
                       version, status, is_default, remark
                FROM ai_prompt_template
                WHERE function_type = %s AND status = 1 AND content_type = %s
                ORDER BY is_default DESC, updated_at DESC
                LIMIT 1
                """,
                [function_type, DEFAULT_CONTENT_TYPE],
            )
    return row


def get_template(function_type: str, content_type: str = DEFAULT_CONTENT_TYPE) -> Dict[str, Any]:
    """获取指定任务的模板（数据库优先，内置兜底）。

    返回 dict: system / user / name / version / source / variables。
    """
    db_row = _load_db_template(function_type, content_type)
    builtin = _builtin_template(function_type)

    if db_row:
        system, user = _split_sections(db_row.get("prompt_content") or "")
        if not system:
            system = builtin.get("system", "")
        variables: List[str] = []
        try:
            import json

            raw_vars = db_row.get("variables_json")
            if isinstance(raw_vars, str) and raw_vars:
                variables = json.loads(raw_vars)
            elif isinstance(raw_vars, list):
                variables = raw_vars
        except Exception:  # noqa: BLE001
            variables = []
        if not variables:
            variables = builtin.get("variables", [])
        return {
            "system": system,
            "user": user,
            "name": db_row.get("name") or builtin["name"],
            "version": db_row.get("version") or "v1",
            "source": "database",
            "variables": variables,
        }

    return {
        "system": builtin.get("system", ""),
        "user": builtin.get("user", ""),
        "name": builtin["name"],
        "version": "v1",
        "source": "builtin",
        "variables": builtin.get("variables", []),
    }


def render_prompt(
    function_type: str,
    variables: Dict[str, Any],
    content_type: str = DEFAULT_CONTENT_TYPE,
    override: Optional[str] = None,
) -> Tuple[str, str]:
    """渲染模板，返回 (system_prompt, user_message)。

    Args:
        function_type: 处理任务类型，对应 ai_prompt_template.function_type。
        variables: 模板占位符变量。
        content_type: 内容类型，如 news/paper/post，默认 general。
        override: 外部传入的模板覆盖文本（优先级最高），格式同数据库模板。
    """
    template = get_template(function_type, content_type=content_type)

    system_text = template["system"]
    user_text = template["user"]

    if override and override.strip():
        system_text, user_text = _split_sections(override)
        if not system_text:
            system_text = template["system"]

    system_prompt = render_template(system_text, variables)
    user_message = render_template(user_text, variables)
    return system_prompt, user_message
