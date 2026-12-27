-- 034_create_paper_fulltext_tables.sql
-- 目标库：llm_content_v2_preview
-- 论文全文结构化正文块、图片资产和数据库二进制存储。
-- 为控制云数据库体积，只保存压缩后的正文图片，不默认保存原始 PDF 和整页高清图。

CREATE TABLE IF NOT EXISTS `content_block` (
  `id`         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `content_id` BIGINT UNSIGNED NOT NULL,
  `seq`        INT NOT NULL COMMENT '正文内顺序，从 1 开始连续递增',
  `block_type` TINYINT NOT NULL COMMENT '1标题 2段落 3图片 4引用 5代码 6公式 7论文页图 8表格',
  `text`       LONGTEXT COMMENT '文本类块的正文',
  `asset_id`   BIGINT UNSIGNED DEFAULT NULL COMMENT '图片类块 -> content_asset.id',
  `page_no`    INT DEFAULT NULL COMMENT '论文/PDF 页码',
  `meta`       JSON DEFAULT NULL COMMENT '来源、OCR标记、图片说明等',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_content_block_seq` (`content_id`, `seq`),
  KEY `idx_content_block_page` (`content_id`, `page_no`),
  KEY `idx_content_block_asset` (`asset_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='统一内容结构化正文块';

CREATE TABLE IF NOT EXISTS `content_asset` (
  `id`         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `content_id` BIGINT UNSIGNED DEFAULT NULL,
  `asset_type` TINYINT NOT NULL COMMENT '1图片 2PDF原文件 3论文页图',
  `storage`    TINYINT NOT NULL DEFAULT 3 COMMENT '1本地磁盘 2OSS 3数据库BLOB',
  `path`       VARCHAR(512) NOT NULL COMMENT '存储路径或 db://content_blob/{id}',
  `url`        VARCHAR(1024) DEFAULT NULL COMMENT '对外访问 URL',
  `mime`       VARCHAR(64) DEFAULT NULL,
  `width`      INT DEFAULT NULL,
  `height`     INT DEFAULT NULL,
  `file_size`  INT DEFAULT NULL COMMENT '压缩后字节数',
  `page_no`    INT DEFAULT NULL,
  `seq`        INT NOT NULL DEFAULT 0,
  `sha256`     CHAR(64) DEFAULT NULL,
  `ocr_text`   MEDIUMTEXT,
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_content_asset_sha256` (`sha256`),
  KEY `idx_content_asset_content` (`content_id`, `seq`),
  KEY `idx_content_asset_page` (`content_id`, `page_no`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='内容图片/文件资产元数据';

CREATE TABLE IF NOT EXISTS `content_blob` (
  `asset_id`   BIGINT UNSIGNED NOT NULL,
  `data`       LONGBLOB NOT NULL,
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`asset_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='数据库内小体积压缩文件二进制';

-- paper 表全文处理状态字段。若列已存在，执行器会忽略 Duplicate column 错误。
ALTER TABLE `paper`
  ADD COLUMN `full_text_status` VARCHAR(20) NOT NULL DEFAULT 'pending' COMMENT 'pending/success/failed/skipped',
  ADD COLUMN `full_text_source` VARCHAR(32) DEFAULT NULL COMMENT 'pdf_text/pdf_ocr/html',
  ADD COLUMN `full_text_chars` INT NOT NULL DEFAULT 0,
  ADD COLUMN `figure_count` INT NOT NULL DEFAULT 0,
  ADD COLUMN `full_text_error` VARCHAR(500) DEFAULT NULL,
  ADD COLUMN `full_text_at` DATETIME DEFAULT NULL;

ALTER TABLE `paper`
  ADD KEY `idx_paper_full_text_status` (`full_text_status`);
