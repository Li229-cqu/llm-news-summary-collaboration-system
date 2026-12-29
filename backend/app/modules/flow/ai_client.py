"""AI 能力调用客户端。

统一封装对 ai-service 的 HTTP 调用：拼 URL、解响应包、抛可读错误。
所有节点执行器都通过这里访问 AI 能力，避免各自拼请求。
"""

from __future__ import annotations

from typing import Any

import httpx

from app.core.config import settings


class AIUnavailableError(RuntimeError):
    """AI 服务不可用或返回异常，供执行器标记节点失败。"""


def call_ai(function: str, payload: dict[str, Any], timeout: float = 60.0) -> dict[str, Any]:
    """调用 ai-service 的单个能力端点，返回 data 部分。

    ai-service 的响应形如 {"code": 200, "message": "success", "data": {...}}，
    这里统一剥出 data；若返回非包装结构则原样返回。
    """
    base = (settings.ai_service_url or "").rstrip("/")
    if not base:
        raise AIUnavailableError("未配置 AI 服务地址（AI_SERVICE_URL）")

    url = f"{base}/ai/{function}"
    try:
        response = httpx.post(url, json=payload, timeout=timeout)
    except httpx.HTTPError as exc:  # 连接拒绝、超时、DNS 等
        raise AIUnavailableError(f"AI 服务不可用：{exc}") from exc

    if response.status_code >= 400:
        detail = response.text[:200]
        raise AIUnavailableError(f"AI 服务返回 {response.status_code}：{detail}")

    try:
        body = response.json()
    except ValueError as exc:
        raise AIUnavailableError("AI 服务返回内容不是合法 JSON") from exc

    if not isinstance(body, dict):
        return {}
    data = body.get("data")
    if isinstance(data, dict):
        return data
    return body
