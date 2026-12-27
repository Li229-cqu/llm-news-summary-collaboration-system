-- 033_create_paper_table.sql
-- 目标库：llm_content_v2_preview
-- 统一内容模型中的论文扩展表。中英文通过 language 字段分开存储和筛选。

CREATE TABLE IF NOT EXISTS `paper` (
  `content_id`    BIGINT UNSIGNED NOT NULL,
  `doi`           VARCHAR(128) DEFAULT NULL,
  `arxiv_id`      VARCHAR(64) DEFAULT NULL,
  `journal`       VARCHAR(255) DEFAULT NULL,
  `authors`       JSON DEFAULT NULL,
  `abstract`      TEXT,
  `language`      VARCHAR(16) NOT NULL DEFAULT 'en' COMMENT 'zh=中文论文, en=英文论文',
  `keywords`      JSON DEFAULT NULL,
  `publish_year`  SMALLINT DEFAULT NULL,
  `page_count`    INT NOT NULL DEFAULT 0,
  `pdf_asset_id`  BIGINT UNSIGNED DEFAULT NULL COMMENT 'PDF原件 -> content_asset.id',
  PRIMARY KEY (`content_id`),
  KEY `idx_paper_doi` (`doi`),
  KEY `idx_paper_arxiv_id` (`arxiv_id`),
  KEY `idx_paper_language` (`language`),
  KEY `idx_paper_publish_year` (`publish_year`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='论文扩展信息';
