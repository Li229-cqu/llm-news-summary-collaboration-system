"""提示词模板配置化（AI 服务侧）。

- 内置默认模板按「处理任务(function_type)」组织；
- 支持请求传入 ``prompt_override`` 覆盖模板文本，优先级最高；
- 模板文本使用 ``{变量名}`` 占位符，未提供的变量保留原样。

说明：AI 服务不直连业务库，模板默认值以这里的内置字典为准；
后台编辑后的模板由 backend 在调用时通过 ``prompt_override`` 透传下来。
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

USER_SECTION_SEPARATOR = "---USER---"

_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")


BUILTIN_PROMPT_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "title_summary": {
        "system": "",
        "user": (
            "你是一个专业的新闻编辑 AI。根据以下要求生成新闻标题、摘要和分析结果。\n\n"
            "【输入新闻】\n"
            "{input_text}\n\n"
            "【生成要求】\n"
            "1. 标题数量：{title_count} 个\n"
            "   - 风格：{title_style}\n"
            "   - 生成高质量、不同角度的标题\n\n"
            "{summary_prompt}\n\n"
            "3. 关键词提取：自动识别 3-8 个关键词\n"
            "4. 新闻要素识别：识别 who、what、when、where、why、how\n"
            "5. 一致性评估：评分 0-100，风险等级 low/medium/high\n\n"
            "【返回格式】\n"
            "只返回一个 JSON 对象，不要 markdown 包裹，不要代码块，不要任何解释文字。\n\n"
            "JSON 结构：\n"
            "{\n"
            '  "candidate_titles": ["标题1", "标题2", ...],\n'
            "  {return_field},\n"
            '  "summary_points": ["要点1", "要点2", "要点3"],\n'
            '  "keywords": ["关键词1", "关键词2", ...],\n'
            '  "elements": {\n'
            '    "who": "新闻主体",\n'
            '    "what": "新闻事件",\n'
            '    "when": "新闻时间",\n'
            '    "where": "新闻地点",\n'
            '    "why": "新闻原因",\n'
            '    "how": "新闻方式"\n'
            "  },\n"
            '  "consistency": {\n'
            '    "score": 85,\n'
            '    "risk_level": "low",\n'
            '    "issues": ["潜在问题1"],\n'
            '    "suggestions": ["改进建议1"]\n'
            "  }\n"
            "}\n\n"
            "【字段规则】\n"
            "- candidate_titles 的数量必须恰好等于 {title_count}\n"
            "- risk_level 只能是 low、medium、high 之一\n"
            "- score 必须是 0-100 之间的整数\n"
            "- keywords 数量建议 3-8 个\n"
            "- elements 的所有字段都必须有实际内容\n"
            "- 标题和摘要必须忠于原文，不要编造原文没有的信息\n\n"
            "【开始生成】\n"
            "请直接返回 JSON，不要其他内容。"
        ),
        "variables": [
            "input_text", "title_count", "title_style", "summary_prompt", "return_field",
        ],
    },
}


def render_template(text: Optional[str], variables: Dict[str, Any]) -> str:
    """安全渲染：仅替换已知占位符，缺失变量保留 ``{name}`` 原样。"""
    if not text:
        return ""

    def _sub(match: re.Match) -> str:
        key = match.group(1)
        return str(variables[key]) if key in variables else match.group(0)

    return _PLACEHOLDER_RE.sub(_sub, text)


def _split_sections(content: str) -> Tuple[str, str]:
    if USER_SECTION_SEPARATOR in content:
        system, user = content.split(USER_SECTION_SEPARATOR, 1)
        return system.strip(), user.strip()
    return "", content.strip()


def render_prompt(
    function_type: str,
    variables: Dict[str, Any],
    override: Optional[str] = None,
) -> Tuple[str, str]:
    """渲染模板，返回 (system_prompt, user_message)。

    Args:
        function_type: 任务类型，对应内置模板字典的 key。
        variables: 模板占位符变量。
        override: 外部覆盖模板文本（优先级最高），格式同内置模板。
    """
    builtin = BUILTIN_PROMPT_TEMPLATES.get(function_type, BUILTIN_PROMPT_TEMPLATES["title_summary"])
    system_text = builtin.get("system", "")
    user_text = builtin.get("user", "")

    if override and override.strip():
        system_text, user_text = _split_sections(override)
        if not system_text:
            system_text = builtin.get("system", "")

    return render_template(system_text, variables), render_template(user_text, variables)
