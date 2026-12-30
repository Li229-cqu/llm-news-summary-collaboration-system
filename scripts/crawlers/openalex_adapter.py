"""OpenAlex 论文内容源适配器。

把 ``openalex_paper_crawler`` 接到内容源注册表上，后台点“立即抓取”即可跑一次。
抓取参数来自 ``content_source.config_json``：
    {"mailto": "...", "sleep": 0.3, "update_existing": false,
     "languages": {"zh": {"target": 20, "queries": [...]}, "en": {...}}}
"""

from __future__ import annotations

import os
from typing import Any

from scripts.crawlers import base
from scripts.crawlers import openalex_paper_crawler as crawler

ADAPTER_KEY = "openalex_paper_adapter"


def _build_args(config: dict[str, Any]):
    argv = [
        "--db-name", os.getenv("DB_NAME", crawler.DEFAULT_DB_NAME),
        "--mailto", str(config.get("mailto") or crawler.DEFAULT_MAILTO),
        "--sleep", str(config.get("sleep") or 0.3),
    ]
    if config.get("update_existing"):
        argv.append("--update-existing")
    return crawler.parse_args(argv)


@base.register(ADAPTER_KEY)
def crawl(source: dict) -> dict:
    config = source.get("config_json") or {}
    if not isinstance(config, dict):
        config = {}
    languages = config.get("languages") or crawler.default_languages()
    stats = crawler.run_crawl(_build_args(config), languages)
    return {
        "inserted": stats["inserted"],
        "updated": stats["updated"],
        "skipped": stats["skipped"],
        "failed": stats["failed"],
        "message": "",
    }
