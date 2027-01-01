"""Project Gutenberg 中文公版小说爬虫（按回目拆分入库）。

每回写入 content 表一条记录，content_type=novel，extra_json 保存书目与回目信息，
避免整本小说塞进一条超长记录。

用法（在项目根目录执行）：
    # 只检测回目，不写库
    backend\\.venv\\Scripts\\python.exe scripts\\crawlers\\gutenberg_novel_crawler.py --dry-run

    # 抓取书目清单里的全部书籍
    backend\\.venv\\Scripts\\python.exe scripts\\crawlers\\gutenberg_novel_crawler.py

    # 只抓指定书
    backend\\.venv\\Scripts\\python.exe scripts\\crawlers\\gutenberg_novel_crawler.py --book-id 25124

    # 每本最多 20 回
    backend\\.venv\\Scripts\\python.exe scripts\\crawlers\\gutenberg_novel_crawler.py --limit-chapters 20
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
import urllib.error
import urllib.request
import ssl
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pymysql
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ENV = PROJECT_ROOT / "backend" / ".env"
if BACKEND_ENV.exists():
    load_dotenv(BACKEND_ENV, override=False)

DEFAULT_DB_NAME = "llm_content_v2_preview"
SOURCE_NAME = "Project Gutenberg 中文公版小说"
ADAPTER_KEY = "gutenberg_novel_adapter"
TYPE_CODE = "novel"
CATEGORY_CODE = "novel"

# 公版中文小说书目。只需书名 / 作者 / Gutenberg eBook 编号。
BOOK_CATALOG: list[dict[str, Any]] = [
    {"book_key": "laocan-youji", "gutenberg_id": 25124, "title": "老殘遊記", "author": "劉鶚"},
    {"book_key": "niehaihua", "gutenberg_id": 25128, "title": "孽海花", "author": "曾樸"},
    {"book_key": "rulin-waishi", "gutenberg_id": 24032, "title": "儒林外史", "author": "吳敬梓"},
    {"book_key": "shuihu-zhuan", "gutenberg_id": 23863, "title": "水滸傳", "author": "施耐庵"},
    {"book_key": "sanguo-yanyi", "gutenberg_id": 23950, "title": "三國志演義", "author": "羅貫中"},
    {"book_key": "jinghuayuan", "gutenberg_id": 23818, "title": "鏡花緣", "author": "李汝珍"},
]

CN_DIGITS = {
    "〇": 0, "零": 0, "○": 0,
    "一": 1, "二": 2, "兩": 2, "两": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
}
# 第X回 后面允许的分隔符；没有分隔符的多半是正文里的引用（如“第一回中既將…”）
HEADING_RE = re.compile(
    r"^第([〇零○一二三四五六七八九十百千兩两0-9]{1,8})\s*([回章節节篇卷])(?:[\s　:：、·.．]*(.{0,40}))?$"
)
PAGE_NOISE_RE = re.compile(r"^[-—–_\s]*\d{1,4}[-—–_\s]*$")

# 小说扩展表，与 content 一对一（同一回的正文仍在 content.content）
NOVEL_DDL = """
CREATE TABLE IF NOT EXISTS `novel` (
  `content_id`    BIGINT UNSIGNED NOT NULL COMMENT '对应 content.id',
  `book_key`      VARCHAR(64)  NOT NULL COMMENT '书目唯一标识',
  `book_title`    VARCHAR(128) NOT NULL COMMENT '书名',
  `author`        VARCHAR(128) DEFAULT '' COMMENT '作者',
  `gutenberg_id`  INT UNSIGNED DEFAULT NULL COMMENT 'Project Gutenberg 编号',
  `chapter_no`    INT NOT NULL DEFAULT 0 COMMENT '回次序号',
  `chapter_label` VARCHAR(32)  NOT NULL DEFAULT '' COMMENT '回目标签，如 第一回',
  `chapter_title` VARCHAR(255) DEFAULT '' COMMENT '回目题名',
  `chapter_count` INT NOT NULL DEFAULT 0 COMMENT '全书回数',
  `char_count`    INT NOT NULL DEFAULT 0 COMMENT '本回字数',
  `language`      VARCHAR(16)  NOT NULL DEFAULT 'zh',
  `license`       VARCHAR(128) NOT NULL DEFAULT '' COMMENT '版权说明',
  `source_url`    VARCHAR(512) DEFAULT '' COMMENT '原书下载地址',
  PRIMARY KEY (`content_id`),
  KEY `idx_novel_book_chapter` (`book_key`, `chapter_no`),
  KEY `idx_novel_gutenberg` (`gutenberg_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='小说扩展信息（按回一条）';
"""


def cn_to_int(text: str) -> int | None:
    """把“十二”“一百二十”“一一七”等回目数字转成整数。"""
    text = (text or "").strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    if any(ch in text for ch in ("十", "百", "千")):
        total = 0
        num = 0
        for ch in text:
            if ch in CN_DIGITS:
                num = CN_DIGITS[ch]
            elif ch == "十":
                total += (num or 1) * 10
                num = 0
            elif ch == "百":
                total += (num or 1) * 100
                num = 0
            elif ch == "千":
                total += (num or 1) * 1000
                num = 0
        return total + num
    digits = "".join(str(CN_DIGITS[ch]) for ch in text if ch in CN_DIGITS)
    return int(digits) if digits else None


def fetch_text(url: str, retries: int = 3) -> str:
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    request = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) novel-crawler/1.0"}
    )
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=120, context=ctx) as response:
                return response.read().decode("utf-8", "ignore")
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as exc:
            last_error = exc
            if attempt < retries - 1:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"下载失败 {url}: {last_error}")


def strip_gutenberg_wrapper(text: str) -> str:
    start = re.search(r"\*\*\*\s*START OF (?:THE|THIS) PROJECT GUTENBERG EBOOK.*?\*\*\*", text, re.I)
    if start:
        text = text[start.end():]
    end = re.search(r"\*\*\*\s*END OF (?:THE|THIS) PROJECT GUTENBERG EBOOK", text, re.I)
    if end:
        text = text[: end.start()]
    return text


def pack_paragraphs(text: str, target: int = 220) -> str:
    """把硬换行合并后的连续文本按句子拼成便于阅读的段落。"""
    sentences = re.split(r"(?<=[。！？!?])", text)
    paragraphs: list[str] = []
    buffer = ""
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        buffer += sentence
        if len(buffer) >= target:
            paragraphs.append(buffer)
            buffer = ""
    if buffer:
        paragraphs.append(buffer)
    return "\n\n".join(paragraphs)


def clean_body(raw: str) -> str:
    kept: list[str] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line or PAGE_NOISE_RE.match(line):
            continue
        kept.append(line)
    text = "".join(kept)
    text = text.replace("\u3000", " ").replace("\xa0", " ")
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return pack_paragraphs(text)


def split_chapters(text: str) -> list[dict[str, Any]]:
    """按“第X回/章”标题切分章节，自动跳过目录式的重复标题。"""
    lines = text.splitlines()
    candidates: list[dict[str, Any]] = []
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or len(stripped) > 48:
            continue
        match = HEADING_RE.match(stripped)
        if not match:
            continue
        chapter_no = cn_to_int(match.group(1))
        if not chapter_no:
            continue
        candidate = {
            "line": index,
            "chapter_no": chapter_no,
            "label": f"第{match.group(1)}{match.group(2)}",
            "heading_text": stripped,
            "title": (match.group(3) or "").strip(" 　:：、·.．"),
        }
        if candidate["title"].endswith(("。", "，", "；")):
            continue
        candidates.append(candidate)

    if not candidates:
        return []

    # 同一回号出现多次时（目录 + 正文），保留正文段落最长的那一条。
    for position, candidate in enumerate(candidates):
        next_line = candidates[position + 1]["line"] if position + 1 < len(candidates) else len(lines)
        candidate["body_len"] = sum(len(lines[i]) for i in range(candidate["line"] + 1, next_line))
    best: dict[int, dict[str, Any]] = {}
    for candidate in candidates:
        current = best.get(candidate["chapter_no"])
        if current is None or candidate["body_len"] > current["body_len"]:
            best[candidate["chapter_no"]] = candidate

    kept = sorted(best.values(), key=lambda item: item["line"])
    chapters: list[dict[str, Any]] = []
    for position, candidate in enumerate(kept):
        start = candidate["line"] + 1
        end = kept[position + 1]["line"] if position + 1 < len(kept) else len(lines)
        body_lines = lines[start:end]
        title = candidate["title"]
        if not title and body_lines:
            for offset, body_line in enumerate(body_lines):
                probe = body_line.strip()
                if not probe:
                    continue
                if len(probe) <= 30 and not probe.endswith(("。", "，", "；", "：", "！", "？")):
                    title = probe
                    body_lines = body_lines[offset + 1:]
                break
        body = clean_body("\n".join(body_lines))
        if len(body) < 200:
            continue
        chapters.append(
            {
                "chapter_no": candidate["chapter_no"],
                "label": candidate["label"],
                "title": title or candidate["label"],
                "content": body,
            }
        )
    return chapters


def build_summary(book_title: str, chapter: dict[str, Any]) -> str:
    plain = chapter["content"].replace("\n", "")
    head = plain[:120].strip()
    return f"《{book_title}》{chapter['label']}：{head}…"


def get_db_connection(db_name: str) -> pymysql.connections.Connection:
    return pymysql.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "3306")),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
        database=db_name,
        charset="utf8mb4",
        connect_timeout=10,
        read_timeout=60,
        autocommit=False,
        cursorclass=pymysql.cursors.DictCursor,
    )


def ensure_type_and_category(conn) -> tuple[int, int]:
    """确保 novel 内容类型和“小说”分类存在，返回 (type_id, category_id)。"""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO content_type (`code`, `name`, `description`, `adapter_key`, `sort`, `status`)
            VALUES (%s, '小说连载', '按回/章拆分的中外公版小说', %s, 5, 1)
            ON DUPLICATE KEY UPDATE `name` = VALUES(`name`), `status` = 1
            """,
            (TYPE_CODE, ADAPTER_KEY),
        )
        cur.execute("SELECT id FROM content_type WHERE code=%s LIMIT 1", (TYPE_CODE,))
        type_id = int(cur.fetchone()["id"])

        cur.execute(
            """
            INSERT INTO content_category
                (`content_type_id`, `name`, `code`, `description`, `sort`, `status`)
            VALUES (%s, '小说', %s, '公版长篇小说，按回目连载', 9, 1)
            ON DUPLICATE KEY UPDATE `name` = VALUES(`name`), `content_type_id` = VALUES(`content_type_id`), `status` = 1
            """,
            (type_id, CATEGORY_CODE),
        )
        cur.execute("SELECT id FROM content_category WHERE code=%s LIMIT 1", (CATEGORY_CODE,))
        category_id = int(cur.fetchone()["id"])
    conn.commit()
    return type_id, category_id


def ensure_source(conn, type_id: int) -> int:
    config = {
        "adapter_key": ADAPTER_KEY,
        "catalog_url": "https://www.gutenberg.org/browse/languages/zh",
        "text_url_tpl": "https://www.gutenberg.org/cache/epub/{gid}/pg{gid}.txt",
        "books": [{"book_key": b["book_key"], "gutenberg_id": b["gutenberg_id"], "title": b["title"]} for b in BOOK_CATALOG],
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
                `content_type_id` = VALUES(`content_type_id`),
                `config_json` = VALUES(`config_json`),
                `enabled` = 1,
                `last_crawl_at` = NOW(),
                `last_crawl_status` = 'success',
                `last_error` = ''
            """,
            (SOURCE_NAME, ADAPTER_KEY, type_id, json.dumps(config, ensure_ascii=False)),
        )
        cur.execute("SELECT id FROM content_source WHERE name=%s LIMIT 1", (SOURCE_NAME,))
        source_id = int(cur.fetchone()["id"])
    conn.commit()
    return source_id


def ensure_novel_table(conn) -> None:
    with conn.cursor() as cur:
        cur.execute(NOVEL_DDL)
    conn.commit()


def upsert_novel_extension(
    conn,
    *,
    content_id: int,
    book: dict[str, Any],
    chapter: dict[str, Any],
    chapter_count: int,
    source_url: str,
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO `novel` (
                `content_id`, `book_key`, `book_title`, `author`, `gutenberg_id`,
                `chapter_no`, `chapter_label`, `chapter_title`, `chapter_count`,
                `char_count`, `language`, `license`, `source_url`
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'zh', %s, %s)
            ON DUPLICATE KEY UPDATE
                `book_key` = VALUES(`book_key`),
                `book_title` = VALUES(`book_title`),
                `author` = VALUES(`author`),
                `gutenberg_id` = VALUES(`gutenberg_id`),
                `chapter_no` = VALUES(`chapter_no`),
                `chapter_label` = VALUES(`chapter_label`),
                `chapter_title` = VALUES(`chapter_title`),
                `chapter_count` = VALUES(`chapter_count`),
                `char_count` = VALUES(`char_count`),
                `license` = VALUES(`license`),
                `source_url` = VALUES(`source_url`)
            """,
            (
                content_id,
                book["book_key"],
                book["title"],
                book["author"],
                book["gutenberg_id"],
                chapter["chapter_no"],
                chapter["label"],
                chapter["title"],
                chapter_count,
                len(chapter["content"]),
                "Public Domain (Project Gutenberg)",
                source_url,
            ),
        )


def upsert_chapter(
    conn,
    *,
    book: dict[str, Any],
    chapter: dict[str, Any],
    chapter_count: int,
    type_id: int,
    category_id: int,
    source_id: int,
    status: int,
    publish_time: datetime,
) -> tuple[int, bool]:
    """写入一回；已存在时只补写 novel 扩展表，返回 (content_id, 是否新增)。"""
    origin_id = f"{book['book_key']}-ch{chapter['chapter_no']:03d}"
    source_url = (
        f"https://www.gutenberg.org/cache/epub/{book['gutenberg_id']}/pg{book['gutenberg_id']}.txt"
        f"#ch{chapter['chapter_no']:03d}"
    )
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM content WHERE source_id=%s AND origin_id=%s LIMIT 1",
            (source_id, origin_id),
        )
        existing = cur.fetchone()
        if existing:
            content_id = int(existing["id"])
            created = False
        else:
            extra = {
                "book": book["title"],
                "book_key": book["book_key"],
                "author": book["author"],
                "gutenberg_id": book["gutenberg_id"],
                "chapter_no": chapter["chapter_no"],
                "chapter_label": chapter["label"],
                "chapter_title": chapter["title"],
                "chapter_count": chapter_count,
                "char_count": len(chapter["content"]),
                "language": "zh",
                "license": "Public Domain (Project Gutenberg)",
            }
            tags = ["小说", book["title"], chapter["label"]][:3]
            cur.execute(
                """
                INSERT INTO `content` (
                    `content_type_id`, `title`, `summary`, `content`, `cover_image`,
                    `category_id`, `topic_id`, `source`, `source_id`, `origin_id`,
                    `source_url`, `author`, `editor`, `publish_time`, `extra_json`, `tags`,
                    `view_count`, `like_count`, `comment_count`, `favorite_count`, `status`,
                    `created_at`, `updated_at`
                ) VALUES (
                    %s, %s, %s, %s, '', %s, NULL, %s, %s, %s,
                    %s, %s, NULL, %s, %s, %s,
                    0, 0, 0, 0, %s, NOW(), NOW()
                )
                """,
                (
                    type_id,
                    f"《{book['title']}》{chapter['label']}　{chapter['title']}",
                    build_summary(book["title"], chapter),
                    chapter["content"],
                    category_id,
                    SOURCE_NAME,
                    source_id,
                    origin_id,
                    source_url,
                    book["author"],
                    publish_time,
                    json.dumps(extra, ensure_ascii=False),
                    json.dumps(tags, ensure_ascii=False),
                    status,
                ),
            )
            content_id = int(cur.lastrowid)
            created = True

    upsert_novel_extension(
        conn,
        content_id=content_id,
        book=book,
        chapter=chapter,
        chapter_count=chapter_count,
        source_url=source_url,
    )
    return content_id, created


def write_crawl_log(conn, source_id: int, start_time: datetime, stats: dict[str, int], status: str, error: str = "") -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO crawl_log (
                `content_source_id`, `source_name`, `content_type`, `rss_url`,
                `start_time`, `end_time`, `parsed_count`, `inserted_count`,
                `skipped_count`, `updated_count`, `failed_count`, `status`, `error_message`
            ) VALUES (%s, %s, %s, %s, %s, NOW(), %s, %s, %s, 0, %s, %s, %s)
            """,
            (
                source_id,
                SOURCE_NAME,
                TYPE_CODE,
                "https://www.gutenberg.org/browse/languages/zh",
                start_time,
                stats.get("parsed", 0),
                stats.get("inserted", 0),
                stats.get("skipped", 0),
                stats.get("failed", 0),
                status,
                error[:1000],
            ),
        )
    conn.commit()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="抓取 Project Gutenberg 中文公版小说并按回入库")
    parser.add_argument("--db-name", default=DEFAULT_DB_NAME, help=f"目标数据库，默认 {DEFAULT_DB_NAME}")
    parser.add_argument("--book-id", type=int, action="append", help="只抓指定 Gutenberg eBook 编号，可重复")
    parser.add_argument("--limit-chapters", type=int, default=0, help="每本最多抓多少回，0=不限")
    parser.add_argument("--status", type=int, default=1, choices=[0, 1, 2, 3], help="content.status，默认 1 发布")
    parser.add_argument("--dry-run", action="store_true", help="只下载并检测回目，不写数据库")
    parser.add_argument("--sleep", type=float, default=1.0, help="每本书之间的下载间隔秒数")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    start_time = datetime.now()
    books = BOOK_CATALOG
    if args.book_id:
        wanted = set(args.book_id)
        books = [b for b in BOOK_CATALOG if b["gutenberg_id"] in wanted]
        if not books:
            print(f"书目清单中没有 eBook 编号 {sorted(wanted)}，请先在 BOOK_CATALOG 中补充")
            return 1

    print(f"目标数据库: {args.db_name}")
    print(f"书籍数量: {len(books)}；每本回数上限: {args.limit_chapters or '不限'}；dry_run={args.dry_run}")

    parsed_books: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
    for index, book in enumerate(books):
        url = f"https://www.gutenberg.org/cache/epub/{book['gutenberg_id']}/pg{book['gutenberg_id']}.txt"
        try:
            raw = fetch_text(url)
        except Exception as exc:
            print(f"[跳过] {book['title']} 下载失败: {exc}")
            continue
        chapters = split_chapters(strip_gutenberg_wrapper(raw))
        if args.limit_chapters:
            chapters = chapters[: args.limit_chapters]
        total_chars = sum(len(c["content"]) for c in chapters)
        print(
            f"[{index + 1}/{len(books)}] 《{book['title']}》 检测到 {len(chapters)} 回，"
            f"正文合计 {total_chars} 字"
        )
        if chapters:
            print(f"    首回: {chapters[0]['label']} {chapters[0]['title'][:30]}")
            print(f"    末回: {chapters[-1]['label']} {chapters[-1]['title'][:30]}")
        parsed_books.append((book, chapters))
        time.sleep(args.sleep)

    total_chapters = sum(len(chapters) for _, chapters in parsed_books)
    if args.dry_run:
        print(f"\nDRY RUN 完成：{len(parsed_books)} 本书共 {total_chapters} 回，未写入数据库。")
        return 0
    if total_chapters == 0:
        print("没有检测到任何回目，已终止。")
        return 1

    conn = get_db_connection(args.db_name)
    stats = {"parsed": total_chapters, "inserted": 0, "skipped": 0, "failed": 0}
    source_id: int | None = None
    now = datetime.now().replace(microsecond=0)
    # 各回按 6 小时间隔往前排布，避免整本小说同时挤满资讯流首屏。
    chapter_step = timedelta(hours=6)
    try:
        type_id, category_id = ensure_type_and_category(conn)
        ensure_novel_table(conn)
        source_id = ensure_source(conn, type_id)
        print(f"\nnovel 类型 id={type_id}，小说分类 id={category_id}，content_source.id={source_id}")

        for book, chapters in parsed_books:
            print(f"\n写入《{book['title']}》...")
            for position, chapter in enumerate(chapters):
                publish_time = now - chapter_step * (len(chapters) - position)
                try:
                    content_id, created = upsert_chapter(
                        conn,
                        book=book,
                        chapter=chapter,
                        chapter_count=len(chapters),
                        type_id=type_id,
                        category_id=category_id,
                        source_id=source_id,
                        status=args.status,
                        publish_time=publish_time,
                    )
                    conn.commit()
                    if created:
                        stats["inserted"] += 1
                        print(f"  新增 #{content_id} {chapter['label']} {chapter['title'][:40]}")
                    else:
                        stats["skipped"] += 1
                        print(f"  已存在 #{content_id}，仅补写 novel 扩展表 {chapter['label']}")
                except Exception as exc:
                    conn.rollback()
                    stats["failed"] += 1
                    print(f"  写入失败 {chapter['label']}: {exc}")

        status = "success" if stats["failed"] == 0 else "partial"
        write_crawl_log(conn, source_id, start_time, stats, status)
        print(
            f"\n完成：新增 {stats['inserted']} 回，跳过 {stats['skipped']} 回，失败 {stats['failed']} 回"
        )
        return 0 if stats["failed"] == 0 else 2
    except Exception as exc:
        conn.rollback()
        if source_id is not None:
            try:
                write_crawl_log(conn, source_id, start_time, stats, "failed", str(exc))
            except Exception:
                pass
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
