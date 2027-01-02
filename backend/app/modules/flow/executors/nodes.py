"""节点执行器实现。

每个类对应一个 task_node.node_key，负责：
1. 从 ExecContext 拼出 ai-service 需要的入参；
2. 调用 AI 能力；
3. 把结果整理成稳定的输出结构，供下游节点与前端展示。
"""

from __future__ import annotations

import logging
import re
from typing import Any

from app.db.database import execute_one, execute_query
from app.modules.ai.prompt_templates import BUILTIN_PROMPT_TEMPLATES, render_template
from app.modules.flow.ai_client import call_ai
from app.modules.flow.executors.base import (
    ExecContext,
    NodeExecutionError,
    NodeExecutor,
    normalize_blank_lines,
    strip_html,
)

logger = logging.getLogger(__name__)

# 与后台模板 / ai-service 约定一致的分段标记
PROMPT_SECTION_SEPARATOR = "---USER---"
# 透传给 AI 的正文上限，避免整本书级别的正文把提示词撑爆
PROMPT_TEXT_LIMIT = 6000

_SUMMARY_LENGTH_TEXT = {
    "short": "只生成短摘要（80-150 字）",
    "long": "只生成长摘要（300-600 字）",
    "both": "同时生成短摘要（80-150 字）和长摘要（300-600 字）",
}


def _content_type_code(content_type_id: Any) -> str:
    """内容类型 id → code（news/paper/novel…），查不到时退回 general。"""
    if not content_type_id:
        return "general"
    try:
        row = execute_one("SELECT code FROM content_type WHERE id = %s", (int(content_type_id),))
    except Exception:  # noqa: BLE001
        return "general"
    code = str((row or {}).get("code") or "").strip()
    return code or "general"


def _summary_variables(text: str, merged: dict[str, Any]) -> dict[str, Any]:
    """拼出后台 title_generation 模板所需的占位符变量。"""
    title_count = int(merged.get("title_count") or 3)
    title_style = str(merged.get("title_style") or "客观新闻型")
    summary_type = str(merged.get("summary_type") or "generate")
    summary_style = str(merged.get("summary_style") or "简明扼要")
    summary_length = str(merged.get("summary_length") or "both")

    length_instruction = _SUMMARY_LENGTH_TEXT.get(summary_length, _SUMMARY_LENGTH_TEXT["both"])
    return {
        "text": text[:PROMPT_TEXT_LIMIT],
        "title_count": title_count,
        "title_style": title_style,
        "title_instruction": f"标题风格为「{title_style}」，必须生成恰好 {title_count} 个角度不同的候选标题。",
        "summary_type": summary_type,
        "type_instruction": (
            "摘要要逐句从原文抽取关键句，不要改写。"
            if summary_type == "extract"
            else "摘要要重新组织语言概括原文要点，不要直接摘抄整段。"
        ),
        "summary_style": summary_style,
        "style_instruction": f"摘要风格为「{summary_style}」。",
        "summary_length": summary_length,
        "length_instruction": length_instruction,
        "length_hint": '"summary_short": "短摘要", "summary_long": "长摘要"',
        "keywords": "（无）",
        "elements_json": "{}",
    }


def _normalize_template_text(content: str) -> str:
    """统一花括号写法后比较：库里的种子模板会把 JSON 示例写成 ``{{...}}``。"""
    text = re.sub(r"\{+", "{", content or "")
    text = re.sub(r"\}+", "}", text)
    return text.strip()


def _admin_prompt_override(ctx: ExecContext, variables: dict[str, Any]) -> str:
    """后台「提示词模板」里的 title_generation 被人工改过时，渲染后透传给 ai-service。

    没改过（仍是内置默认文本）返回空串，交给 ai-service 用自己内置模板，
    保证「不动后台模板 = 行为不变」。
    """
    content_type = _content_type_code(ctx.content_type_id)
    try:
        row = execute_one(
            """
            SELECT prompt_content
            FROM ai_prompt_template
            WHERE function_type = 'title_generation' AND status = 1
            ORDER BY (content_type = %s) DESC, is_default DESC, updated_at DESC
            LIMIT 1
            """,
            (content_type,),
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("读取提示词模板失败，本次沿用 ai-service 默认模板：%s", exc)
        return ""

    raw = str((row or {}).get("prompt_content") or "").strip()
    if not raw:
        return ""

    builtin = BUILTIN_PROMPT_TEMPLATES["title_generation"]
    default_raw = (
        f"{builtin['system'].strip()}\n{PROMPT_SECTION_SEPARATOR}\n{builtin['user'].strip()}"
    )
    if _normalize_template_text(raw) == _normalize_template_text(default_raw):
        return ""  # 未被编辑过

    # 后台编辑过的模板：还原转义的双花括号，按变量渲染后透传
    rendered_raw = _normalize_template_text(raw)
    if PROMPT_SECTION_SEPARATOR in rendered_raw:
        system_text, user_text = rendered_raw.split(PROMPT_SECTION_SEPARATOR, 1)
    else:
        system_text, user_text = "", rendered_raw

    system_prompt = render_template(system_text, variables).strip()
    user_message = render_template(user_text, variables).strip()
    if not user_message:
        return ""
    if not system_prompt:
        return user_message
    return f"{system_prompt}\n{PROMPT_SECTION_SEPARATOR}\n{user_message}"


class CleanTextExecutor(NodeExecutor):
    """正文清洗：本地规则，不调用 AI。

    去掉残留 HTML、广告行、多余空白，输出 cleaned_text 供下游使用。
    """

    key = "clean_text"
    name = "正文清洗"

    def default_config(self) -> dict[str, Any]:
        return {"drop_lines": ["点击查看", "责任编辑", "原标题", "来源："]}

    def run(self, ctx: ExecContext, config: dict[str, Any]) -> dict[str, Any]:
        raw = ctx.text()
        if not raw:
            raise NodeExecutionError("内容为空，无法清洗")

        cleaned = normalize_blank_lines(strip_html(raw))
        drop_lines = [str(item) for item in (config.get("drop_lines") or []) if item]
        if drop_lines:
            kept = [
                line
                for line in cleaned.splitlines()
                if not any(line.startswith(prefix) for prefix in drop_lines)
            ]
            cleaned = "\n".join(kept).strip()

        if not cleaned:
            raise NodeExecutionError("清洗后正文为空")

        removed = max(0, len(raw) - len(cleaned))
        # 下游节点直接使用清洗后的文本
        ctx.outputs["clean_text"] = {"cleaned_text": cleaned, "removed_chars": removed}
        return {"cleaned_text": cleaned, "removed_chars": removed, "length": len(cleaned)}


class SummarizeExecutor(NodeExecutor):
    """标题摘要生成，对应 ai-service /ai/generate-title-summary。"""

    key = "summarize"
    name = "标题摘要生成"
    requires = ("clean_text",)

    def default_config(self) -> dict[str, Any]:
        return {
            "title_count": 3,
            "summary_type": "generate",
            "summary_style": "简明扼要",
            "title_style": "客观新闻型",
            "summary_length": "both",
        }

    def run(self, ctx: ExecContext, config: dict[str, Any]) -> dict[str, Any]:
        text = ctx.text()
        if not text:
            raise NodeExecutionError("内容为空，无法生成标题摘要")

        # 本轮执行时从侧栏「生成参数」带过来的临时覆盖，优先于节点/流程配置
        merged = dict(config)
        for param_key in ("title_count", "summary_type", "summary_style", "title_style", "summary_length"):
            value = ctx.param(param_key)
            if value not in (None, ""):
                merged[param_key] = value

        payload = {
            "input_text": text,
            "title_count": int(merged.get("title_count") or 3),
            "summary_type": merged.get("summary_type") or "generate",
            "summary_style": merged.get("summary_style") or "简明扼要",
            "title_style": merged.get("title_style") or "客观新闻型",
            "summary_length": merged.get("summary_length") or "both",
        }

        # 后台改过「提示词模板 → 标题摘要生成」时，把渲染结果随请求透传，
        # 让编排节点和智审生成页用同一套提示词；没改过则沿用 ai-service 默认模板。
        prompt_override = _admin_prompt_override(ctx, _summary_variables(text, merged))
        if prompt_override:
            payload["prompt_override"] = prompt_override

        data = call_ai("generate-title-summary", payload)
        if prompt_override:
            logger.info("summarize 节点已使用后台提示词模板（%s 字）", len(prompt_override))

        titles = [str(item) for item in (data.get("candidate_titles") or []) if item]
        output = {
            "candidate_titles": titles,
            "summary_short": data.get("summary_short") or "",
            "summary_long": data.get("summary_long") or "",
            "summary_points": data.get("summary_points") or [],
            "keywords": [str(item) for item in (data.get("keywords") or []) if item],
            "consistency": data.get("consistency") or {},
            "source": data.get("source") or "",
            "provider": data.get("provider") or "",
            "model": data.get("model") or "",
            "fallback_reason": data.get("fallback_reason") or "",
        }
        ctx.outputs[self.key] = output
        return output


class TagExtractExecutor(NodeExecutor):
    """标签与要素提取，对应 /ai/extract-elements。"""

    key = "tag_extract"
    name = "标签提取"
    requires = ("clean_text",)

    def default_config(self) -> dict[str, Any]:
        return {"max_tags": 8}

    def run(self, ctx: ExecContext, config: dict[str, Any]) -> dict[str, Any]:
        text = ctx.text()
        if not text:
            raise NodeExecutionError("内容为空，无法提取标签")

        data = call_ai("extract-elements", {"input_text": text})
        max_tags = int(config.get("max_tags") or 8)
        keywords = [str(item) for item in (data.get("keywords") or []) if item][:max_tags]
        output = {
            "keywords": keywords,
            "news_elements": data.get("news_elements") or {},
        }
        ctx.outputs[self.key] = output
        return output


class QualityCheckExecutor(NodeExecutor):
    """内容质检：拿「正文 + 生成的标题摘要」做一致性检查。"""

    key = "quality_check"
    name = "内容质检"
    requires = ("clean_text", "summarize")

    def default_config(self) -> dict[str, Any]:
        return {}

    def run(self, ctx: ExecContext, config: dict[str, Any]) -> dict[str, Any]:
        summary_output = ctx.output("summarize")
        title = (summary_output.get("candidate_titles") or [ctx.title])[0]
        summary = summary_output.get("summary_short") or summary_output.get("summary_long") or ctx.summary
        if not title or not summary:
            raise NodeExecutionError("缺少标题或摘要，无法质检（请先运行标题摘要生成）")

        data = call_ai(
            "check-consistency",
            {
                "source_text": ctx.text(),
                "generated_title": title,
                "generated_summary": summary,
            },
        )
        output = {
            "risk_level": data.get("risk_level") or "medium",
            "risk_label": data.get("risk_label") or "",
            "check_items": data.get("check_items") or [],
            "suggestions": data.get("suggestions") or [],
            "checked_title": title,
            "checked_summary": summary,
        }
        ctx.outputs[self.key] = output
        return output


class EditSuggestionsExecutor(NodeExecutor):
    """编辑建议：基于质检结果给出可执行修改意见。"""

    key = "edit_suggestions"
    name = "编辑建议"
    requires = ("quality_check",)

    def default_config(self) -> dict[str, Any]:
        return {}

    def run(self, ctx: ExecContext, config: dict[str, Any]) -> dict[str, Any]:
        summary_output = ctx.output("summarize")
        quality_output = ctx.output("quality_check")
        payload = {
            "text": ctx.text(),
            "title": (summary_output.get("candidate_titles") or [ctx.title])[0],
            "summary": summary_output.get("summary_short") or summary_output.get("summary_long") or ctx.summary,
            "keywords": summary_output.get("keywords") or ctx.output("tag_extract").get("keywords") or [],
            "consistency": quality_output or {},
        }
        data = call_ai("edit-suggestions", payload)
        output = {
            "suggestions": data.get("suggestions") or [],
            "overall_score": data.get("overall_score") or 0,
            "ready_to_publish": bool(data.get("ready_to_publish")),
        }
        ctx.outputs[self.key] = output
        return output


class CommentSummaryExecutor(NodeExecutor):
    """评论智能总结：读取当前内容的评论后交给 /ai/comment-summary。"""

    key = "comment_summary"
    name = "评论总结"
    requires = ()

    def default_config(self) -> dict[str, Any]:
        return {"max_comments": 100}

    def run(self, ctx: ExecContext, config: dict[str, Any]) -> dict[str, Any]:
        limit = max(1, min(int(config.get("max_comments") or 100), 200))
        rows = execute_query(
            """
            SELECT content
            FROM content_comment
            WHERE content_id = %s AND status = 1
            ORDER BY id DESC
            LIMIT %s
            """,
            (int(ctx.content_id), limit),
        )
        texts = [str(row.get("content") or "").strip() for row in rows]
        texts = [text for text in texts if text]
        if not texts:
            # 没有评论属于「无内容可总结」，不是执行失败：照常完成并返回空结果
            output = {
                "summary": "",
                "sentiment": "",
                "keywords": [],
                "key_points": [],
                "comment_count": 0,
                "source": "",
                "empty": True,
                "empty_reason": "该内容暂无评论",
            }
            ctx.outputs[self.key] = output
            return output

        data = call_ai("comment-summary", {"comments": texts})
        output = {
            "summary": data.get("summary") or "",
            "sentiment": data.get("sentiment") or "neutral",
            "keywords": data.get("keywords") or [],
            "key_points": data.get("key_points") or [],
            "comment_count": len(texts),
            "source": data.get("source") or "",
        }
        ctx.outputs[self.key] = output
        return output
