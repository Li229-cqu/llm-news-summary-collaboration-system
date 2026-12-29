"""统一内容（论文、小说等）查询服务。"""

from __future__ import annotations

import json
import re
from typing import Any, Optional

from app.db.database import execute_one, execute_query, execute_update

# 内容类型：5 = 小说连载
NOVEL_CONTENT_TYPE_ID = 5
# 列表卡片摘要截断长度
NOVEL_SUMMARY_LIMIT = 120


def _parse_json(value: Any, default: Any) -> Any:
    if isinstance(value, (list, dict)):
        return value
    if value in (None, ""):
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def _format_datetime(value: Any) -> str:
    if value is None:
        return ""
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value)


def _format_paper(row: dict[str, Any]) -> dict[str, Any]:
    extra = _parse_json(row.get("extra_json"), {})
    if not isinstance(extra, dict):
        extra = {}

    authors = _parse_json(row.get("paper_authors"), None)
    if authors is None:
        authors = extra.get("authors", [])
    if not isinstance(authors, list):
        authors = []

    keywords = _parse_json(row.get("paper_keywords"), None)
    if keywords is None:
        keywords = extra.get("keywords", [])
    if not isinstance(keywords, list):
        keywords = []

    tags = _parse_json(row.get("tags"), [])
    if not isinstance(tags, list):
        tags = []

    language = str(row.get("language") or extra.get("language") or "en")
    source_url = row.get("source_url") or extra.get("paper_url") or ""
    pdf_url = extra.get("pdf_url") or ""

    return {
        "id": int(row["id"]),
        "title": row.get("title") or "",
        "summary": row.get("summary") or "",
        "summary_short": row.get("summary_short") or "",
        "summary_long": row.get("summary_long") or "",
        "abstract": row.get("abstract") or row.get("summary") or "",
        "authors": authors,
        "author": ", ".join(str(name) for name in authors[:3]) + (" 等" if len(authors) > 3 else ""),
        "journal": row.get("journal") or extra.get("journal") or "",
        "doi": row.get("doi") or extra.get("doi") or "",
        "arxiv_id": row.get("arxiv_id") or extra.get("arxiv_id") or "",
        "publish_year": row.get("publish_year") or extra.get("publish_year"),
        "publish_time": _format_datetime(row.get("publish_time")),
        "language": language,
        "keywords": keywords,
        "tags": tags,
        "source": row.get("source") or "OpenAlex",
        "source_url": source_url,
        "pdf_url": pdf_url,
        "citation_count": int(extra.get("citation_count") or 0),
        "full_text_status": str(row.get("full_text_status") or "pending"),
        "full_text_chars": int(row.get("full_text_chars") or 0),
        "has_full_text": (
            str(row.get("full_text_status") or "") == "success"
            and int(row.get("full_text_chars") or 0) > 0
        ),
        "view_count": int(row.get("view_count") or 0),
        "like_count": int(row.get("like_count") or 0),
        "favorite_count": int(row.get("favorite_count") or 0),
        "comment_count": int(row.get("comment_count") or 0),
        "is_liked": False,
        "is_favorited": False,
    }


def get_paper_list(
    language: str = "all",
    page: int = 1,
    page_size: int = 12,
    keyword: str = "",
) -> dict[str, Any]:
    """获取已发布论文，可按 zh/en 语言分开筛选。"""
    page = max(page, 1)
    page_size = min(max(page_size, 1), 50)
    keyword = (keyword or "").strip()

    where_clauses = ["c.content_type_id = 2", "c.status = 1"]
    params: list[Any] = []

    if language in {"zh", "en"}:
        where_clauses.append("p.language = %s")
        params.append(language)

    if keyword:
        like = f"%{keyword}%"
        where_clauses.append(
            "(c.title LIKE %s OR c.summary LIKE %s OR p.abstract LIKE %s "
            "OR p.authors LIKE %s OR p.journal LIKE %s)"
        )
        params.extend([like, like, like, like, like])

    where_sql = " AND ".join(where_clauses)

    count_row = execute_one(
        f"""
        SELECT COUNT(*) AS total
        FROM `content` c
        INNER JOIN `paper` p ON p.content_id = c.id
        WHERE {where_sql}
        """,
        params,
    )
    total = int((count_row or {}).get("total") or 0)

    rows = execute_query(
        f"""
        SELECT
            c.id, c.title, c.summary, c.source, c.source_url, c.author,
            c.publish_time, c.tags, c.extra_json,
            p.doi, p.arxiv_id, p.journal, p.authors AS paper_authors,
            p.abstract, p.language, p.keywords AS paper_keywords, p.publish_year,
            p.full_text_status, p.full_text_chars,
            CASE
                WHEN p.full_text_status = 'success' AND COALESCE(p.full_text_chars, 0) > 0 THEN 1
                ELSE 0
            END AS has_full_text
        FROM `content` c
        INNER JOIN `paper` p ON p.content_id = c.id
        WHERE {where_sql}
        ORDER BY has_full_text DESC, c.publish_time DESC, c.id DESC
        LIMIT %s OFFSET %s
        """,
        params + [page_size, (page - 1) * page_size],
    )

    return {
        "list": [_format_paper(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "language": language,
    }


def get_paper_detail(content_id: int, current_user: Optional[Any] = None) -> dict[str, Any] | None:
    """获取论文详情和结构化正文块。"""
    row = execute_one(
        """
        SELECT
            c.*, p.doi, p.arxiv_id, p.journal, p.authors AS paper_authors,
            p.abstract AS paper_abstract, p.language, p.keywords AS paper_keywords,
            p.publish_year, p.page_count, p.full_text_status, p.full_text_source,
            p.full_text_chars, p.figure_count, p.full_text_at
        FROM `content` c
        INNER JOIN `paper` p ON p.content_id = c.id
        WHERE c.id = %s AND c.content_type_id = 2
        LIMIT 1
        """,
        (content_id,),
    )
    if not row:
        return None

    paper = _format_paper(row)
    paper["abstract"] = row.get("paper_abstract") or paper.get("abstract") or ""
    paper["page_count"] = row.get("page_count")
    paper["full_text_status"] = row.get("full_text_status") or "pending"
    paper["full_text_source"] = row.get("full_text_source") or ""
    paper["full_text_chars"] = int(row.get("full_text_chars") or 0)
    paper["figure_count"] = int(row.get("figure_count") or 0)
    paper["full_text_at"] = _format_datetime(row.get("full_text_at"))

    current_user_id = None
    if current_user is not None:
        current_user_id = (
            current_user.get("id") if isinstance(current_user, dict) else getattr(current_user, "id", None)
        )

    if current_user_id is not None:
        liked = execute_one(
            """
            SELECT id
            FROM user_like
            WHERE user_id = %s AND target_id = %s AND target_type = 'news'
            LIMIT 1
            """,
            [current_user_id, content_id],
        )
        favorited = execute_one(
            """
            SELECT id
            FROM favorite
            WHERE user_id = %s AND target_id = %s AND target_type = 'news'
            LIMIT 1
            """,
            [current_user_id, content_id],
        )
        paper["is_liked"] = liked is not None
        paper["is_favorited"] = favorited is not None

    execute_update(
        "UPDATE `content` SET view_count = view_count + 1, updated_at = NOW() WHERE id = %s",
        [content_id],
    )
    paper["view_count"] = int(paper.get("view_count") or 0) + 1

    block_rows = execute_query(
        """
        SELECT id, seq, block_type, text, asset_id, page_no, meta
        FROM `content_block`
        WHERE content_id = %s
        ORDER BY seq ASC, id ASC
        """,
        (content_id,),
    )

    asset_ids = [int(b["asset_id"]) for b in block_rows if b.get("asset_id")]
    asset_map: dict[int, dict[str, Any]] = {}
    if asset_ids:
        placeholders = ",".join(["%s"] * len(asset_ids))
        assets = execute_query(
            f"""
            SELECT id, url, mime, width, height, file_size, page_no, asset_type
            FROM `content_asset`
            WHERE id IN ({placeholders})
            """,
            asset_ids,
        )
        for asset in assets:
            asset_map[int(asset["id"])] = {
                "id": int(asset["id"]),
                "url": asset.get("url") or f"/api/content/assets/{asset['id']}/raw",
                "mime": asset.get("mime") or "image/jpeg",
                "width": asset.get("width"),
                "height": asset.get("height"),
                "file_size": asset.get("file_size"),
                "page_no": asset.get("page_no"),
                "asset_type": asset.get("asset_type"),
            }

    blocks: list[dict[str, Any]] = []
    for block in block_rows:
        meta = _parse_json(block.get("meta"), {})
        if not isinstance(meta, dict):
            meta = {}
        item = {
            "id": int(block["id"]),
            "seq": int(block["seq"]),
            "block_type": int(block["block_type"]),
            "text": block.get("text") or "",
            "page_no": block.get("page_no"),
            "meta": meta,
            "asset": asset_map.get(int(block["asset_id"])) if block.get("asset_id") else None,
        }
        blocks.append(item)

    paper["blocks"] = blocks
    has_text_block = any(block["block_type"] in {1, 2} and block["text"] for block in blocks)
    paper["has_full_text"] = (
        paper["full_text_status"] == "success"
        and paper["full_text_chars"] > 0
        and has_text_block
    )
    return paper


def get_asset_blob(asset_id: int) -> dict[str, Any] | None:
    """读取数据库内压缩图片二进制。"""
    return execute_one(
        """
        SELECT a.id, a.mime, b.data
        FROM `content_asset` a
        INNER JOIN `content_blob` b ON b.asset_id = a.id
        WHERE a.id = %s
        LIMIT 1
        """,
        (asset_id,),
    )


# ---------------------------------------------------------------------------
# 小说连载
# ---------------------------------------------------------------------------


def _strip_whitespace(value: Any) -> str:
    """压缩连续空白，用于列表摘要。"""
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _truncate(text: str, limit: int = NOVEL_SUMMARY_LIMIT) -> str:
    if len(text) <= limit:
        return text
    return f"{text[:limit]}…"


def split_paragraphs(text: str) -> list[str]:
    """把入库正文切成段落：优先按空行切，退化到单换行，最后整体成段。"""
    normalized = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    parts = [part.strip() for part in re.split(r"\n\s*\n", normalized) if part.strip()]
    if len(parts) <= 1:
        parts = [part.strip() for part in normalized.split("\n") if part.strip()]
    return parts


def _format_novel_chapter(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "book_key": row.get("book_key") or "",
        "book_title": row.get("book_title") or "",
        "author": row.get("novel_author") or row.get("author") or "",
        "chapter_no": int(row.get("chapter_no") or 0),
        "chapter_label": row.get("chapter_label") or "",
        "chapter_title": row.get("chapter_title") or "",
        "chapter_count": int(row.get("chapter_count") or 0),
        "char_count": int(row.get("char_count") or 0),
        "summary": _truncate(_strip_whitespace(row.get("summary"))),
        "summary_short": _strip_whitespace(row.get("summary_short")),
        "summary_long": _strip_whitespace(row.get("summary_long")),
        "publish_time": _format_datetime(row.get("publish_time")),
        "view_count": int(row.get("view_count") or 0),
        "like_count": int(row.get("like_count") or 0),
        "favorite_count": int(row.get("favorite_count") or 0),
        "comment_count": int(row.get("comment_count") or 0),
    }


def get_novel_books() -> list[dict[str, Any]]:
    """按书籍聚合，供首页书籍筛选使用。"""
    rows = execute_query(
        """
        SELECT
            n.book_key,
            MAX(n.book_title) AS book_title,
            MAX(n.author) AS author,
            COUNT(*) AS chapter_count,
            SUM(COALESCE(n.char_count, 0)) AS total_chars,
            MIN(n.chapter_no) AS first_chapter_no,
            MAX(n.chapter_no) AS last_chapter_no,
            MAX(COALESCE(n.chapter_count, 0)) AS declared_chapter_count,
            MAX(COALESCE(n.gutenberg_id, 0)) AS gutenberg_id,
            MAX(COALESCE(n.license, '')) AS license
        FROM `novel` n
        INNER JOIN `content` c ON c.id = n.content_id
        WHERE c.content_type_id = %s AND c.status = 1
        GROUP BY n.book_key
        ORDER BY COUNT(*) DESC, MIN(c.id) ASC
        """,
        (NOVEL_CONTENT_TYPE_ID,),
    )
    return [
        {
            "book_key": row.get("book_key") or "",
            "book_title": row.get("book_title") or "",
            "author": row.get("author") or "",
            "chapter_count": int(row.get("chapter_count") or 0),
            "total_chars": int(row.get("total_chars") or 0),
            "first_chapter_no": int(row.get("first_chapter_no") or 0),
            "last_chapter_no": int(row.get("last_chapter_no") or 0),
            "declared_chapter_count": int(row.get("declared_chapter_count") or 0),
            "gutenberg_id": int(row.get("gutenberg_id") or 0),
            "license": row.get("license") or "",
        }
        for row in rows
    ]


def get_novel_chapter_list(
    book_key: str = "",
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    """按回目分页返回小说章节，列表不返回正文。"""
    page = max(page, 1)
    page_size = min(max(page_size, 1), 50)
    book_key = (book_key or "").strip()

    where_clauses = ["c.content_type_id = %s", "c.status = 1"]
    params: list[Any] = [NOVEL_CONTENT_TYPE_ID]
    if book_key:
        where_clauses.append("n.book_key = %s")
        params.append(book_key)
    where_sql = " AND ".join(where_clauses)

    count_row = execute_one(
        f"""
        SELECT COUNT(*) AS total
        FROM `content` c
        INNER JOIN `novel` n ON n.content_id = c.id
        WHERE {where_sql}
        """,
        params,
    )
    total = int((count_row or {}).get("total") or 0)

    rows = execute_query(
        f"""
        SELECT
            c.id, c.title, c.summary, c.author, c.publish_time,
            c.view_count, c.like_count, c.favorite_count, c.comment_count,
            n.book_key, n.book_title, n.author AS novel_author,
            n.chapter_no, n.chapter_label, n.chapter_title,
            n.chapter_count, n.char_count
        FROM `content` c
        INNER JOIN `novel` n ON n.content_id = c.id
        WHERE {where_sql}
        ORDER BY n.book_key ASC, n.chapter_no ASC, c.id ASC
        LIMIT %s OFFSET %s
        """,
        params + [page_size, (page - 1) * page_size],
    )

    return {
        "list": [_format_novel_chapter(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "book_key": book_key,
    }


def get_novel_detail(content_id: int, current_user: Optional[Any] = None) -> dict[str, Any] | None:
    """获取单回详情：正文分段、同书目录、上一回/下一回。"""
    row = execute_one(
        """
        SELECT
            c.*, n.book_key, n.book_title, n.author AS novel_author,
            n.gutenberg_id, n.chapter_no, n.chapter_label, n.chapter_title,
            n.chapter_count, n.char_count, n.language AS novel_language,
            n.license, n.source_url AS novel_source_url
        FROM `content` c
        INNER JOIN `novel` n ON n.content_id = c.id
        WHERE c.id = %s AND c.content_type_id = %s
        LIMIT 1
        """,
        (content_id, NOVEL_CONTENT_TYPE_ID),
    )
    if not row:
        return None

    detail = _format_novel_chapter(row)
    paragraphs = split_paragraphs(row.get("content"))
    detail["content"] = row.get("content") or ""
    detail["paragraphs"] = paragraphs
    detail["source"] = row.get("source") or "Project Gutenberg 中文公版小说"
    detail["source_url"] = row.get("source_url") or row.get("novel_source_url") or ""
    detail["license"] = row.get("license") or ""
    detail["gutenberg_id"] = int(row.get("gutenberg_id") or 0)
    detail["language"] = row.get("novel_language") or ""
    detail["paragraph_count"] = len(paragraphs)
    detail["is_liked"] = False
    detail["is_favorited"] = False

    current_user_id = None
    if current_user is not None:
        current_user_id = (
            current_user.get("id") if isinstance(current_user, dict) else getattr(current_user, "id", None)
        )

    if current_user_id is not None:
        liked = execute_one(
            """
            SELECT id FROM user_like
            WHERE user_id = %s AND target_id = %s AND target_type = 'news'
            LIMIT 1
            """,
            [current_user_id, content_id],
        )
        favorited = execute_one(
            """
            SELECT id FROM favorite
            WHERE user_id = %s AND target_id = %s AND target_type = 'news'
            LIMIT 1
            """,
            [current_user_id, content_id],
        )
        detail["is_liked"] = liked is not None
        detail["is_favorited"] = favorited is not None

    # 同书目录：只取轻字段，供目录抽屉与上一回/下一回使用
    catalog_rows = execute_query(
        """
        SELECT c.id, n.chapter_no, n.chapter_label, n.chapter_title, n.char_count
        FROM `content` c
        INNER JOIN `novel` n ON n.content_id = c.id
        WHERE n.book_key = %s AND c.content_type_id = %s AND c.status = 1
        ORDER BY n.chapter_no ASC, c.id ASC
        """,
        (detail["book_key"], NOVEL_CONTENT_TYPE_ID),
    )
    catalog = [
        {
            "id": int(item["id"]),
            "chapter_no": int(item.get("chapter_no") or 0),
            "chapter_label": item.get("chapter_label") or "",
            "chapter_title": item.get("chapter_title") or "",
            "char_count": int(item.get("char_count") or 0),
        }
        for item in catalog_rows
    ]

    prev_id = None
    next_id = None
    for index, item in enumerate(catalog):
        if item["id"] == int(content_id):
            if index > 0:
                prev_id = catalog[index - 1]["id"]
            if index + 1 < len(catalog):
                next_id = catalog[index + 1]["id"]
            break

    detail["catalog"] = catalog
    detail["prev_id"] = prev_id
    detail["next_id"] = next_id

    execute_update(
        "UPDATE `content` SET view_count = view_count + 1, updated_at = NOW() WHERE id = %s",
        [content_id],
    )
    detail["view_count"] = int(detail.get("view_count") or 0) + 1
    return detail
