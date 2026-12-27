"""只读查看数据库内容的小工具。

用法（在项目根目录执行，用 backend 的虚拟环境）：
    backend\\.venv\\Scripts\\python.exe scripts\\db_view.py                列出所有表 + 行数
    backend\\.venv\\Scripts\\python.exe scripts\\db_view.py news           查看 news 表结构和前 20 行
    backend\\.venv\\Scripts\\python.exe scripts\\db_view.py user 50        查看 user 表前 50 行
    backend\\.venv\\Scripts\\python.exe scripts\\db_view.py --sql "SELECT COUNT(*) FROM news"

连接信息从 backend/.env 读取，不会改动任何数据。
"""

from __future__ import annotations

import sys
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
USER = cfg.get("DB_USER") or ""
PASSWORD = (cfg.get("DB_PASSWORD") or "").strip('"').strip("'")
DB_NAME = cfg.get("DB_NAME") or "llm_news_system"


def connect() -> pymysql.connections.Connection:
    return pymysql.connect(
        host=cfg.get("DB_HOST"),
        port=int(cfg.get("DB_PORT") or 3306),
        user=USER,
        password=PASSWORD,
        database=DB_NAME,
        charset="utf8mb4",
        connect_timeout=10,
        read_timeout=30,
    )


def fmt(value) -> str:
    text = "" if value is None else str(value)
    return text if len(text) <= 40 else text[:37] + "..."


def print_rows(conn, sql: str) -> None:
    with conn.cursor() as cur:
        cur.execute(sql)
        rows = cur.fetchall()
        cols = [d[0] for d in cur.description] if cur.description else []
    if not rows:
        print("（无数据）")
        return
    widths = [min(40, max(len(str(c)), *(len(fmt(r[i])) for r in rows))) for i, c in enumerate(cols)]
    print(" | ".join(str(c).ljust(widths[i]) for i, c in enumerate(cols)))
    print("-+-".join("-" * w for w in widths))
    for r in rows:
        print(" | ".join(fmt(r[i]).ljust(widths[i]) for i in range(len(cols))))
    print(f"\n共 {len(rows)} 行")


def list_tables(conn) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT TABLE_NAME, TABLE_ROWS FROM information_schema.TABLES "
            "WHERE TABLE_SCHEMA=%s ORDER BY TABLE_NAME",
            (DB_NAME,),
        )
        tables = cur.fetchall()
    print(f"数据库 {DB_NAME} 共 {len(tables)} 张表\n")
    total = 0
    for name, _approx in tables:
        with conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) FROM `{name}`")
            exact = cur.fetchone()[0]
        total += exact
        flag = "" if exact else "   (空表)"
        print(f"  {name:<32}{exact:>6}{flag}")
    print(f"\n合计 {total} 行")


def main() -> None:
    args = [a for a in sys.argv[1:]]
    conn = connect()
    try:
        if not args:
            list_tables(conn)
            return
        if args[0] == "--sql":
            print_rows(conn, args[1])
            return
        table = args[0]
        limit = int(args[1]) if len(args) > 1 else 20
        print(f"=== 表结构：{table} ===\n")
        print_rows(conn, f"SHOW COLUMNS FROM `{table}`")
        print(f"\n=== 前 {limit} 行：{table} ===\n")
        print_rows(conn, f"SELECT * FROM `{table}` LIMIT {limit}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
