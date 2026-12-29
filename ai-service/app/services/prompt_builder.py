"""提示词拼装（模板配置化）。

主文案来自 ``prompt_templates.py`` 内置模板，可被请求传入的 ``prompt_override`` 覆盖；
摘要长短模式相关的结构化指令仍按 summary_mode 计算后作为变量填入模板。
"""

from __future__ import annotations

from typing import List, Optional

from app.schemas.generate import GenerateRequest
from app.services.prompt_templates import render_prompt


def _summary_mode_sections(summary_mode: str) -> tuple[str, str]:
    """按摘要模式返回 (summary_prompt 指令段, return_field 字段提示)。"""
    if summary_mode == "short":
        summary_prompt = """2. 摘要生成：
   - 仅生成短摘要（summary_short）
   - 长度：50-150 字
   - 要求：高度浓缩核心信息，只保留最重要的事实和数据
   - 不要包含任何背景信息或分析"""
        return_field = '"summary_short": "短摘要文本（50-150字）"'
    elif summary_mode == "long":
        summary_prompt = """2. 摘要生成：
   - 仅生成长摘要（summary_long）
   - 长度：300-600 字
   - 要求：详细展开关键内容，包含背景信息、具体数据、分析解读
   - 必须包含短摘要中没有的额外细节和深度信息"""
        return_field = '"summary_long": "长摘要文本（300-600字）"'
    summary_prompt = """2. 摘要生成：
   - 短摘要（summary_short）：50-150 字，高度浓缩核心信息
   - 长摘要（summary_long）：300-600 字，详细展开关键内容
   - 长短摘要必须有明显区别，长摘要应包含短摘要没有的背景、细节和分析"""
    return_field = '"summary_short": "短摘要文本（50-150字）",\n  "summary_long": "长摘要文本（300-600字）"'
    return summary_prompt, return_field


def build_generate_variables(
    request: GenerateRequest, summary_mode: str = "both"
) -> dict:
    """拼装模板渲染所需变量。"""
    summary_prompt, return_field = _summary_mode_sections(summary_mode)
    summary_type_desc = "抽取原文关键句" if request.summary_type == "extract" else "重新概括组织"
    return {
        "input_text": request.input_text,
        "title_count": request.title_count,
        "title_style": request.title_style,
        "summary_style": request.summary_style,
        "summary_type_desc": summary_type_desc,
        "summary_prompt": summary_prompt,
        "return_field": return_field,
    }


def build_generate_prompt(
    request: GenerateRequest,
    summary_mode: str = "both",
    prompt_override: Optional[str] = None,
) -> str:
    """构造标题摘要生成的 user prompt。

    参数：
    - summary_mode: "short" | "long" | "both"
    - prompt_override: 后台/请求传入的覆盖模板文本，为空则用内置默认模板
    """
    variables = build_generate_variables(request, summary_mode)
    _system, user_prompt = render_prompt(
        "title_summary", variables, override=prompt_override
    )
    return user_prompt


def build_messages(
    request: GenerateRequest,
    summary_mode: str = "both",
    prompt_override: Optional[str] = None,
) -> list[dict]:
    """构造消息列表供 LLM 调用。

    返回格式：
    [{"role": "system", "content": "..."}, {"role": "user", "content": "..."}]
    （无 system 段时仅返回 user 消息）
    """
    variables = build_generate_variables(request, summary_mode)
    system_prompt, user_prompt = render_prompt(
        "title_summary", variables, override=prompt_override
    )
    messages: List[dict] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": user_prompt})
    return messages
