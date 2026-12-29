"""离线聚合用户兴趣标签：从浏览历史 + 内容标签写入 user_interest_tag。

数据来源：
  - browse_history：用户浏览行为（news 对应 content.id，post 对应 community_post.id）
  - content.tags / content_tag / community_post.tags：标签快照
  - content_type.code：领域（article/paper/novel...），社区帖子记为 social

打分为浏览频次 + 时间衰减（默认半衰期 30 天），按 (user_id, tag, domain) 唯一键写入。

用法（在项目根目录执行，用 backend 的虚拟环境）：
    backend\\.venv\\Scripts\\python.exe scripts\\aggregate_user_interest_tags.py
    backend\\.venv\\Scripts\\python.exe scripts\\aggregate_user_interest_tags.py --days 30
    backend\\.venv\\Scripts\\python.exe scripts\\aggregate_user_interest_tags.py --dry-run

连接信息从 backend/.env 读取；重复执行会先清空 source='behavior' 的旧结果再重算。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "backend"))

import pymysql  # noqa: E402
from dotenv import dotenv_values  # noqa: E402

ENV_FILE = BASE_DIR / "backend" / ".env"
if not ENV_FILE.exists():
    sys.exit(f"找不到 {ENV_FILE}，请先在 backend 目录下按 .env.example 创建 .env")

cfg = dotenv_values(ENV_FILE)
DB_USER = cfg.get("DB_USER") or ""
DB_PASSWORD = (cfg.get("DB_PASSWORD") or "").strip('"').strip("'")
DB_NAME = cfg.get("DB_NAME") or "llm_news_system"

TAG_MAX_LEN = 64
SCORE_MAX = 999.999


def connect() -> pymysql.connections.Connection:
    return pymysql.connect(
        host=cfg.get("DB_HOST"),
        port=int(cfg.get("DB_PORT") or 3306),
        user=DB_USER,
        password=DB_PASSWORD,
        database=DB_NAME,
        charset="utf8mb4",
        connect_timeout=10,
        read_timeout=60,
        autocommit=False,
    )


def parse_tags(value) -> list[str]:
    """把 tags 字段（JSON 字符串/列表）解析成去重后的标签列表。"""
    if not value:
        return []
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8", errors="ignore")
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        try:
            value = json.loads(text)
        except Exception:
            return []
    if not isinstance(value, list):
        return []

    result: list[str] = []
    seen: set[str] = set()
    for item in value:
        tag = str(item or "").strip()
        if not tag or len(tag) > TAG_MAX_LEN or tag in seen:
            continue
        seen.add(tag)
        result.append(tag)
    return result


def load_content_tags(cur) -> dict[int, tuple[str, list[str]]]:
    """content_id -> (domain=content_type.code, tags)。合并 content.tags 与 content_tag。"""
    data: dict[int, tuple[str, list[str]]] = {}

    cur.execute(
        "SELECT c.id, COALESCE(ct.code, '') AS code, c.tags "
        "FROM content c LEFT JOIN content_type ct ON ct.id = c.content_type_id"
    )
    for row in cur.fetchall():
        cid = int(row["id"])
        tags = parse_tags(row["tags"])
        data[cid] = (row["code"] or "", tags)

    cur.execute("SELECT content_id, tag, domain FROM content_tag")
    for row in cur.fetchall():
        cid = int(row["content_id"])
        code, tags = data.get(cid, (row["domain"] or "", []))
        tag = str(row["tag"] or "").strip()
        if tag and tag not in tags and len(tag) <= TAG_MAX_LEN:
            tags.append(tag)
        data[cid] = (code or row["domain"] or "", tags)

    return data


def load_post_tags(cur) -> dict[int, tuple[int | None, list[str]]]:
    """post_id -> (关联 content_id 或 None, post tags)。"""
    cur.execute("SELECT id, content_id, tags FROM community_post")
    data: dict[int, tuple[int | None, list[str]]] = {}
    for row in cur.fetchall():
        data[int(row["id"])] = (
            int(row["content_id"]) if row["content_id"] else None,
            parse_tags(row["tags"]),
        )
    return data


def load_browse_rows(cur, days: int) -> list[dict]:
    sql = (
        "SELECT user_id, content_id, target_type, target_id, browse_time "
        "FROM browse_history"
    )
    params: tuple = ()
    if days > 0:
        sql += " WHERE browse_time >= %s"
        params = (datetime.now() - timedelta(days=days),)
    cur.execute(sql, params)
    return list(cur.fetchall())


def aggregate(rows, content_tags, post_tags, half_life: float):
    """按 (user_id, tag, domain) 聚合：read_count 记次数，score 做时间衰减加权。"""
    now = datetime.now()
    stats: dict[tuple[int, str, str], dict] = defaultdict(lambda: {"read_count": 0, "score": 0.0})

    for row in rows:
        user_id = int(row["user_id"])
        target_type = (row["target_type"] or "").strip().lower()
        browse_time = row["browse_time"] or now
        age_days = max(0.0, (now - browse_time).total_seconds() / 86400.0)
        weight = 0.5 ** (age_days / half_life) if half_life > 0 else 1.0

        entries: list[tuple[str, list[str]]] = []
        if target_type in ("post", "community_post"):
            post_id = int(row["target_id"] or 0) or int(row["content_id"] or 0)
            if post_id and post_id in post_tags:
                linked_content_id, tags = post_tags[post_id]
                if tags:
                    entries.append(("social", tags))
                if linked_content_id and linked_content_id in content_tags:
                    code, c_tags = content_tags[linked_content_id]
                    if c_tags:
                        entries.append((code or "", c_tags))
        else:
            content_id = int(row["content_id"] or 0) or int(row["target_id"] or 0)
            if content_id and content_id in content_tags:
                code, tags = content_tags[content_id]
                if tags:
                    entries.append((code or "", tags))

        for domain, tags in entries:
            for tag in tags:
                item = stats[(user_id, tag, domain)]
                item["read_count"] += 1
                item["score"] += weight

    result = []
    for (user_id, tag, domain), item in stats.items():
        result.append(
            {
                "user_id": user_id,
                "tag": tag,
                "domain": domain,
                "score": round(min(item["score"], SCORE_MAX), 3),
                "read_count": item["read_count"],
            }
        )
    result.sort(key=lambda r: (r["user_id"], -r["score"], r["tag"]))
    return result


def write_rows(conn, rows) -> int:
    with conn.cursor() as cur:
        # 只清理 behavior 来源的旧聚合结果，保留 explicit（用户显式设置）的数据
        cur.execute("DELETE FROM user_interest_tag WHERE source = 'behavior'")
        cur.execute("SELECT user_id, tag, domain FROM user_interest_tag")
        explicit_keys = {(int(r["user_id"]), r["tag"], r["domain"]) for r in cur.fetchall()}

        payload = [
            (r["user_id"], r["tag"], r["domain"], r["score"], r["read_count"])
            for r in rows
            if (r["user_id"], r["tag"], r["domain"]) not in explicit_keys
        ]
        if payload:
            cur.executemany(
                "INSERT INTO user_interest_tag (user_id, tag, domain, score, source, read_count) "
                "VALUES (%s, %s, %s, %s, 'behavior', %s) "
                "ON DUPLICATE KEY UPDATE score = VALUES(score), read_count = VALUES(read_count), "
                "updated_at = CURRENT_TIMESTAMP",
                payload,
            )
    conn.commit()
    return len(payload)


def main() -> None:
    parser = argparse.ArgumentParser(description="从浏览历史 + 内容标签聚合 user_interest_tag")
    parser.add_argument("--days", type=int, default=0, help="只统计最近 N 天的浏览记录，0 表示全量")
    parser.add_argument("--half-life", type=float, default=30.0, help="时间衰减半衰期（天），默认 30")
    parser.add_argument("--dry-run", action="store_true", help="只计算并打印结果，不写库")
    args = parser.parse_args()

    conn = connect()
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            content_tags = load_content_tags(cur)
            post_tags = load_post_tags(cur)
            rows = load_browse_rows(cur, args.days)

            if args.half_life <= 0:
                sys.exit("--half-life 必须大于 0")

            aggregated = aggregate(rows, content_tags, post_tags, args.half_life)

        users = {r["user_id"] for r in aggregated}
        print(f"数据库: {DB_NAME}")
        print(f"浏览记录: {len(rows)} 条（days={args.days or '全量'}）")
        print(f"聚合结果: {len(aggregated)} 条 (user, tag, domain)，覆盖 {len(users)} 个用户")

        if args.dry_run:
            for r in aggregated[:20]:
                print(f"  user={r['user_id']:<4} tag={r['tag']:<20} domain={r['domain']:<8} "
                      f"score={r['score']:<8} read={r['read_count']}")
            print("dry-run 模式，未写入数据库")
            return

        written = write_rows(conn, aggregated)
        print(f"已写入 user_interest_tag: {written} 条")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
