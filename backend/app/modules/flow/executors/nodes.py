"""节点执行器实现。

每个类对应一个 task_node.node_key，负责：
1. 从 ExecContext 拼出 ai-service 需要的入参；
2. 调用 AI 能力；
3. 把结果整理成稳定的输出结构，供下游节点与前端展示。
"""

from __future__ import annotations

from typing import Any

from app.db.database import execute_query
from app.modules.flow.ai_client import call_ai
from app.modules.flow.executors.base import (
    ExecContext,
    NodeExecutionError,
    NodeExecutor,
    normalize_blank_lines,
    strip_html,
)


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
        data = call_ai("generate-title-summary", payload)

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
