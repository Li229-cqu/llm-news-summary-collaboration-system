"""短论文全文、正文块和压缩图片入库脚本。

策略（按用户确认的低空间方案）：
- 优先下载开放 PDF；PDF 不可用时尝试解析开放 HTML 全文。
- 只处理页数少、文件小的论文；长论文/大文件标记 skipped，不删除原有元数据。
- PDF 有文本层时直接抽取；扫描件使用本地 RapidOCR 识别，OCR 图片只在内存中处理。
- 内嵌图片压缩后以 BLOB 存入 MySQL；失败、过小、重复的图片直接跳过。
- 对少量“可能是矢量图表页”的页面生成低清页图兜底，限制每篇数量。
- 不保存原始 PDF，避免云数据库和磁盘占用过大。

用法：
    # 只探测和解析，不写库
    python scripts/crawlers/paper_fulltext_crawler.py --dry-run --target-per-language 2

    # 中英文各最多 8 篇短论文写入全文
    $env:DB_NAME="llm_content_v2_preview"
    python scripts/crawlers/paper_fulltext_crawler.py --target-per-language 8
"""

from __future__ import annotations

import argparse
import hashlib
import html
import io
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

import pymysql
from dotenv import load_dotenv
from PIL import Image

try:
    import pymupdf as fitz
except ImportError:  # PyMuPDF 旧版导入名
    import fitz

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = PROJECT_ROOT / "backend" / ".env"
if ENV_FILE.exists():
    load_dotenv(ENV_FILE, override=False)

DEFAULT_DB_NAME = "llm_content_v2_preview"
SOURCE_NAME = "OpenAlex"
MAX_DOWNLOAD_BYTES = 8 * 1024 * 1024
MAX_IMAGE_BYTES = 220 * 1024
MAX_IMAGES_PER_PAPER = 6
MAX_IMAGE_TOTAL_BYTES = 1_200_000
MAX_VECTOR_RENDERS = 3

OCR_ENGINE: Any | None = None


# ---------------------------------------------------------------------------
# 文本、HTTP 和图片处理
# ---------------------------------------------------------------------------

def clean_text(value: Any) -> str:
    if value is None:
        return ""
    text = html.unescape(str(value))
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"[ \t\f\v]+", " ", text).strip()


def normalize_cjk_spaces(text: str) -> str:
    """去掉 PDF 抽取时在汉字、中文标点和相邻数字之间插入的空白。"""
    if not text:
        return ""
    cjk = r"\u4e00-\u9fff"
    punct = r"，。；：、（）【】“”？！《》—…·"
    left_cjk = rf"[{cjk}{punct}]"
    right_cjk = rf"[{cjk}{punct}A-Za-z0-9]"
    patterns = [
        rf"(?<={left_cjk})\s+(?={right_cjk})",
        rf"(?<=[A-Za-z0-9])\s+(?=[{cjk}{punct}])",
    ]
    previous = None
    while previous != text:
        previous = text
        for pattern in patterns:
            text = re.sub(pattern, "", text)
    return text


def clean_pdf_page_text(text: str) -> str:
    text = (text or "").replace("\x00", "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"-\n(?=[A-Za-z])", "", text)
    paragraphs = re.split(r"\n\s*\n+", text)
    result: list[str] = []
    for paragraph in paragraphs:
        line = re.sub(r"\s*\n\s*", " ", paragraph)
        line = re.sub(r"\s{2,}", " ", line).strip()
        line = normalize_cjk_spaces(line)
        if line:
            result.append(line)
    return "\n\n".join(result)


def fetch_bytes(url: str, timeout: int = 30) -> tuple[bytes, str, str]:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
        ),
        "Accept": "application/pdf,text/html,application/xhtml+xml,image/*,*/*;q=0.8",
    }
    request = Request(url, headers=headers)
    try:
        with urlopen(request, timeout=timeout) as response:
            final_url = response.geturl()
            content_type = response.headers.get("Content-Type", "")
            data = response.read(MAX_DOWNLOAD_BYTES + 1)
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"下载失败: {type(exc).__name__}: {exc}") from exc

    if len(data) > MAX_DOWNLOAD_BYTES:
        raise RuntimeError(f"文件超过 {MAX_DOWNLOAD_BYTES // 1024 // 1024}MB 限制")
    return data, final_url, content_type


def get_ocr_engine() -> Any:
    global OCR_ENGINE
    if OCR_ENGINE is None:
        from rapidocr_onnxruntime import RapidOCR

        OCR_ENGINE = RapidOCR()
    return OCR_ENGINE


def ocr_image_bytes(image_bytes: bytes) -> str:
    engine = get_ocr_engine()
    result, _elapsed = engine(image_bytes)
    if not result:
        return ""
    lines: list[str] = []
    for item in result:
        if isinstance(item, (list, tuple)) and len(item) >= 2 and item[1]:
            lines.append(str(item[1]))
    return clean_pdf_page_text("\n".join(lines))


def compress_image(raw: bytes, max_width: int = 1000) -> tuple[bytes, int, int]:
    with Image.open(__import__("io").BytesIO(raw)) as image:
        image.load()
        width, height = image.size
        if width <= 0 or height <= 0:
            raise ValueError("invalid image size")

        if image.mode in ("RGBA", "LA", "P"):
            background = Image.new("RGB", image.size, (255, 255, 255))
            rgba = image.convert("RGBA")
            background.paste(rgba, mask=rgba.split()[-1])
            image = background
        else:
            image = image.convert("RGB")

        if width > max_width:
            new_height = max(1, int(height * max_width / width))
            image = image.resize((max_width, new_height), Image.LANCZOS)
            width, height = image.size

        quality = 62
        output = io.BytesIO()
        image.save(output, format="JPEG", quality=quality, optimize=True)
        data = output.getvalue()

        if len(data) > MAX_IMAGE_BYTES and quality > 42:
            quality = 45
            output = io.BytesIO()
            image.save(output, format="JPEG", quality=quality, optimize=True)
            data = output.getvalue()

        if len(data) > MAX_IMAGE_BYTES and width > 720:
            image = image.resize((720, max(1, int(height * 720 / width))), Image.LANCZOS)
            output = io.BytesIO()
            image.save(output, format="JPEG", quality=42, optimize=True)
            data = output.getvalue()
            width, height = image.size

        return data, width, height


def _is_usable_image(width: int, height: int, raw_size: int) -> bool:
    return raw_size >= 8 * 1024 and width >= 180 and height >= 120


# ---------------------------------------------------------------------------
# PDF / HTML 解析
# ---------------------------------------------------------------------------

def parse_pdf(
    data: bytes,
    max_pages: int,
    enable_ocr: bool,
    vector_fallback: bool = False,
) -> dict[str, Any]:
    if not data.startswith(b"%PDF"):
        raise RuntimeError("链接返回内容不是 PDF")

    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"PDF 无法打开: {exc}") from exc

    try:
        page_count = doc.page_count
        if page_count > max_pages:
            return {
                "status": "skipped",
                "error": f"页数 {page_count} 超过限制 {max_pages}",
                "page_count": page_count,
                "blocks": [],
            }

        blocks: list[dict[str, Any]] = []
        seen_image_hash: set[str] = set()
        image_total_bytes = 0
        vector_renders = 0
        used_ocr = False

        for page_index in range(page_count):
            page = doc.load_page(page_index)
            page_no = page_index + 1
            text = clean_pdf_page_text(page.get_text("text") or "")

            if len(text) < 120 and enable_ocr:
                try:
                    pixmap = page.get_pixmap(dpi=150)
                    ocr_text = ocr_image_bytes(pixmap.tobytes("png"))
                    if len(ocr_text) > len(text):
                        text = ocr_text
                        used_ocr = True
                except Exception as exc:  # noqa: BLE001
                    # OCR 失败不影响文本层和图片抽取。
                    text = text or f"[第{page_no}页 OCR 失败: {exc}]"

            if text:
                blocks.append({
                    "block_type": 2,
                    "page_no": page_no,
                    "text": text,
                    "meta": {"source": "pdf_ocr" if used_ocr else "pdf_text"},
                })

            # 抽取内嵌位图。
            if image_total_bytes < MAX_IMAGE_TOTAL_BYTES:
                for image_info in page.get_images(full=True):
                    if len([b for b in blocks if b["block_type"] in (3, 7)]) >= MAX_IMAGES_PER_PAPER:
                        break
                    xref = image_info[0]
                    try:
                        extracted = doc.extract_image(xref)
                        raw = extracted.get("image") or b""
                        width = int(extracted.get("width") or 0)
                        height = int(extracted.get("height") or 0)
                        if not _is_usable_image(width, height, len(raw)):
                            continue

                        sha = hashlib.sha256(raw).hexdigest()
                        if sha in seen_image_hash:
                            continue
                        seen_image_hash.add(sha)

                        compressed, cw, ch = compress_image(raw)
                        if len(compressed) < 8 * 1024:
                            continue
                        if image_total_bytes + len(compressed) > MAX_IMAGE_TOTAL_BYTES:
                            continue

                        image_total_bytes += len(compressed)
                        blocks.append({
                            "block_type": 3,
                            "page_no": page_no,
                            "image": compressed,
                            "mime": "image/jpeg",
                            "width": cw,
                            "height": ch,
                            "sha256": hashlib.sha256(compressed).hexdigest(),
                            "meta": {"source": "pdf_embedded_image", "original_ext": extracted.get("ext")},
                        })
                    except Exception:  # noqa: BLE001
                        continue

            # 矢量图表兜底默认关闭：复杂 PDF 的 get_drawings() 可能很慢。
            # 需要时通过 --vector-fallback 开启，并限制渲染数量。
            if vector_fallback and vector_renders < MAX_VECTOR_RENDERS and len(text) < 1600:
                try:
                    drawings = page.get_drawings()
                    has_large_bitmap = any(
                        int(info[2] or 0) >= 300 and int(info[3] or 0) >= 200
                        for info in page.get_images(full=True)
                    )
                    if len(drawings) >= 35 and not has_large_bitmap:
                        pixmap = page.get_pixmap(dpi=110)
                        raw_png = pixmap.tobytes("png")
                        rendered, rw, rh = compress_image(raw_png, max_width=900)
                        if (
                            len(rendered) >= 12 * 1024
                            and image_total_bytes + len(rendered) <= MAX_IMAGE_TOTAL_BYTES
                        ):
                            vector_renders += 1
                            image_total_bytes += len(rendered)
                            blocks.append({
                                "block_type": 7,
                                "page_no": page_no,
                                "image": rendered,
                                "mime": "image/jpeg",
                                "width": rw,
                                "height": rh,
                                "sha256": hashlib.sha256(rendered).hexdigest(),
                                "meta": {"source": "vector_page_render_fallback"},
                            })
                except Exception:  # noqa: BLE001
                    pass

        text_chars = sum(len(b.get("text") or "") for b in blocks if b["block_type"] == 2)
        if text_chars < 500:
            return {
                "status": "failed",
                "error": "抽取到的正文过少，可能是扫描件且 OCR 未成功",
                "page_count": page_count,
                "blocks": blocks,
            }

        return {
            "status": "success",
            "source": "pdf_ocr" if used_ocr else "pdf_text",
            "page_count": page_count,
            "text_chars": text_chars,
            "figure_count": len([b for b in blocks if b["block_type"] in (3, 7)]),
            "blocks": blocks,
        }
    finally:
        doc.close()


def _decode_html(data: bytes, content_type: str) -> str:
    encoding = "utf-8"
    match = re.search(r"charset=([\w\-]+)", content_type, flags=re.IGNORECASE)
    if match:
        encoding = match.group(1)
    try:
        text = data.decode(encoding, errors="replace")
    except LookupError:
        text = data.decode("utf-8", errors="replace")
    if "<meta" in text[:4000].lower():
        meta_match = re.search(r'charset=["\']?([\w\-]+)', text[:4000], flags=re.IGNORECASE)
        if meta_match:
            try:
                text = data.decode(meta_match.group(1), errors="replace")
            except LookupError:
                pass
    return text


def parse_html(data: bytes, final_url: str, content_type: str) -> dict[str, Any]:
    from bs4 import BeautifulSoup

    html_text = _decode_html(data, content_type)
    soup = BeautifulSoup(html_text, "html.parser")
    for tag in soup.find_all(["script", "style", "nav", "header", "footer", "form", "aside"]):
        tag.decompose()

    candidates = []
    for container in soup.find_all(["article", "main", "div", "section"]):
        paragraphs = container.find_all("p")
        text_len = sum(len(p.get_text(strip=True)) for p in paragraphs)
        if text_len > 1200:
            candidates.append((text_len, container))
    if not candidates:
        container = soup.body or soup
    else:
        container = max(candidates, key=lambda x: x[0])[1]

    blocks: list[dict[str, Any]] = []
    image_total = 0
    seen_src: set[str] = set()

    for element in container.find_all(["h1", "h2", "h3", "p", "img"], recursive=True):
        if element.name in ("h1", "h2", "h3"):
            text = clean_text(element.get_text(" "))
            if len(text) >= 4:
                blocks.append({"block_type": 1, "page_no": None, "text": text, "meta": {"source": "html"}})
        elif element.name == "p":
            text = clean_text(element.get_text(" "))
            if len(text) >= 45:
                blocks.append({"block_type": 2, "page_no": None, "text": text, "meta": {"source": "html"}})
        elif element.name == "img" and image_total < MAX_IMAGE_TOTAL_BYTES:
            src = element.get("src") or element.get("data-src") or element.get("data-original")
            if not src:
                continue
            image_url = urljoin(final_url, src)
            if urlparse(image_url).scheme not in ("http", "https") or image_url in seen_src:
                continue
            seen_src.add(image_url)
            try:
                raw, _img_url, img_type = fetch_bytes(image_url, timeout=15)
                if "svg" in img_type or len(raw) < 8 * 1024 or len(raw) > MAX_DOWNLOAD_BYTES:
                    continue
                compressed, width, height = compress_image(raw)
                if len(compressed) < 8 * 1024:
                    continue
                image_total += len(compressed)
                caption = ""
                parent_figure = element.find_parent("figure")
                if parent_figure:
                    caption = clean_text(parent_figure.get_text(" "))[:500]
                blocks.append({
                    "block_type": 3,
                    "page_no": None,
                    "image": compressed,
                    "mime": "image/jpeg",
                    "width": width,
                    "height": height,
                    "sha256": hashlib.sha256(compressed).hexdigest(),
                    "meta": {"source": "html_image", "source_url": image_url, "caption": caption},
                })
            except Exception:  # noqa: BLE001
                continue

        if len(blocks) >= 180:
            break

    text_chars = sum(len(b.get("text") or "") for b in blocks if b["block_type"] in (1, 2))
    if text_chars < 1200:
        raise RuntimeError("HTML 正文字数过少，可能是列表页、反爬页或需要登录")

    return {
        "status": "success",
        "source": "html",
        "page_count": None,
        "text_chars": text_chars,
        "figure_count": len([b for b in blocks if b["block_type"] == 3]),
        "blocks": blocks,
    }


def process_paper(
    paper: dict[str, Any],
    max_pages: int,
    enable_ocr: bool,
    allow_html: bool,
    vector_fallback: bool = False,
) -> dict[str, Any]:
    extra = paper.get("extra_json")
    if isinstance(extra, str):
        try:
            extra = json.loads(extra)
        except ValueError:
            extra = {}
    extra = extra or {}

    pdf_url = extra.get("pdf_url") or ""
    html_url = extra.get("paper_url") or paper.get("source_url") or ""
    last_error = ""

    if pdf_url:
        try:
            data, final_url, content_type = fetch_bytes(pdf_url)
            if data.startswith(b"%PDF") or "pdf" in content_type.lower():
                result = parse_pdf(
                    data,
                    max_pages=max_pages,
                    enable_ocr=enable_ocr,
                    vector_fallback=vector_fallback,
                )
                result["source_url"] = final_url
                return result
            if allow_html:
                return parse_html(data, final_url, content_type)
            last_error = "PDF 链接未返回 PDF 内容"
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc)[:500]

    if allow_html and html_url and html_url != pdf_url:
        try:
            data, final_url, content_type = fetch_bytes(html_url)
            return parse_html(data, final_url, content_type)
        except Exception as exc:  # noqa: BLE001
            if last_error:
                last_error += f"; HTML: {exc}"
            else:
                last_error = f"HTML 解析失败: {exc}"

    return {"status": "failed", "error": last_error or "没有可用的开放全文链接", "blocks": []}


# ---------------------------------------------------------------------------
# 数据库写入
# ---------------------------------------------------------------------------

def connect(args: argparse.Namespace) -> pymysql.connections.Connection:
    return pymysql.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "3306")),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
        database=args.db_name,
        charset="utf8mb4",
        autocommit=False,
        cursorclass=pymysql.cursors.DictCursor,
    )


def column_exists(cur, table: str, column: str) -> bool:
    cur.execute(
        """
        SELECT 1 FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME=%s AND COLUMN_NAME=%s
        LIMIT 1
        """,
        (table, column),
    )
    return cur.fetchone() is not None


def index_exists(cur, table: str, index_name: str) -> bool:
    cur.execute(
        """
        SELECT 1 FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME=%s AND INDEX_NAME=%s
        LIMIT 1
        """,
        (table, index_name),
    )
    return cur.fetchone() is not None


def ensure_schema(conn) -> None:
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS `content_block` (
              `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
              `content_id` BIGINT UNSIGNED NOT NULL,
              `seq` INT NOT NULL,
              `block_type` TINYINT NOT NULL,
              `text` LONGTEXT,
              `asset_id` BIGINT UNSIGNED DEFAULT NULL,
              `page_no` INT DEFAULT NULL,
              `meta` JSON DEFAULT NULL,
              `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
              PRIMARY KEY (`id`),
              KEY `idx_content_block_seq` (`content_id`, `seq`),
              KEY `idx_content_block_page` (`content_id`, `page_no`),
              KEY `idx_content_block_asset` (`asset_id`)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS `content_asset` (
              `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
              `content_id` BIGINT UNSIGNED DEFAULT NULL,
              `asset_type` TINYINT NOT NULL,
              `storage` TINYINT NOT NULL DEFAULT 3,
              `path` VARCHAR(512) NOT NULL,
              `url` VARCHAR(1024) DEFAULT NULL,
              `mime` VARCHAR(64) DEFAULT NULL,
              `width` INT DEFAULT NULL,
              `height` INT DEFAULT NULL,
              `file_size` INT DEFAULT NULL,
              `page_no` INT DEFAULT NULL,
              `seq` INT NOT NULL DEFAULT 0,
              `sha256` CHAR(64) DEFAULT NULL,
              `ocr_text` MEDIUMTEXT,
              `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
              PRIMARY KEY (`id`),
              UNIQUE KEY `uk_content_asset_sha256` (`sha256`),
              KEY `idx_content_asset_content` (`content_id`, `seq`),
              KEY `idx_content_asset_page` (`content_id`, `page_no`)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS `content_blob` (
              `asset_id` BIGINT UNSIGNED NOT NULL,
              `data` LONGBLOB NOT NULL,
              `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
              PRIMARY KEY (`asset_id`)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
        """)

        paper_columns = {
            "full_text_status": "ALTER TABLE `paper` ADD COLUMN `full_text_status` VARCHAR(20) NOT NULL DEFAULT 'pending'",
            "full_text_source": "ALTER TABLE `paper` ADD COLUMN `full_text_source` VARCHAR(32) DEFAULT NULL",
            "full_text_chars": "ALTER TABLE `paper` ADD COLUMN `full_text_chars` INT NOT NULL DEFAULT 0",
            "figure_count": "ALTER TABLE `paper` ADD COLUMN `figure_count` INT NOT NULL DEFAULT 0",
            "full_text_error": "ALTER TABLE `paper` ADD COLUMN `full_text_error` VARCHAR(500) DEFAULT NULL",
            "full_text_at": "ALTER TABLE `paper` ADD COLUMN `full_text_at` DATETIME DEFAULT NULL",
        }
        for name, ddl in paper_columns.items():
            if not column_exists(cur, "paper", name):
                cur.execute(ddl)
        if not index_exists(cur, "paper", "idx_paper_full_text_status"):
            cur.execute("ALTER TABLE `paper` ADD KEY `idx_paper_full_text_status` (`full_text_status`)")
    conn.commit()


def fetch_candidates(conn, language: str, probe: int, force: bool) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute("SHOW COLUMNS FROM `paper` LIKE 'full_text_status'")
        has_status_column = cur.fetchone() is not None
        status_select = "p.full_text_status" if has_status_column else "NULL AS full_text_status"
        status_clause = ""
        if has_status_column and not force:
            # failed 多为反爬、失效链接或无全文；默认不重复探测，需要时用 --force 重试。
            status_clause = "AND COALESCE(p.full_text_status,'pending') NOT IN ('success','skipped','failed')"
        cur.execute(
            f"""
            SELECT c.id, c.title, c.source_url, c.extra_json,
                   p.language, {status_select}, p.arxiv_id, p.doi
            FROM `content` c
            INNER JOIN `paper` p ON p.content_id = c.id
            WHERE c.content_type_id=2 AND c.status=1 AND p.language=%s
              AND JSON_EXTRACT(c.extra_json, '$.pdf_url') IS NOT NULL
              {status_clause}
            ORDER BY c.publish_time DESC, c.id DESC
            LIMIT %s
            """,
            (language, probe),
        )
        return list(cur.fetchall())


def delete_old_blocks(conn, content_id: int) -> None:
    with conn.cursor() as cur:
        cur.execute("SELECT asset_id FROM content_block WHERE content_id=%s AND asset_id IS NOT NULL", (content_id,))
        asset_ids = [r["asset_id"] for r in cur.fetchall()]
        cur.execute("DELETE FROM content_block WHERE content_id=%s", (content_id,))
        for asset_id in asset_ids:
            cur.execute("SELECT 1 FROM content_block WHERE asset_id=%s LIMIT 1", (asset_id,))
            if cur.fetchone():
                continue
            cur.execute("DELETE FROM content_blob WHERE asset_id=%s", (asset_id,))
            cur.execute("DELETE FROM content_asset WHERE id=%s AND content_id=%s", (asset_id, content_id))


def save_success(conn, paper: dict[str, Any], result: dict[str, Any]) -> None:
    conn.ping()
    content_id = paper["id"]
    blocks = result["blocks"]
    text_blocks = [b for b in blocks if b["block_type"] in (1, 2)]
    full_text = "\n\n".join(b.get("text") or "" for b in text_blocks)

    with conn.cursor() as cur:
        delete_old_blocks(conn, content_id)
        seq = 0
        for block in blocks:
            seq += 1
            asset_id = None
            if block["block_type"] in (3, 7) and block.get("image"):
                sha = block["sha256"]
                cur.execute("SELECT id FROM content_asset WHERE sha256=%s LIMIT 1", (sha,))
                existing = cur.fetchone()
                if existing:
                    asset_id = existing["id"]
                else:
                    cur.execute(
                        """
                        INSERT INTO content_asset (
                            content_id, asset_type, storage, path, url, mime,
                            width, height, file_size, page_no, seq, sha256, ocr_text
                        ) VALUES (%s, %s, 3, 'pending', %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            content_id,
                            3 if block["block_type"] == 7 else 1,
                            f"/api/content/assets/pending",
                            block.get("mime", "image/jpeg"),
                            block.get("width"), block.get("height"),
                            len(block["image"]), block.get("page_no"), seq, sha,
                            block.get("ocr_text"),
                        ),
                    )
                    asset_id = cur.lastrowid
                    cur.execute("UPDATE content_asset SET path=%s, url=%s WHERE id=%s", (
                        f"db://content_blob/{asset_id}",
                        f"/api/content/assets/{asset_id}/raw",
                        asset_id,
                    ))
                    cur.execute(
                        "INSERT INTO content_blob (asset_id, data) VALUES (%s, %s)",
                        (asset_id, block["image"]),
                    )

            meta = dict(block.get("meta") or {})
            if block["block_type"] in (3, 7):
                meta.setdefault("width", block.get("width"))
                meta.setdefault("height", block.get("height"))
            cur.execute(
                """
                INSERT INTO content_block
                    (content_id, seq, block_type, text, asset_id, page_no, meta)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    content_id, seq, block["block_type"], block.get("text"),
                    asset_id, block.get("page_no"),
                    json.dumps(meta, ensure_ascii=False),
                ),
            )

        extra = paper.get("extra_json")
        if isinstance(extra, str):
            try:
                extra = json.loads(extra)
            except ValueError:
                extra = {}
        extra = extra if isinstance(extra, dict) else {}
        extra["full_text"] = {
            "status": "success",
            "source": result.get("source"),
            "chars": result.get("text_chars", len(full_text)),
            "page_count": result.get("page_count"),
            "figure_count": result.get("figure_count", 0),
            "processed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

        cur.execute(
            """
            UPDATE `content`
            SET `content`=%s, `extra_json`=%s, `updated_at`=NOW()
            WHERE id=%s
            """,
            (full_text, json.dumps(extra, ensure_ascii=False), content_id),
        )
        cur.execute(
            """
            UPDATE `paper` SET
                `page_count`=COALESCE(%s, `page_count`),
                `full_text_status`='success',
                `full_text_source`=%s,
                `full_text_chars`=%s,
                `figure_count`=%s,
                `full_text_error`=NULL,
                `full_text_at`=NOW()
            WHERE content_id=%s
            """,
            (
                result.get("page_count"), result.get("source"),
                result.get("text_chars", len(full_text)),
                result.get("figure_count", 0), content_id,
            ),
        )
    conn.commit()


def save_status(conn, paper: dict[str, Any], status: str, error: str, page_count: int | None = None) -> None:
    conn.ping()
    content_id = paper["id"]
    with conn.cursor() as cur:
        extra = paper.get("extra_json")
        if isinstance(extra, str):
            try:
                extra = json.loads(extra)
            except ValueError:
                extra = {}
        extra = extra if isinstance(extra, dict) else {}
        extra["full_text"] = {
            "status": status,
            "error": error[:500],
            "processed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        cur.execute(
            "UPDATE `content` SET extra_json=%s, updated_at=NOW() WHERE id=%s",
            (json.dumps(extra, ensure_ascii=False), content_id),
        )
        cur.execute(
            """
            UPDATE `paper` SET
                full_text_status=%s,
                full_text_error=%s,
                page_count=COALESCE(%s, page_count),
                full_text_at=NOW()
            WHERE content_id=%s
            """,
            (status, error[:500], page_count, content_id),
        )
    conn.commit()


def write_log(conn, start: datetime, stats: dict[str, int], status: str, error: str = "") -> None:
    conn.ping()
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO crawl_log (
                content_source_id, source_name, content_type, rss_url,
                start_time, end_time, parsed_count, inserted_count,
                skipped_count, updated_count, failed_count, status, error_message
            ) VALUES (1, %s, 'paper_fulltext', 'local-pdf-html-parser', %s, NOW(), %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                SOURCE_NAME, start, stats["parsed"], stats["success"],
                stats["skipped"], 0, stats["failed"], status, error[:1000],
            ),
        )
    conn.commit()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="抓取短论文全文并将正文块/压缩图片写入数据库")
    parser.add_argument("--db-name", default=DEFAULT_DB_NAME)
    parser.add_argument("--target-per-language", type=int, default=8, help="每种语言期望累计成功入库的篇数")
    parser.add_argument("--language", choices=["all", "zh", "en"], default="all", help="只处理指定语言")
    parser.add_argument("--probe", type=int, default=18, help="每种语言最多探测多少个候选链接")
    parser.add_argument("--max-pages", type=int, default=12)
    parser.add_argument("--no-ocr", action="store_true")
    parser.add_argument("--no-html", action="store_true")
    parser.add_argument("--vector-fallback", action="store_true", help="对疑似矢量图表页生成低清页图；较慢，默认关闭")
    parser.add_argument("--force", action="store_true", help="重新处理已经成功或跳过的论文")
    parser.add_argument("--dry-run", action="store_true", help="只解析不写库")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    start = datetime.now()
    stats = {"parsed": 0, "success": 0, "skipped": 0, "failed": 0}
    success_by_language = {"zh": 0, "en": 0}
    languages = ("zh", "en") if args.language == "all" else (args.language,)
    print(f"目标库={args.db_name}，每种语言累计目标 {args.target_per_language} 篇，最大页数 {args.max_pages}")

    conn = connect(args)
    if not args.dry_run:
        ensure_schema(conn)

    try:
        with conn.cursor() as cur:
            if column_exists(cur, "paper", "full_text_status"):
                for language in ("zh", "en"):
                    cur.execute(
                        "SELECT COUNT(*) AS cnt FROM paper WHERE language=%s AND full_text_status='success'",
                        (language,),
                    )
                    success_by_language[language] = int(cur.fetchone()["cnt"])
        print(f"已有全文成功数量: {success_by_language}")

        for language in languages:
            conn.ping()
            if success_by_language[language] >= args.target_per_language:
                print(f"\n== {language}: 已达到目标 {args.target_per_language} 篇，跳过 ==")
                continue
            candidates = fetch_candidates(conn, language, args.probe, args.force)
            print(f"\n== {language}: {len(candidates)} 个待探测候选 ==")

            for paper in candidates:
                if success_by_language[language] >= args.target_per_language:
                    break
                stats["parsed"] += 1
                title = paper["title"][:70]
                print(f"处理 #{paper['id']} {title}")
                try:
                    result = process_paper(
                        paper,
                        max_pages=args.max_pages,
                        enable_ocr=not args.no_ocr,
                        allow_html=not args.no_html,
                        vector_fallback=args.vector_fallback,
                    )
                    status = result.get("status")
                    if status == "success":
                        print(
                            f"  成功 source={result['source']} pages={result.get('page_count')} "
                            f"chars={result.get('text_chars')} figures={result.get('figure_count')}"
                        )
                        if not args.dry_run:
                            save_success(conn, paper, result)
                        stats["success"] += 1
                        success_by_language[language] += 1
                    elif status == "skipped":
                        print(f"  跳过: {result.get('error')}")
                        if not args.dry_run:
                            save_status(conn, paper, "skipped", result.get("error", ""), result.get("page_count"))
                        stats["skipped"] += 1
                    else:
                        print(f"  失败: {result.get('error')}")
                        if not args.dry_run:
                            save_status(conn, paper, "failed", result.get("error", ""), result.get("page_count"))
                        stats["failed"] += 1
                except Exception as exc:  # noqa: BLE001
                    print(f"  异常: {exc}")
                    if not args.dry_run:
                        save_status(conn, paper, "failed", str(exc))
                    stats["failed"] += 1

                time.sleep(0.4)

            # 每种语言达到目标后，用计数器控制；上面的全局判断仅为兜底。
        if not args.dry_run:
            write_log(conn, start, stats, "success" if stats["failed"] == 0 else "partial")
        print(f"\n完成: {stats}")
        return 0
    finally:
        if conn is not None:
            conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
