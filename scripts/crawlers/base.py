"""内容源适配器薄约定。

新增一个内容源只需要两步：
1. 在本目录新建一个模块（如 ``my_source_crawler.py``）；
2. 用 ``@register("adapter_key")`` 装饰一个 ``crawl(source)`` 函数。

``adapter_key`` 与 ``content_source.adapter_key`` 字段一一对应。
``source`` 是 ``content_source`` 表的一行（``config_json`` 已解析为 dict）。
``crawl`` 返回 dict，约定字段：

    inserted / updated / skipped / failed  int
    message                                str（可选，失败原因或备注）

之后在后台“内容源”里点“立即抓取”即可跑一次；未注册的 adapter_key 会抛
``AdapterNotFound``，后台会提示“适配器未实现”。
"""

from __future__ import annotations

import importlib
import json
import logging
import pkgutil
from pathlib import Path
from typing import Any, Callable, Dict

logger = logging.getLogger(__name__)

# adapter_key -> crawl(source) 函数
ADAPTER_REGISTRY: Dict[str, Callable[[dict], Any]] = {}

_PACKAGE = __name__.rsplit(".", 1)[0]


class AdapterNotFound(Exception):
    """adapter_key 没有对应的抓取实现。"""


def register(adapter_key: str) -> Callable[[Callable[[dict], Any]], Callable[[dict], Any]]:
    """注册一个内容源适配器。"""

    def decorator(func: Callable[[dict], Any]) -> Callable[[dict], Any]:
        ADAPTER_REGISTRY[adapter_key] = func
        return func

    return decorator


def discover_adapters() -> None:
    """导入本目录下所有模块，触发 ``@register`` 注册（base 自身除外）。

    单个模块导入失败（依赖缺失等）只跳过它本身，不影响其他适配器。
    """
    current_dir = str(Path(__file__).resolve().parent)
    for info in pkgutil.iter_modules([current_dir]):
        if info.name == "base" or info.name.startswith("_"):
            continue
        try:
            importlib.import_module(f"{_PACKAGE}.{info.name}")
        except Exception as exc:  # noqa: BLE001
            logger.warning("跳过抓取脚本 %s：%s", info.name, exc)


def get_adapter(adapter_key: str) -> Callable[[dict], Any]:
    """按 adapter_key 取适配器，取不到抛 ``AdapterNotFound``。"""
    discover_adapters()
    adapter = ADAPTER_REGISTRY.get(adapter_key)
    if adapter is None:
        raise AdapterNotFound(f"适配器未实现: {adapter_key}")
    return adapter


def run_source(source: dict) -> dict:
    """跑一次某个内容源，返回统一的结果 dict。

    source: content_source 表的一行；config_json 的字符串会自动解析为 dict。
    """
    adapter = get_adapter(str(source.get("adapter_key") or ""))

    normalized = dict(source)
    config = normalized.get("config_json")
    if isinstance(config, str):
        try:
            normalized["config_json"] = json.loads(config) if config.strip() else {}
        except json.JSONDecodeError:
            normalized["config_json"] = {}

    result = adapter(normalized) or {}
    return {
        "inserted": int(result.get("inserted") or 0),
        "updated": int(result.get("updated") or 0),
        "skipped": int(result.get("skipped") or 0),
        "failed": int(result.get("failed") or 0),
        "message": str(result.get("message") or ""),
    }
