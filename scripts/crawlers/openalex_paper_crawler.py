"""OpenAlex 中英文论文元数据爬虫。

目标库默认为 llm_content_v2_preview。论文主信息写入统一内容表 content，
扩展字段写入 paper，关键词同时写入 content.tags / content_tag，并记录 crawl_log。

只抓取开放的题录与摘要元数据，不下载 PDF 全文，避免版权和大文件存储问题。

用法（在项目根目录执行）：
    # 预览，不写库
    backend\\.venv\\Scripts\\python.exe scripts\\crawlers\\openalex_paper_crawler.py --dry-run

    # 中英文各 20 篇并写入云数据库
    $env:DB_NAME="llm_content_v2_preview"
    backend\\.venv\\Scripts\\python.exe scripts\\crawlers\\openalex_paper_crawler.py

    # 重复执行时更新已存在论文
    backend\\.venv\\Scripts\\python.exe scripts\\crawlers\\openalex_paper_crawler.py --update-existing
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pymysql
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ENV = PROJECT_ROOT / "backend" / ".env"
if BACKEND_ENV.exists():
    load_dotenv(BACKEND_ENV, override=False)

DEFAULT_DB_NAME = "llm_content_v2_preview"
API_BASE = "https://api.openalex.org/works"
SOURCE_NAME = "OpenAlex"
ADAPTER_KEY = "openalex_paper_adapter"
DEFAULT_MAILTO = "paper-seeder@example.com"

# 泛 AI / 计算机方向。使用 title_and_abstract.search 降低泛词误召回。
ZH_QUERIES = [
    "人工智能",
    "大语言模型",
    "机器学习",
    "深度学习",
    "自然语言处理",
    "计算机视觉",
    "推荐系统",
]
EN_QUERIES = [
    "artificial intelligence",
    "large language model",
    "machine learning",
    "deep learning",
    "natural language processing",
    "computer vision",
    "recommender system",
]

PAPER_DDL = """
CREATE TABLE IF NOT EXISTS `paper` (
  `content_id`    BIGINT UNSIGNED NOT NULL,
  `doi`           VARCHAR(128) DEFAULT NULL,
  `arxiv_id`      VARCHAR(64)  DEFAULT NULL,
  `journal`       VARCHAR(255) DEFAULT NULL,
  `authors`       JSON DEFAULT NULL,
  `abstract`      TEXT,
  `language`      VARCHAR(16) NOT NULL DEFAULT 'en' COMMENT 'zh=中文论文, en=英文论文',
  `keywords`      JSON DEFAULT NULL,
  `publish_year`  SMALLINT DEFAULT NULL,
  `page_count`    INT NOT NULL DEFAULT 0,
  `pdf_asset_id`  BIGINT UNSIGNED DEFAULT NULL,
  PRIMARY KEY (`content_id`),
  KEY `idx_paper_doi` (`doi`),
  KEY `idx_paper_arxiv_id` (`arxiv_id`),
  KEY `idx_paper_language` (`language`),
  KEY `idx_paper_publish_year` (`publish_year`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='论文扩展信息';
"""


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    text = html.unescape(str(value))
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def truncate(value: str, limit: int) -> str:
    value = value or ""
    return value if len(value) <= limit else value[: limit - 1] + "…"


def make_summary(abstract: str, limit: int = 500) -> str:
    abstract = clean_text(abstract)
    if len(abstract) <= limit:
        return abstract
    cut = abstract[:limit]
    best = -1
    for sep in ("。", "！", "？", ". ", "! ", "? "):
        pos = cut.rfind(sep)
        if pos > limit * 0.4:
            best = max(best, pos + len(sep))
    if best > 0:
        return cut[:best].strip()
    return cut.rstrip() + "…"


def reconstruct_abstract(inverted_index: dict[str, list[int]] | None) -> str:
    if not isinstance(inverted_index, dict):
        return ""
    positions: list[tuple[int, str]] = []
    for word, indexes in inverted_index.items():
        if not isinstance(indexes, list):
            continue
        for pos in indexes:
            try:
                positions.append((int(pos), word))
            except (TypeError, ValueError):
                continue
    return clean_text(" ".join(word for _, word in sorted(positions)))


def normalize_doi(value: Any) -> str | None:
    if not value:
        return None
    doi = str(value).strip()
    doi = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", doi, flags=re.IGNORECASE)
    doi = doi.strip()
    return truncate(doi, 128) or None


def extract_arxiv_id(work: dict[str, Any]) -> str | None:
    candidates: list[str] = []
    ids = work.get("ids") if isinstance(work.get("ids"), dict) else {}
    for key in ("arxiv", "doi"):
        if ids.get(key):
            candidates.append(str(ids[key]))
    if work.get("doi"):
        candidates.append(str(work["doi"]))
    for location in work.get("locations") or []:
        if not isinstance(location, dict):
            continue
        for key in ("landing_page_url", "pdf_url"):
            if location.get(key):
                candidates.append(str(location[key]))

    for text in candidates:
        match = re.search(r"(\d{4}\.\d{4,5})(?:v\d+)?", text)
        if match:
            return match.group(1)
        match = re.search(r"arxiv\.org/(?:abs|pdf)/([^/?#]+)", text, flags=re.IGNORECASE)
        if match:
            return truncate(match.group(1).removesuffix(".pdf"), 64)
    return None


def extract_authors(work: dict[str, Any]) -> list[str]:
    authors: list[str] = []
    for item in work.get("authorships") or []:
        if not isinstance(item, dict):
            continue
        author = item.get("author") if isinstance(item.get("author"), dict) else {}
        name = clean_text(author.get("display_name"))
        if name and name not in authors:
            authors.append(name)
    return authors


def extract_keywords(work: dict[str, Any], limit: int = 8) -> list[dict[str, Any]]:
    keywords: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(name: Any, score: Any = 0.8) -> None:
        name = truncate(clean_text(name), 64)
        key = name.lower()
        if not name or key in seen:
            return
        try:
            score_value = float(score)
        except (TypeError, ValueError):
            score_value = 0.8
        score_value = min(1.0, max(0.0, score_value))
        seen.add(key)
        keywords.append({"name": name, "score": score_value})

    for item in work.get("keywords") or []:
        if isinstance(item, dict):
            add(item.get("display_name"), item.get("score"))
        else:
            add(item)
        if len(keywords) >= limit:
            return keywords[:limit]

    if len(keywords) < 3:
        for topic in work.get("topics") or []:
            if isinstance(topic, dict):
                add(topic.get("display_name"), topic.get("score"))
            if len(keywords) >= limit:
                break
    return keywords[:limit]


def parse_publication_date(value: Any) -> datetime | None:
    text = clean_text(value)
    if not text:
        return None
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d")
    except ValueError:
        return None


def is_valid_work(work: dict[str, Any], language: str) -> tuple[bool, str]:
    title = clean_text(work.get("title") or work.get("display_name"))
    abstract = reconstruct_abstract(work.get("abstract_inverted_index"))
    if len(title) < 5:
        return False, "title_too_short"
    if len(abstract) < 180:
        return False, "abstract_too_short"
    if work.get("is_retracted") or work.get("is_paratext"):
        return False, "retracted_or_paratext"

    if language == "zh":
        cjk_title = len(re.findall(r"[\u4e00-\u9fff]", title))
        cjk_abstract = len(re.findall(r"[\u4e00-\u9fff]", abstract))
        if cjk_title < 4 or cjk_abstract < 30:
            return False, "not_enough_chinese"
    else:
        latin_letters = sum(ch.isascii() and ch.isalpha() for ch in abstract)
        if latin_letters < 120:
            return False, "not_enough_english"
    return True, ""


def transform_work(work: dict[str, Any], language: str) -> dict[str, Any]:
    title = clean_text(work.get("title") or work.get("display_name"))
    abstract = reconstruct_abstract(work.get("abstract_inverted_index"))
    authors = extract_authors(work)
    keyword_objects = extract_keywords(work)
    keywords = [item["name"] for item in keyword_objects]
    doi = normalize_doi(work.get("doi") or (work.get("ids") or {}).get("doi"))
    arxiv_id = extract_arxiv_id(work)

    primary = work.get("primary_location") if isinstance(work.get("primary_location"), dict) else {}
    best_oa = work.get("best_oa_location") if isinstance(work.get("best_oa_location"), dict) else {}
    source_info = primary.get("source") if isinstance(primary.get("source"), dict) else {}
    venue = clean_text(source_info.get("display_name") or primary.get("raw_source_name"))
    landing_url = clean_text(primary.get("landing_page_url") or best_oa.get("landing_page_url"))
    pdf_url = clean_text(primary.get("pdf_url") or best_oa.get("pdf_url"))
    publish_dt = parse_publication_date(work.get("publication_date"))
    publish_year = work.get("publication_year")
    if publish_year is None and publish_dt:
        publish_year = publish_dt.year
    try:
        publish_year = int(publish_year) if publish_year is not None else None
    except (TypeError, ValueError):
        publish_year = None

    openalex_id = clean_text(work.get("id"))
    origin_id = openalex_id.rsplit("/", 1)[-1] if openalex_id else ""
    language_label = "中文论文" if language == "zh" else "英文论文"
    tag_names = [language_label] + keywords
    # 去重并限制长度。
    tag_names = list(dict.fromkeys(name[:64] for name in tag_names if name))[:10]

    extra = {
        "language": language,
        "language_label": language_label,
        "doi": doi,
        "arxiv_id": arxiv_id,
        "journal": venue or None,
        "authors": authors,
        "keywords": keywords,
        "publish_year": publish_year,
        "citation_count": int(work.get("cited_by_count") or 0),
        "openalex_id": openalex_id,
        "paper_url": landing_url or openalex_id,
        "pdf_url": pdf_url or None,
        "oa_status": (work.get("open_access") or {}).get("oa_status") if isinstance(work.get("open_access"), dict) else None,
        "source": SOURCE_NAME,
        "abstract": abstract,
    }

    author_display = ", ".join(authors[:3])
    if len(authors) > 3:
        author_display += " 等" if language == "zh" else " et al."

    return {
        "language": language,
        "origin_id": origin_id[:128],
        "source_url": openalex_id[:500],
        "title": truncate(title, 255),
        "summary": make_summary(abstract),
        "content": abstract,
        "author_display": truncate(author_display, 128),
        "publish_time": publish_dt,
        "doi": doi,
        "arxiv_id": arxiv_id,
        "journal": truncate(venue, 255),
        "authors": authors,
        "abstract": abstract,
        "keywords": keywords,
        "keyword_objects": keyword_objects,
        "tag_names": tag_names,
        "publish_year": publish_year,
        "extra": extra,
    }


def fetch_json(url: str, mailto: str, timeout: int = 30) -> dict[str, Any]:
    request = Request(
        url,
        headers={
            "User-Agent": f"llm-content-paper-seeder/1.0 (mailto:{mailto})",
            "Accept": "application/json",
        },
    )
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            with urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError) as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"OpenAlex 请求失败: {last_error}")


def fetch_language(
    language: str,
    target: int,
    queries: list[str],
    mailto: str,
    sleep_seconds: float,
    seen_doi: set[str],
    seen_arxiv: set[str],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    items: list[dict[str, Any]] = []
    stats = {"parsed": 0, "failed": 0, "skipped_duplicate": 0, "skipped_invalid": 0}
    local_ids: set[str] = set()

    for query in queries:
        if len(items) >= target:
            break
        cursor = "*"
        for _page in range(4):
            if len(items) >= target or not cursor:
                break
            filters = [
                f"language:{language}",
                "type:article",
                "has_abstract:true",
                "from_publication_date:2018-01-01",
                f"title_and_abstract.search:{query}",
            ]
            params = {
                "filter": ",".join(filters),
                "per-page": "50",
                "cursor": cursor,
                "sort": "relevance_score:desc",
                "mailto": mailto,
            }
            url = API_BASE + "?" + urlencode(params)
            data = fetch_json(url, mailto)
            results = data.get("results") or []
            if not results:
                break

            for work in results:
                stats["parsed"] += 1
                try:
                    valid, reason = is_valid_work(work, language)
                    if not valid:
                        stats["skipped_invalid"] += 1
                        continue
                    paper = transform_work(work, language)
                    if not paper["origin_id"] or paper["origin_id"] in local_ids:
                        stats["skipped_duplicate"] += 1
                        continue
                    if paper["doi"] and paper["doi"].lower() in seen_doi:
                        stats["skipped_duplicate"] += 1
                        continue
                    if paper["arxiv_id"] and paper["arxiv_id"] in seen_arxiv:
                        stats["skipped_duplicate"] += 1
                        continue

                    local_ids.add(paper["origin_id"])
                    if paper["doi"]:
                        seen_doi.add(paper["doi"].lower())
                    if paper["arxiv_id"]:
                        seen_arxiv.add(paper["arxiv_id"])
                    items.append(paper)
                    if len(items) >= target:
                        break
                except Exception:
                    stats["failed"] += 1

            cursor = (data.get("meta") or {}).get("next_cursor")
            time.sleep(sleep_seconds)

    return items[:target], stats


def get_db_connection(args: argparse.Namespace) -> pymysql.connections.Connection:
    return pymysql.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "3306")),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
        database=args.db_name,
        charset="utf8mb4",
        connect_timeout=10,
        read_timeout=60,
        autocommit=False,
        cursorclass=pymysql.cursors.DictCursor,
    )


def ensure_paper_table(conn: pymysql.connections.Connection) -> None:
    with conn.cursor() as cur:
        cur.execute(PAPER_DDL)
    conn.commit()


def get_paper_type_id(conn: pymysql.connections.Connection) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM content_type WHERE code='paper' AND status=1 LIMIT 1")
        row = cur.fetchone()
    if not row:
        raise RuntimeError("content_type 中不存在启用的 paper 类型，请先执行 schema_v2.sql")
    return int(row["id"])


def ensure_source(conn: pymysql.connections.Connection, paper_type_id: int) -> int:
    config = {
        "base_url": API_BASE,
        "adapter_key": ADAPTER_KEY,
        "mailto": DEFAULT_MAILTO,
        "languages": {
            "zh": {"target": 20, "queries": ZH_QUERIES},
            "en": {"target": 20, "queries": EN_QUERIES},
        },
    }
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO content_source
                (`name`, `source_type`, `adapter_key`, `content_type_id`, `config_json`,
                 `cron_expr`, `enabled`, `last_crawl_at`, `last_crawl_status`, `last_error`)
            VALUES (%s, 'api', %s, %s, %s, '', 1, NOW(), 'success', '')
            ON DUPLICATE KEY UPDATE
                `adapter_key` = VALUES(`adapter_key`),
                `content_type_id` = VALUES(`content_type_id`)
            """,
            (SOURCE_NAME, ADAPTER_KEY, paper_type_id, json.dumps(config, ensure_ascii=False)),
        )
        cur.execute("SELECT id FROM content_source WHERE name=%s LIMIT 1", (SOURCE_NAME,))
        source_id = int(cur.fetchone()["id"])
    conn.commit()
    return source_id


def find_content_id(conn: pymysql.connections.Connection, paper: dict[str, Any], source_id: int) -> int | None:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id FROM content
            WHERE source_url = %s
               OR (source_id = %s AND origin_id = %s)
            ORDER BY id DESC LIMIT 1
            """,
            (paper["source_url"], source_id, paper["origin_id"]),
        )
        row = cur.fetchone()
    return int(row["id"]) if row else None


def insert_content(conn, paper: dict[str, Any], paper_type_id: int, source_id: int, status: int) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO `content` (
                `content_type_id`, `title`, `summary`, `content`, `cover_image`,
                `category_id`, `topic_id`, `source`, `source_id`, `origin_id`,
                `source_url`, `author`, `editor`, `publish_time`, `extra_json`, `tags`,
                `view_count`, `like_count`, `comment_count`, `favorite_count`, `status`,
                `created_at`, `updated_at`
            ) VALUES (
                %s, %s, %s, %s, '', NULL, NULL, %s, %s, %s,
                %s, %s, NULL, %s, %s, %s,
                0, 0, 0, 0, %s,
                COALESCE(%s, NOW()), COALESCE(%s, NOW())
            )
            """,
            (
                paper_type_id, paper["title"], paper["summary"], paper["content"],
                SOURCE_NAME, source_id, paper["origin_id"], paper["source_url"],
                paper["author_display"], paper["publish_time"],
                json.dumps(paper["extra"], ensure_ascii=False),
                json.dumps(paper["tag_names"], ensure_ascii=False),
                status, paper["publish_time"], paper["publish_time"],
            ),
        )
        return int(cur.lastrowid)


def update_content(conn, content_id: int, paper: dict[str, Any], status: int) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE `content` SET
                `content_type_id` = 2,
                `title` = %s,
                `summary` = %s,
                `content` = %s,
                `source` = %s,
                `origin_id` = %s,
                `source_url` = %s,
                `author` = %s,
                `publish_time` = %s,
                `extra_json` = %s,
                `tags` = %s,
                `status` = %s,
                `updated_at` = NOW()
            WHERE id = %s
            """,
            (
                paper["title"], paper["summary"], paper["content"], SOURCE_NAME,
                paper["origin_id"], paper["source_url"], paper["author_display"],
                paper["publish_time"], json.dumps(paper["extra"], ensure_ascii=False),
                json.dumps(paper["tag_names"], ensure_ascii=False), status, content_id,
            ),
        )


def upsert_paper_extension(conn, content_id: int, paper: dict[str, Any]) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO `paper` (
                `content_id`, `doi`, `arxiv_id`, `journal`, `authors`,
                `abstract`, `language`, `keywords`, `publish_year`, `page_count`
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 0)
            ON DUPLICATE KEY UPDATE
                `doi` = VALUES(`doi`),
                `arxiv_id` = VALUES(`arxiv_id`),
                `journal` = VALUES(`journal`),
                `authors` = VALUES(`authors`),
                `abstract` = VALUES(`abstract`),
                `language` = VALUES(`language`),
                `keywords` = VALUES(`keywords`),
                `publish_year` = VALUES(`publish_year`)
            """,
            (
                content_id, paper["doi"], paper["arxiv_id"], paper["journal"],
                json.dumps(paper["authors"], ensure_ascii=False), paper["abstract"],
                paper["language"], json.dumps(paper["keywords"], ensure_ascii=False),
                paper["publish_year"],
            ),
        )


def replace_content_tags(conn, content_id: int, paper: dict[str, Any]) -> None:
    with conn.cursor() as cur:
        # 只清理本爬虫写入的 paper 域标签，避免误删人工标签。
        cur.execute("DELETE FROM content_tag WHERE content_id=%s AND domain='paper' AND method='rule'", (content_id,))
        language_weight = 1.0
        for tag in paper["tag_names"]:
            weight = language_weight if tag in ("中文论文", "英文论文") else 0.8
            cur.execute(
                """
                INSERT IGNORE INTO content_tag
                    (`content_id`, `tag`, `domain`, `weight`, `method`)
                VALUES (%s, %s, 'paper', %s, 'rule')
                """,
                (content_id, tag, weight),
            )


def write_crawl_log(
    conn,
    source_id: int,
    start_time: datetime,
    stats: dict[str, int],
    status: str,
    error_message: str = "",
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO crawl_log (
                `content_source_id`, `source_name`, `content_type`, `rss_url`,
                `start_time`, `end_time`, `parsed_count`, `inserted_count`,
                `skipped_count`, `updated_count`, `failed_count`, `status`, `error_message`
            ) VALUES (%s, %s, 'paper', %s, %s, NOW(), %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                source_id, SOURCE_NAME, API_BASE, start_time,
                stats.get("parsed", 0), stats.get("inserted", 0),
                stats.get("skipped", 0), stats.get("updated", 0),
                stats.get("failed", 0), status, error_message[:1000],
            ),
        )
    conn.commit()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="抓取 OpenAlex 中英文 AI/计算机论文并写入内容库")
    parser.add_argument("--db-name", default=DEFAULT_DB_NAME, help=f"目标数据库，默认 {DEFAULT_DB_NAME}")
    parser.add_argument("--zh-count", type=int, default=20, help="中文论文目标数量")
    parser.add_argument("--en-count", type=int, default=20, help="英文论文目标数量")
    parser.add_argument("--status", type=int, default=1, choices=[0, 1, 2, 3], help="content.status：0草稿 1发布 2待审核 3下线")
    parser.add_argument("--dry-run", action="store_true", help="只抓取和打印样例，不写数据库")
    parser.add_argument("--update-existing", action="store_true", help="遇到已存在论文时更新元数据")
    parser.add_argument("--sleep", type=float, default=0.3, help="OpenAlex 分页请求间隔秒数")
    parser.add_argument("--mailto", default=DEFAULT_MAILTO, help="OpenAlex polite pool 邮箱标识")
    return parser.parse_args(argv)


def run_crawl(args: argparse.Namespace, languages: dict[str, dict[str, Any]]) -> dict[str, int]:
    """按 languages 配置抓取并写库，返回统计。

    languages: {"zh": {"target": 20, "queries": [...]}, "en": {...}}
    """
    start_time = datetime.now()
    seen_doi: set[str] = set()
    seen_arxiv: set[str] = set()
    all_papers: list[dict[str, Any]] = []
    total_stats = {"parsed": 0, "inserted": 0, "updated": 0, "skipped": 0, "failed": 0}

    for language in ("zh", "en"):
        spec = languages.get(language) or {}
        target = int(spec.get("target") or 0)
        if target <= 0:
            continue
        queries = list(spec.get("queries") or (ZH_QUERIES if language == "zh" else EN_QUERIES))

        print(f"\n开始抓取 {language} 论文...")
        papers, stats = fetch_language(
            language=language,
            target=target,
            queries=queries,
            mailto=args.mailto,
            sleep_seconds=args.sleep,
            seen_doi=seen_doi,
            seen_arxiv=seen_arxiv,
        )
        all_papers.extend(papers)
        total_stats["parsed"] += stats["parsed"]
        total_stats["failed"] += stats["failed"]
        total_stats["skipped"] += stats["skipped_duplicate"] + stats["skipped_invalid"]
        print(
            f"{language}: 获得 {len(papers)} 篇；扫描 {stats['parsed']}，"
            f"无效 {stats['skipped_invalid']}，重复 {stats['skipped_duplicate']}，失败 {stats['failed']}"
        )
        for index, paper in enumerate(papers[:3], 1):
            print(f"  样例{index}: {paper['publish_time'].date() if paper['publish_time'] else '?'} {paper['title'][:90]}")

    if args.dry_run:
        print(f"\nDRY RUN 完成：共准备 {len(all_papers)} 篇论文，未执行任何数据库写入。")
        return total_stats

    conn = get_db_connection(args)
    source_id: int | None = None
    try:
        ensure_paper_table(conn)
        paper_type_id = get_paper_type_id(conn)
        source_id = ensure_source(conn, paper_type_id)
        print(f"\npaper 表已就绪，content_source.id={source_id}，开始写入...")

        for paper in all_papers:
            try:
                existing_id = find_content_id(conn, paper, source_id)
                if existing_id and not args.update_existing:
                    total_stats["skipped"] += 1
                    continue

                if existing_id:
                    content_id = existing_id
                    update_content(conn, content_id, paper, args.status)
                    upsert_paper_extension(conn, content_id, paper)
                    replace_content_tags(conn, content_id, paper)
                    conn.commit()
                    total_stats["updated"] += 1
                    print(f"更新 #{content_id}: {paper['title'][:80]}")
                else:
                    content_id = insert_content(conn, paper, paper_type_id, source_id, args.status)
                    upsert_paper_extension(conn, content_id, paper)
                    replace_content_tags(conn, content_id, paper)
                    conn.commit()
                    total_stats["inserted"] += 1
                    print(f"新增 #{content_id} [{paper['language']}]: {paper['title'][:80]}")
            except Exception as exc:
                conn.rollback()
                total_stats["failed"] += 1
                print(f"写入失败: {paper.get('title', '?')[:80]} | {exc}")

        status = "success" if total_stats["failed"] == 0 else "partial"
        write_crawl_log(conn, source_id, start_time, total_stats, status)
        return total_stats
    except Exception as exc:
        conn.rollback()
        if source_id is not None:
            try:
                write_crawl_log(conn, source_id, start_time, total_stats, "failed", str(exc))
            except Exception:
                pass
        raise
    finally:
        conn.close()


def default_languages(zh_count: int = 20, en_count: int = 20) -> dict[str, dict[str, Any]]:
    return {
        "zh": {"target": zh_count, "queries": ZH_QUERIES},
        "en": {"target": en_count, "queries": EN_QUERIES},
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    print(f"目标数据库: {args.db_name}")
    print(f"抓取目标: 中文 {args.zh_count} 篇，英文 {args.en_count} 篇；dry_run={args.dry_run}")

    total_stats = run_crawl(args, default_languages(args.zh_count, args.en_count))
    if args.dry_run:
        return 0
    print(
        f"\n完成：新增 {total_stats['inserted']}，更新 {total_stats['updated']}，"
        f"跳过 {total_stats['skipped']}，失败 {total_stats['failed']}"
    )
    return 0 if total_stats["failed"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
