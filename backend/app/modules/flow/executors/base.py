"""节点执行器基类与执行上下文。

设计要点：
- 每个节点一个 NodeExecutor 子类，key 与 task_node.node_key 一一对应；
- requires 声明前置节点，执行时自动补齐（闭包），避免用户漏勾导致空跑；
- 节点只负责「输入怎么拼、AI 怎么调、结果怎么存」，调度与落库由 runner 统一处理。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class ExecContext:
    """一次执行内共享的上下文，下游节点从 outputs 取上游结果。"""

    content_id: int
    content_type_id: Optional[int]
    title: str = ""
    summary: str = ""
    content: str = ""
    source: str = ""
    publish_time: str = ""
    params: dict[str, Any] = field(default_factory=dict)
    outputs: dict[str, dict[str, Any]] = field(default_factory=dict)

    def text(self) -> str:
        """取用于 AI 处理的正文，依次回退到摘要、标题。"""
        for candidate in (self.content, self.summary, self.title):
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
        return ""

    def output(self, node_key: str) -> dict[str, Any]:
        return self.outputs.get(node_key) or {}

    def param(self, name: str, default: Any = None) -> Any:
        value = self.params.get(name, None)
        return default if value in (None, "") else value

    def merged_config(self, node_config: Optional[dict[str, Any]], defaults: dict[str, Any]) -> dict[str, Any]:
        """节点默认配置 + 流程级配置，流程配置优先。"""
        merged = dict(defaults or {})
        if isinstance(node_config, dict):
            merged.update({k: v for k, v in node_config.items() if k != "requires"})
        return merged


class NodeExecutionError(RuntimeError):
    """节点执行失败，runner 会把它记录为 failed 而不是让整批崩掉。"""


class NodeExecutor:
    """节点执行器基类。子类只需覆盖 key/name/requires/run。"""

    key: str = ""
    name: str = ""
    requires: tuple[str, ...] = ()

    def default_config(self) -> dict[str, Any]:
        return {}

    def requires_of(self, node_config: Optional[dict[str, Any]] = None) -> tuple[str, ...]:
        """优先使用库里的 requires 声明，缺省回退到代码声明。"""
        if isinstance(node_config, dict):
            declared = node_config.get("requires")
            if isinstance(declared, list):
                return tuple(str(item) for item in declared if item)
        return self.requires

    def run(self, ctx: ExecContext, config: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError


def strip_html(raw: str) -> str:
    """去掉残留的 HTML 标签与转义实体，供清洗节点复用。"""
    if not raw:
        return ""
    text = re.sub(r"<script[\s\S]*?</script>", " ", raw, flags=re.IGNORECASE)
    text = re.sub(r"<style[\s\S]*?</style>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = (
        text.replace("&nbsp;", " ")
        .replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", '"')
    )
    return text


def normalize_blank_lines(text: str) -> str:
    """压掉行尾空格与三个以上连续空行，保留段落分隔。"""
    lines = [line.strip() for line in (text or "").splitlines()]
    normalized: list[str] = []
    blank = 0
    for line in lines:
        if line:
            blank = 0
            normalized.append(line)
            continue
        blank += 1
        if blank <= 1:
            normalized.append("")
    return "\n".join(normalized).strip()
