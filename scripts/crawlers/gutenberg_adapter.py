"""Project Gutenberg 中文公版小说内容源适配器。

把 ``gutenberg_novel_crawler`` 接到内容源注册表上，后台“内容源”里点“立即抓取”即可跑一次。
抓取参数来自 ``content_source.config_json``：
    {"books": [{"gutenberg_id": 25128, ...}], "sleep": 1.0, "limit_chapters": 0}

说明：原爬虫脚本是 argparse 入口、只返回退出码，这里用抓取前后 ``novel`` 表行数差
估算 ``inserted``；``skipped`` / ``failed`` 以脚本退出码与抓取日志为准。
"""

from __future__ import annotations

import os
from typing import Any

from scripts.crawlers import base
from scripts.crawlers import gutenberg_novel_crawler as crawler

ADAPTER_KEY = "gutenberg_novel_adapter"


def _build_argv(config: dict[str, Any]) -> list[str]:
    argv = [
        "--db-name", os.getenv("DB_NAME", crawler.DEFAULT_DB_NAME),
        "--sleep", str(config.get("sleep") or 1.0),
    ]
    limit = config.get("limit_chapters") or 0
    if limit:
        argv.extend(["--limit-chapters", str(int(limit))])
    book_ids = [
        str(int(book["gutenberg_id"]))
        for book in (config.get("books") or [])
        if isinstance(book, dict) and book.get("gutenberg_id")
    ]
    for book_id in book_ids:
        argv.extend(["--book-id", book_id])
    return argv


def _novel_count(db_name: str) -> int:
    """抓取前后 novel 扩展表行数，用来估算新增回目数。"""
    try:
        conn = crawler.get_db_connection(db_name)
    except Exception:  # noqa: BLE001 - 首次抓取时表可能还不存在
        return 0
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS c FROM `novel`")
            row = cur.fetchone() or {}
            return int(row.get("c") or 0)
    except Exception:  # noqa: BLE001
        return 0
    finally:
        conn.close()


@base.register(ADAPTER_KEY)
def crawl(source: dict) -> dict:
    config = source.get("config_json") or {}
    if not isinstance(config, dict):
        config = {}
    db_name = os.getenv("DB_NAME", crawler.DEFAULT_DB_NAME)
    before = _novel_count(db_name)
    exit_code = crawler.main(_build_argv(config))
    after = _novel_count(db_name)
    return {
        "inserted": max(after - before, 0),
        "updated": 0,
        "skipped": 0,
        "failed": 0 if exit_code == 0 else 1,
        "message": "" if exit_code == 0 else f"抓取脚本退出码 {exit_code}",
    }
