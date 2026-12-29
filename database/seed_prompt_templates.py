"""提示词模板默认数据种子（幂等）。

把 backend 代码内置的默认提示词模板写入 ``ai_prompt_template`` 表，
按 ``function_type + content_type=general`` 幂等：已存在的记录不覆盖，
避免冲掉后台已编辑的模板。

运行方式（在项目根目录或 backend 目录均可）：

    python database/seed_prompt_templates.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pymysql
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = BASE_DIR / "backend"
sys.path.insert(0, str(BACKEND_DIR))

# 复用 backend 内置默认模板字典
from app.modules.ai.prompt_templates import BUILTIN_PROMPT_TEMPLATES, DEFAULT_CONTENT_TYPE  # noqa: E402

load_dotenv(BACKEND_DIR / ".env")

# function_type → 中文模板名（与后台选项一致）
FUNCTION_TYPE_LABELS = {
    "title_generation": "标题生成",
    "summary_generation": "摘要生成",
    "keyword_extraction": "关键词提取",
    "element_extraction": "要素提取",
    "consistency_check": "一致性检查",
    "timeline_generation": "时间线生成",
    "ai_chat": "AI 对话",
}

SEPARATOR = "---USER---"


def _compose_prompt_content(system: str, user: str) -> str:
    return f"{system.strip()}\n{SEPARATOR}\n{user.strip()}"


def _ensure_columns(cur) -> None:
    """补齐 content_type / variables_json 列（幂等，对应迁移 037）。"""
    cur.execute("SHOW COLUMNS FROM ai_prompt_template")
    existing = {row[0] for row in cur.fetchall()}
    if "content_type" not in existing:
        cur.execute(
            "ALTER TABLE ai_prompt_template ADD COLUMN content_type VARCHAR(32) NOT NULL DEFAULT 'general' "
            "COMMENT '内容类型: general/news/paper/post 等' AFTER function_type"
        )
    if "variables_json" not in existing:
        cur.execute(
            "ALTER TABLE ai_prompt_template ADD COLUMN variables_json JSON NULL COMMENT '模板可用变量声明(JSON数组)' AFTER prompt_content"
        )


def main() -> None:
    conn = pymysql.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "3306")),
        user=os.getenv("DB_USER", "llm_news_user"),
        password=os.getenv("DB_PASSWORD", "123456"),
        database=os.getenv("DB_NAME", "llm_content_v2_preview"),
        charset="utf8mb4",
        autocommit=False,
    )

    inserted = 0
    skipped = 0
    try:
        with conn.cursor() as cur:
            _ensure_columns(cur)

        with conn.cursor() as cur:
            for function_type, tpl in BUILTIN_PROMPT_TEMPLATES.items():
                exists = cur.execute(
                    "SELECT id FROM ai_prompt_template WHERE function_type = %s AND content_type = %s",
                    [function_type, DEFAULT_CONTENT_TYPE],
                )
                if exists:
                    skipped += 1
                    continue

                prompt_content = _compose_prompt_content(tpl.get("system", ""), tpl.get("user", ""))
                variables_json = json.dumps(tpl.get("variables", []), ensure_ascii=False)
                cur.execute(
                    """
                    INSERT INTO ai_prompt_template
                        (name, function_type, content_type, prompt_content, variables_json,
                         version, status, is_default, remark)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    [
                        tpl.get("name") or FUNCTION_TYPE_LABELS.get(function_type, function_type),
                        function_type,
                        DEFAULT_CONTENT_TYPE,
                        prompt_content,
                        variables_json,
                        "v1",
                        1,
                        1,
                        "系统内置默认模板，可在后台编辑",
                    ],
                )
                inserted += 1
        conn.commit()
        print(f"种子完成：新增 {inserted} 条，已存在跳过 {skipped} 条。")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
