-- =============================================================================
-- 智汇内容协作平台 · 数据库建表脚本（全新库版）
-- 版本：V1.0    数据库：llm_news_system    字符集：utf8mb4 / utf8mb4_unicode_ci
--
-- 说明：
--   1. 本脚本面向全新数据库，直接按目标结构建表，不含历史数据迁移逻辑。
--   2. 共 40 张表：沿用 20 张（内容相关表已泛化命名）、改造 9 张、新增 11 张。
--   3. 核心变化：news → content（通用内容），news_category → content_category，
--      news_comment → content_comment，news_topic → content_topic，
--      event_news_relation → event_content_relation；所有 *news_id 统一为 content_id。
--   4. 执行顺序按“字典 → 内容 → 互动 → 社区 → AI → 事件 → 画像 → 运维”排列，
--      表之间不使用物理外键，关联一致性由应用层保证。
--   5. 文件末尾为可选的字典/演示数据，可按需执行。
-- =============================================================================

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

-- -----------------------------------------------------------------------------
-- 0. 清理旧结构（可选）
--    仅当库中残留旧版 news / news_category / news_comment / news_topic /
--    event_news_relation 结构时需要；全新空库可整段忽略。
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS `news`;
DROP TABLE IF EXISTS `news_category`;
DROP TABLE IF EXISTS `news_comment`;
DROP TABLE IF EXISTS `news_topic`;
DROP TABLE IF EXISTS `event_news_relation`;
DROP TABLE IF EXISTS `content`;
DROP TABLE IF EXISTS `content_type`;
DROP TABLE IF EXISTS `content_source`;
DROP TABLE IF EXISTS `content_category`;
DROP TABLE IF EXISTS `content_topic`;
DROP TABLE IF EXISTS `content_tag`;
DROP TABLE IF EXISTS `content_comment`;
DROP TABLE IF EXISTS `ai_comment_summary`;
DROP TABLE IF EXISTS `ai_prompt_template_version`;
DROP TABLE IF EXISTS `task_node`;
DROP TABLE IF EXISTS `task_flow`;
DROP TABLE IF EXISTS `task_flow_node`;
DROP TABLE IF EXISTS `task_execution`;
DROP TABLE IF EXISTS `task_execution_node`;
DROP TABLE IF EXISTS `user_interest_tag`;
DROP TABLE IF EXISTS `event_content_relation`;

-- =============================================================================
-- 一、内容与来源（插件化）
-- =============================================================================

-- 1.1 内容类型定义：类型差异通过 field_schema + card_config 表达，新增类型只加数据
CREATE TABLE IF NOT EXISTS `content_type` (
  `id`            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `code`          VARCHAR(32)  NOT NULL COMMENT '类型编码: article/paper/doc/social',
  `name`          VARCHAR(64)  NOT NULL COMMENT '类型名称',
  `description`   VARCHAR(255) DEFAULT '' COMMENT '类型说明',
  `field_schema`  JSON DEFAULT NULL COMMENT '差异化字段定义(字段键/名称/类型/必填/校验)',
  `card_config`   JSON DEFAULT NULL COMMENT '列表卡片渲染配置(展示字段及顺序)',
  `adapter_key`   VARCHAR(64)  DEFAULT '' COMMENT '默认接入适配器标识',
  `sort`          INT NOT NULL DEFAULT 0 COMMENT '排序',
  `status`        TINYINT NOT NULL DEFAULT 1 COMMENT '1=启用,0=停用',
  `created_at`    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at`    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_content_type_code` (`code`),
  KEY `idx_content_type_status_sort` (`status`, `sort`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='内容类型定义';

-- 1.2 内容数据源：RSS/API/上传/手动录入，新增来源只加配置
CREATE TABLE IF NOT EXISTS `content_source` (
  `id`                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `name`              VARCHAR(128) NOT NULL COMMENT '数据源名称',
  `source_type`       VARCHAR(32)  NOT NULL COMMENT 'rss/api/upload/manual',
  `adapter_key`       VARCHAR(64)  NOT NULL COMMENT '适配器实现标识',
  `content_type_id`   BIGINT UNSIGNED DEFAULT NULL COMMENT '默认产出内容类型',
  `config_json`       JSON NOT NULL COMMENT '接入参数(地址/凭证/字段映射)',
  `cron_expr`         VARCHAR(64)  DEFAULT '' COMMENT '定时抓取表达式',
  `enabled`           TINYINT NOT NULL DEFAULT 1 COMMENT '1=启用,0=停用',
  `last_crawl_at`     DATETIME DEFAULT NULL,
  `last_crawl_status` VARCHAR(32) DEFAULT '' COMMENT 'success/failed/partial',
  `last_error`        VARCHAR(500) DEFAULT '',
  `created_by`        BIGINT UNSIGNED DEFAULT NULL,
  `created_at`        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at`        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_content_source_name` (`name`),
  KEY `idx_content_source_type_enabled` (`source_type`, `enabled`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='内容数据源配置';

-- 1.3 内容分类（原 news_category 泛化）
CREATE TABLE IF NOT EXISTS `content_category` (
  `id`              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `content_type_id` BIGINT UNSIGNED DEFAULT NULL COMMENT 'NULL=通用分类',
  `name`            VARCHAR(64) NOT NULL,
  `code`            VARCHAR(64) NOT NULL,
  `description`     VARCHAR(255) DEFAULT '',
  `sort`            INT NOT NULL DEFAULT 0,
  `status`          TINYINT NOT NULL DEFAULT 1,
  `created_at`      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at`      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_content_category_code` (`code`),
  KEY `idx_content_category_status_sort` (`status`, `sort`),
  KEY `idx_content_category_type` (`content_type_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='内容分类';

-- 1.4 内容话题 / 事件脉络分组（原 news_topic）
CREATE TABLE IF NOT EXISTS `content_topic` (
  `id`                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `topic_name`        VARCHAR(128) NOT NULL,
  `summary`           TEXT,
  `keyword_list`      JSON DEFAULT NULL,
  `heat_score`        INT NOT NULL DEFAULT 0,
  `source_type`       VARCHAR(16) NOT NULL DEFAULT 'manual' COMMENT 'manual=人工,auto=自动聚类',
  `auto_generated_at` DATETIME DEFAULT NULL,
  `status`            TINYINT NOT NULL DEFAULT 1,
  `created_at`        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at`        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_content_topic_status_heat` (`status`, `heat_score`),
  KEY `idx_content_topic_name` (`topic_name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='内容话题';

-- 1.5 通用内容主表（原 news 泛化）
CREATE TABLE IF NOT EXISTS `content` (
  `id`              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `content_type_id` BIGINT UNSIGNED DEFAULT NULL COMMENT '内容类型，关联 content_type.id',
  `title`           VARCHAR(255) NOT NULL,
  `summary`         TEXT COMMENT '摘要',
  `content`         LONGTEXT COMMENT '正文',
  `cover_image`     VARCHAR(500) DEFAULT '',
  `category_id`     BIGINT UNSIGNED DEFAULT NULL,
  `topic_id`        BIGINT UNSIGNED DEFAULT NULL,
  `source`          VARCHAR(128) DEFAULT '' COMMENT '来源名称',
  `source_id`       BIGINT UNSIGNED DEFAULT NULL COMMENT '数据源ID，关联 content_source.id',
  `origin_id`       VARCHAR(128) DEFAULT NULL COMMENT '外部原始ID，用于去重',
  `source_url`      VARCHAR(500) DEFAULT NULL COMMENT '原文链接',
  `author`          VARCHAR(128) DEFAULT '' COMMENT '作者/来源作者',
  `editor`          VARCHAR(128) DEFAULT NULL COMMENT '编辑人',
  `publish_time`    DATETIME DEFAULT NULL,
  `extra_json`      JSON DEFAULT NULL COMMENT '类型差异化字段值(对应 content_type.field_schema)',
  `tags`            JSON DEFAULT NULL COMMENT '标签快照(明细见 content_tag)',
  `view_count`      INT NOT NULL DEFAULT 0,
  `like_count`      INT NOT NULL DEFAULT 0,
  `comment_count`   INT NOT NULL DEFAULT 0,
  `favorite_count`  INT NOT NULL DEFAULT 0,
  `status`          TINYINT NOT NULL DEFAULT 1 COMMENT '0=草稿,1=已发布,2=待审核,3=下线',
  `created_at`      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at`      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_content_source_origin` (`source_id`, `origin_id`),
  UNIQUE KEY `uk_content_source_url` (`source_url`),
  KEY `idx_content_type` (`content_type_id`),
  KEY `idx_content_category` (`category_id`),
  KEY `idx_content_topic` (`topic_id`),
  KEY `idx_content_source` (`source_id`),
  KEY `idx_content_status_publish` (`status`, `publish_time`),
  KEY `idx_content_hot` (`view_count`, `like_count`, `comment_count`),
  KEY `idx_content_title` (`title`),
  FULLTEXT KEY `ft_content_search` (`title`, `summary`, `content`) WITH PARSER `ngram`
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='通用内容主表';

-- 1.6 内容标签（AI/规则抽取，支撑兴趣计算与检索）
CREATE TABLE IF NOT EXISTS `content_tag` (
  `id`         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `content_id` BIGINT UNSIGNED NOT NULL,
  `tag`        VARCHAR(64) NOT NULL,
  `domain`     VARCHAR(32) DEFAULT '' COMMENT '领域/内容类型编码',
  `weight`     DECIMAL(4,3) NOT NULL DEFAULT 1.000,
  `method`     VARCHAR(16) NOT NULL DEFAULT 'ai' COMMENT 'ai/rule/manual',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_content_tag` (`content_id`, `tag`),
  KEY `idx_content_tag_tag` (`tag`),
  KEY `idx_content_tag_domain` (`domain`, `weight`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='内容标签';

-- 1.7 上传文件
CREATE TABLE IF NOT EXISTS `upload_file` (
  `id`         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `user_id`    BIGINT UNSIGNED DEFAULT NULL,
  `file_name`  VARCHAR(255) NOT NULL,
  `file_path`  VARCHAR(500) NOT NULL,
  `file_url`   VARCHAR(500) DEFAULT '',
  `file_type`  VARCHAR(64) DEFAULT '',
  `mime_type`  VARCHAR(128) DEFAULT '',
  `file_size`  BIGINT DEFAULT 0,
  `status`     TINYINT NOT NULL DEFAULT 1,
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_upload_user` (`user_id`),
  KEY `idx_upload_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='上传文件';

-- 1.8 抓取日志（按数据源维度记录）
CREATE TABLE IF NOT EXISTS `crawl_log` (
  `id`                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `content_source_id` BIGINT UNSIGNED DEFAULT NULL COMMENT '数据源ID，关联 content_source.id',
  `source_name`       VARCHAR(128) DEFAULT '',
  `content_type`      VARCHAR(32) DEFAULT '' COMMENT '产出内容类型编码',
  `rss_url`           VARCHAR(500) DEFAULT '',
  `start_time`        DATETIME DEFAULT NULL,
  `end_time`          DATETIME DEFAULT NULL,
  `parsed_count`      INT NOT NULL DEFAULT 0,
  `inserted_count`    INT NOT NULL DEFAULT 0,
  `skipped_count`     INT NOT NULL DEFAULT 0,
  `updated_count`     INT NOT NULL DEFAULT 0,
  `failed_count`      INT NOT NULL DEFAULT 0,
  `status`            VARCHAR(32) NOT NULL DEFAULT 'success',
  `error_message`     TEXT,
  `created_at`        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_crawl_log_source_id` (`content_source_id`),
  KEY `idx_crawl_log_source` (`source_name`),
  KEY `idx_crawl_log_status` (`status`),
  KEY `idx_crawl_log_time` (`start_time`, `end_time`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='内容抓取日志';

-- =============================================================================
-- 二、用户与权限
-- =============================================================================

CREATE TABLE IF NOT EXISTS `user` (
  `id`         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `username`   VARCHAR(64) NOT NULL,
  `password`   VARCHAR(128) NOT NULL,
  `nickname`   VARCHAR(64) DEFAULT '',
  `role`       VARCHAR(32) NOT NULL DEFAULT 'user' COMMENT 'user/editor/admin',
  `avatar`     VARCHAR(500) DEFAULT '',
  `email`      VARCHAR(128) DEFAULT NULL,
  `phone`      VARCHAR(32) DEFAULT NULL,
  `status`     TINYINT NOT NULL DEFAULT 1,
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_user_username` (`username`),
  KEY `idx_user_role` (`role`),
  KEY `idx_user_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='用户';

CREATE TABLE IF NOT EXISTS `user_block` (
  `id`              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `user_id`         BIGINT UNSIGNED NOT NULL,
  `blocked_user_id` BIGINT UNSIGNED NOT NULL,
  `created_at`      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_user_block` (`user_id`, `blocked_user_id`),
  KEY `idx_user_block_user` (`user_id`),
  KEY `idx_user_block_blocked` (`blocked_user_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='用户屏蔽关系';

CREATE TABLE IF NOT EXISTS `user_category_subscription` (
  `id`          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `user_id`     BIGINT UNSIGNED NOT NULL,
  `category_id` BIGINT UNSIGNED NOT NULL COMMENT '关联 content_category.id',
  `created_at`  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at`  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_user_category_subscription` (`user_id`, `category_id`),
  KEY `idx_user_category_subscription_user` (`user_id`),
  KEY `idx_user_category_subscription_category` (`category_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='用户分类订阅';

-- =============================================================================
-- 三、内容互动
-- =============================================================================

-- 3.1 内容评论（原 news_comment 泛化）
CREATE TABLE IF NOT EXISTS `content_comment` (
  `id`         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `content_id` BIGINT UNSIGNED NOT NULL,
  `user_id`    BIGINT UNSIGNED NOT NULL,
  `parent_id`  BIGINT UNSIGNED DEFAULT NULL,
  `content`    TEXT NOT NULL,
  `media_json` JSON DEFAULT NULL,
  `like_count` INT NOT NULL DEFAULT 0,
  `status`     TINYINT NOT NULL DEFAULT 1,
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_content_comment_content` (`content_id`),
  KEY `idx_content_comment_user` (`user_id`),
  KEY `idx_content_comment_parent` (`parent_id`),
  KEY `idx_content_comment_status_time` (`status`, `created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='内容评论';

CREATE TABLE IF NOT EXISTS `user_like` (
  `id`          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `user_id`     BIGINT UNSIGNED NOT NULL,
  `target_type` VARCHAR(64) NOT NULL COMMENT 'content/content_comment/community_post/post_comment',
  `target_id`   BIGINT UNSIGNED NOT NULL,
  `created_at`  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_user_like_target` (`user_id`, `target_type`, `target_id`),
  KEY `idx_user_like_target` (`target_type`, `target_id`),
  KEY `idx_user_like_user` (`user_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='点赞';

CREATE TABLE IF NOT EXISTS `favorite` (
  `id`          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `user_id`     BIGINT UNSIGNED NOT NULL,
  `target_type` VARCHAR(64) NOT NULL COMMENT 'content/community_post',
  `target_id`   BIGINT UNSIGNED NOT NULL,
  `created_at`  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_favorite_target` (`user_id`, `target_type`, `target_id`),
  KEY `idx_favorite_target` (`target_type`, `target_id`),
  KEY `idx_favorite_user` (`user_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='收藏';

CREATE TABLE IF NOT EXISTS `browse_history` (
  `id`          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `user_id`     BIGINT UNSIGNED NOT NULL,
  `content_id`  BIGINT UNSIGNED DEFAULT NULL COMMENT '浏览的内容ID',
  `target_type` VARCHAR(64) DEFAULT 'content' COMMENT 'content/community_post',
  `target_id`   BIGINT UNSIGNED DEFAULT NULL,
  `browse_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `created_at`  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_browse_history_user_time` (`user_id`, `browse_time`),
  KEY `idx_browse_history_content` (`content_id`),
  KEY `idx_browse_history_target` (`user_id`, `target_type`, `target_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='浏览历史';

CREATE TABLE IF NOT EXISTS `hot_topic` (
  `id`          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `title`       VARCHAR(255) NOT NULL,
  `target_type` VARCHAR(64) DEFAULT 'content',
  `target_id`   BIGINT UNSIGNED DEFAULT NULL,
  `heat_score`  INT NOT NULL DEFAULT 0,
  `rank_no`     INT NOT NULL DEFAULT 0,
  `tag`         VARCHAR(64) DEFAULT '',
  `status`      TINYINT NOT NULL DEFAULT 1,
  `updated_at`  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  `created_at`  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_hot_topic_rank` (`rank_no`, `heat_score`),
  KEY `idx_hot_topic_target` (`target_type`, `target_id`),
  KEY `idx_hot_topic_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='热榜话题';

-- =============================================================================
-- 四、社区协同
-- =============================================================================

CREATE TABLE IF NOT EXISTS `community_post` (
  `id`             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `user_id`        BIGINT UNSIGNED NOT NULL,
  `content_id`     BIGINT UNSIGNED DEFAULT NULL COMMENT '关联内容(围绕内容发起讨论)',
  `title`          VARCHAR(255) NOT NULL,
  `content`        LONGTEXT,
  `topic_id`       BIGINT UNSIGNED DEFAULT NULL COMMENT '关联 content_topic.id',
  `tags`           JSON DEFAULT NULL,
  `images`         JSON DEFAULT NULL COMMENT '图片URL列表',
  `like_count`     INT NOT NULL DEFAULT 0,
  `comment_count`  INT NOT NULL DEFAULT 0,
  `favorite_count` INT NOT NULL DEFAULT 0,
  `view_count`     INT NOT NULL DEFAULT 0,
  `heat_score`     INT NOT NULL DEFAULT 0,
  `status`         TINYINT NOT NULL DEFAULT 1,
  `created_at`     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at`     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_community_post_user` (`user_id`),
  KEY `idx_community_post_content` (`content_id`),
  KEY `idx_community_post_topic` (`topic_id`),
  KEY `idx_community_post_status_heat` (`status`, `heat_score`),
  KEY `idx_community_post_time` (`created_at`),
  KEY `idx_community_post_view_count` (`view_count`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='社区帖子';

CREATE TABLE IF NOT EXISTS `post_comment` (
  `id`         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `post_id`    BIGINT UNSIGNED NOT NULL,
  `user_id`    BIGINT UNSIGNED NOT NULL,
  `parent_id`  BIGINT UNSIGNED DEFAULT NULL,
  `content`    TEXT NOT NULL,
  `media_json` JSON DEFAULT NULL,
  `like_count` INT NOT NULL DEFAULT 0,
  `status`     TINYINT NOT NULL DEFAULT 1,
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_post_comment_post` (`post_id`),
  KEY `idx_post_comment_user` (`user_id`),
  KEY `idx_post_comment_parent` (`parent_id`),
  KEY `idx_post_comment_status_time` (`status`, `created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='帖子评论';

CREATE TABLE IF NOT EXISTS `community_ai_session` (
  `id`                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `user_id`           BIGINT UNSIGNED NOT NULL,
  `title`             VARCHAR(255) NOT NULL,
  `summary`           VARCHAR(500) DEFAULT NULL,
  `source_type`       VARCHAR(50) DEFAULT NULL COMMENT 'content/community_post/free',
  `source_post_id`    BIGINT UNSIGNED DEFAULT NULL,
  `source_content_id` BIGINT UNSIGNED DEFAULT NULL,
  `status`            VARCHAR(20) NOT NULL DEFAULT 'active',
  `last_message_at`   DATETIME DEFAULT NULL,
  `created_at`        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at`        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_community_ai_session_user_id` (`user_id`),
  KEY `idx_community_ai_session_last_message_at` (`last_message_at`),
  KEY `idx_community_ai_session_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='社区 AI 会话';

CREATE TABLE IF NOT EXISTS `community_ai_message` (
  `id`               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `session_id`       BIGINT UNSIGNED NOT NULL,
  `user_id`          BIGINT UNSIGNED NOT NULL,
  `role`             VARCHAR(20) NOT NULL COMMENT 'user/assistant',
  `content`          TEXT NOT NULL,
  `request_payload`  JSON DEFAULT NULL,
  `response_payload` JSON DEFAULT NULL,
  `status`           VARCHAR(20) NOT NULL DEFAULT 'success',
  `error_message`    TEXT,
  `created_at`       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_community_ai_message_session_id` (`session_id`),
  KEY `idx_community_ai_message_user_id` (`user_id`),
  KEY `idx_community_ai_message_created_at` (`created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='社区 AI 消息';

-- 4.4 评论智能总结缓存
CREATE TABLE IF NOT EXISTS `ai_comment_summary` (
  `id`            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `target_type`   VARCHAR(32) NOT NULL COMMENT 'content/community_post',
  `target_id`     BIGINT UNSIGNED NOT NULL,
  `summary_json`  JSON NOT NULL COMMENT '总结要点/情绪分布/代表观点',
  `provider`      VARCHAR(32) DEFAULT '',
  `model`         VARCHAR(64) DEFAULT '',
  `comment_count` INT NOT NULL DEFAULT 0,
  `expires_at`    DATETIME DEFAULT NULL,
  `created_at`    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_comment_summary_target` (`target_type`, `target_id`),
  KEY `idx_comment_summary_expires` (`expires_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='评论智能总结缓存';

-- =============================================================================
-- 五、AI 能力与可编排任务
-- =============================================================================

-- 5.1 AI 生成记录
CREATE TABLE IF NOT EXISTS `ai_generate_record` (
  `id`                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `user_id`           BIGINT UNSIGNED DEFAULT NULL,
  `content_id`        BIGINT UNSIGNED DEFAULT NULL COMMENT '关联内容ID',
  `content_type`      VARCHAR(32) DEFAULT '' COMMENT '内容类型编码',
  `task_execution_id` BIGINT UNSIGNED DEFAULT NULL COMMENT '关联编排执行ID',
  `source`            VARCHAR(32) NOT NULL DEFAULT 'manual' COMMENT 'manual/content/upload',
  `source_title`      VARCHAR(255) DEFAULT '',
  `input_text`        LONGTEXT NOT NULL,
  `title_count`       INT NOT NULL DEFAULT 3,
  `summary_type`      VARCHAR(32) NOT NULL DEFAULT 'generate',
  `summary_style`     VARCHAR(64) DEFAULT '',
  `title_style`       VARCHAR(64) DEFAULT '',
  `summary_length`    VARCHAR(32) DEFAULT 'both',
  `candidate_titles`  JSON DEFAULT NULL,
  `summary_short`     TEXT,
  `summary_long`      TEXT,
  `summary_points`    JSON DEFAULT NULL,
  `keywords`          JSON DEFAULT NULL,
  `news_elements`     JSON DEFAULT NULL COMMENT '内容要素(人物/时间/地点等)',
  `risk_level`        VARCHAR(32) DEFAULT 'low',
  `risk_details`      TEXT,
  `check_result`      JSON DEFAULT NULL,
  `ai_source`         VARCHAR(16) DEFAULT 'mock' COMMENT 'mock/llm',
  `response_ms`       INT NOT NULL DEFAULT 0,
  `evidence_json`     LONGTEXT,
  `evidence_status`   TINYINT DEFAULT 0,
  `evidence_coverage` DECIMAL(5,2) DEFAULT 0.00,
  `status`            TINYINT NOT NULL DEFAULT 1,
  `created_at`        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at`        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_ai_record_user_time` (`user_id`, `created_at`),
  KEY `idx_ai_record_content` (`content_id`),
  KEY `idx_ai_record_execution` (`task_execution_id`),
  KEY `idx_ai_record_status` (`status`),
  KEY `idx_ai_record_source` (`source`),
  KEY `idx_ai_record_source_title` (`source_title`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='AI 生成记录';

-- 5.2 提示词模板（内容类型 + 处理任务 二维）
CREATE TABLE IF NOT EXISTS `ai_prompt_template` (
  `id`             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `name`           VARCHAR(100) NOT NULL COMMENT '模板名称',
  `content_type`   VARCHAR(32) NOT NULL DEFAULT 'all' COMMENT '适用内容类型, all=通用',
  `function_type`  VARCHAR(50) NOT NULL COMMENT '处理任务: summary_generation/title_generation/keyword_extraction/quality_check/timeline_generation/ai_chat',
  `prompt_content` TEXT NOT NULL COMMENT 'Prompt 文本',
  `variables_json` JSON DEFAULT NULL COMMENT '模板变量定义',
  `version`        VARCHAR(32) NOT NULL DEFAULT 'v1',
  `status`         TINYINT NOT NULL DEFAULT 1 COMMENT '1=启用,0=停用',
  `is_default`     TINYINT NOT NULL DEFAULT 0,
  `remark`         VARCHAR(255) DEFAULT '',
  `created_at`     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at`     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_prompt_type_func_version` (`content_type`, `function_type`, `version`),
  KEY `idx_prompt_function_type` (`function_type`),
  KEY `idx_prompt_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='提示词模板';

-- 5.3 提示词模板版本历史
CREATE TABLE IF NOT EXISTS `ai_prompt_template_version` (
  `id`             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `template_id`    BIGINT UNSIGNED NOT NULL,
  `version`        VARCHAR(32) NOT NULL,
  `name`           VARCHAR(100) NOT NULL,
  `content_type`   VARCHAR(32) NOT NULL DEFAULT 'all',
  `prompt_content` TEXT NOT NULL,
  `variables_json` JSON DEFAULT NULL,
  `change_note`    VARCHAR(255) DEFAULT '',
  `operator_id`    BIGINT UNSIGNED DEFAULT NULL,
  `created_at`     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_template_version` (`template_id`, `version`),
  KEY `idx_tpl_version_type` (`content_type`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='提示词模板版本';

-- 5.4 可编排处理节点注册
CREATE TABLE IF NOT EXISTS `task_node` (
  `id`                 BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `node_key`           VARCHAR(64) NOT NULL COMMENT '节点标识: summarize/quality_check/tag_extract/timeline',
  `name`               VARCHAR(64) NOT NULL,
  `category`           VARCHAR(32) DEFAULT '' COMMENT '节点分类',
  `description`        VARCHAR(255) DEFAULT '',
  `ai_function`        VARCHAR(64) DEFAULT '' COMMENT '对应 AI 服务能力标识',
  `prompt_template_id` BIGINT UNSIGNED DEFAULT NULL COMMENT '默认提示词模板',
  `input_schema`       JSON DEFAULT NULL,
  `output_schema`      JSON DEFAULT NULL,
  `default_config`     JSON DEFAULT NULL COMMENT '默认参数(模型/温度等)',
  `enabled`            TINYINT NOT NULL DEFAULT 1,
  `sort`               INT NOT NULL DEFAULT 0,
  `created_at`         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at`         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_task_node_key` (`node_key`),
  KEY `idx_task_node_enabled` (`enabled`, `sort`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='可编排处理节点';

-- 5.5 编排方案
CREATE TABLE IF NOT EXISTS `task_flow` (
  `id`              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `name`            VARCHAR(128) NOT NULL,
  `content_type_id` BIGINT UNSIGNED DEFAULT NULL COMMENT '适用内容类型, NULL=通用',
  `creator_id`      BIGINT UNSIGNED DEFAULT NULL,
  `scope`           VARCHAR(16) NOT NULL DEFAULT 'private' COMMENT 'system/public/private',
  `is_default`      TINYINT NOT NULL DEFAULT 0,
  `status`          TINYINT NOT NULL DEFAULT 1,
  `remark`          VARCHAR(255) DEFAULT '',
  `created_at`      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at`      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_task_flow_type_default` (`content_type_id`, `is_default`),
  KEY `idx_task_flow_creator` (`creator_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='处理编排方案';

-- 5.6 编排方案节点（parallel_group 相同则并行）
CREATE TABLE IF NOT EXISTS `task_flow_node` (
  `id`             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `flow_id`        BIGINT UNSIGNED NOT NULL,
  `node_id`        BIGINT UNSIGNED NOT NULL,
  `order_index`    INT NOT NULL DEFAULT 0 COMMENT '执行顺序',
  `parallel_group` VARCHAR(32) DEFAULT '' COMMENT '同组并行执行',
  `config_json`    JSON DEFAULT NULL COMMENT '节点级参数覆盖',
  `enabled`        TINYINT NOT NULL DEFAULT 1,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_flow_node` (`flow_id`, `node_id`),
  KEY `idx_flow_node_flow_order` (`flow_id`, `order_index`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='编排方案节点';

-- 5.7 处理执行实例
CREATE TABLE IF NOT EXISTS `task_execution` (
  `id`              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `flow_id`         BIGINT UNSIGNED NOT NULL,
  `content_id`      BIGINT UNSIGNED DEFAULT NULL,
  `user_id`         BIGINT UNSIGNED DEFAULT NULL,
  `trigger_type`    VARCHAR(16) NOT NULL DEFAULT 'manual' COMMENT 'manual/auto',
  `status`          ENUM('pending','running','completed','failed','cancelled') NOT NULL DEFAULT 'pending',
  `progress`        TINYINT UNSIGNED NOT NULL DEFAULT 0 COMMENT '完成百分比',
  `total_nodes`     TINYINT UNSIGNED NOT NULL DEFAULT 0,
  `completed_nodes` TINYINT UNSIGNED NOT NULL DEFAULT 0,
  `result_json`     JSON DEFAULT NULL,
  `error_message`   TEXT,
  `started_at`      DATETIME DEFAULT NULL,
  `completed_at`    DATETIME DEFAULT NULL,
  `created_at`      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_task_exec_content` (`content_id`),
  KEY `idx_task_exec_flow` (`flow_id`),
  KEY `idx_task_exec_user_time` (`user_id`, `created_at`),
  KEY `idx_task_exec_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='处理执行实例';

-- 5.8 节点执行明细（可观测性与步骤回放）
CREATE TABLE IF NOT EXISTS `task_execution_node` (
  `id`              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `execution_id`    BIGINT UNSIGNED NOT NULL,
  `node_id`         BIGINT UNSIGNED NOT NULL,
  `parallel_group`  VARCHAR(32) DEFAULT '',
  `status`          ENUM('pending','running','completed','failed','skipped') NOT NULL DEFAULT 'pending',
  `input_data`      JSON DEFAULT NULL,
  `output_data`     JSON DEFAULT NULL,
  `llm_provider`    VARCHAR(32) DEFAULT '',
  `llm_model`       VARCHAR(64) DEFAULT '',
  `request_tokens`  INT UNSIGNED DEFAULT 0,
  `response_tokens` INT UNSIGNED DEFAULT 0,
  `response_ms`     INT UNSIGNED DEFAULT 0,
  `retry_count`     TINYINT UNSIGNED NOT NULL DEFAULT 0,
  `error_message`   TEXT,
  `started_at`      DATETIME DEFAULT NULL,
  `completed_at`    DATETIME DEFAULT NULL,
  `created_at`      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_exec_node_exec` (`execution_id`),
  KEY `idx_exec_node_node` (`node_id`),
  KEY `idx_exec_node_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='节点执行明细';

-- 5.9 新闻编辑 Agent（保留，作为内置系统流程的一种执行形态）
CREATE TABLE IF NOT EXISTS `agent_task` (
  `id`              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `user_id`         BIGINT UNSIGNED NOT NULL COMMENT '执行用户ID',
  `content_id`      BIGINT UNSIGNED DEFAULT NULL COMMENT '关联内容(可空，支持自由文本)',
  `task_type`       VARCHAR(64) NOT NULL DEFAULT 'content_editor' COMMENT '任务类型标识',
  `input_text`      LONGTEXT NOT NULL COMMENT '原始输入文本',
  `cleaned_text`    LONGTEXT COMMENT '清洗后文本',
  `status`          ENUM('pending','running','completed','failed','cancelled') NOT NULL DEFAULT 'pending',
  `progress`        TINYINT UNSIGNED NOT NULL DEFAULT 0,
  `current_step`    VARCHAR(64) DEFAULT NULL,
  `result_json`     JSON DEFAULT NULL,
  `total_steps`     TINYINT UNSIGNED NOT NULL DEFAULT 8,
  `completed_steps` TINYINT UNSIGNED NOT NULL DEFAULT 0,
  `failed_step`     VARCHAR(64) DEFAULT NULL,
  `error_message`   TEXT,
  `started_at`      DATETIME DEFAULT NULL,
  `completed_at`    DATETIME DEFAULT NULL,
  `created_at`      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at`      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_agent_task_user` (`user_id`),
  KEY `idx_agent_task_content` (`content_id`),
  KEY `idx_agent_task_status` (`status`),
  KEY `idx_agent_task_type` (`task_type`),
  KEY `idx_agent_task_created` (`created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Agent 任务主表';

CREATE TABLE IF NOT EXISTS `agent_step_log` (
  `id`                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `task_id`           BIGINT UNSIGNED NOT NULL COMMENT '关联 agent_task.id',
  `step_order`        TINYINT UNSIGNED NOT NULL COMMENT '步骤序号',
  `step_name`         VARCHAR(64) NOT NULL COMMENT '步骤标识',
  `step_label`        VARCHAR(128) NOT NULL COMMENT '步骤中文名',
  `status`            ENUM('pending','running','completed','failed','skipped') NOT NULL DEFAULT 'pending',
  `input_data`        JSON DEFAULT NULL,
  `output_data`       JSON DEFAULT NULL,
  `llm_provider`      VARCHAR(32) DEFAULT NULL,
  `llm_model`         VARCHAR(64) DEFAULT NULL,
  `llm_request_tokens`  INT UNSIGNED DEFAULT 0,
  `llm_response_tokens` INT UNSIGNED DEFAULT 0,
  `response_ms`       INT UNSIGNED DEFAULT 0,
  `error_message`     TEXT,
  `retry_count`       TINYINT UNSIGNED NOT NULL DEFAULT 0,
  `started_at`        DATETIME DEFAULT NULL,
  `completed_at`      DATETIME DEFAULT NULL,
  `created_at`        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_step_log_task` (`task_id`),
  KEY `idx_step_log_step_name` (`step_name`),
  KEY `idx_step_log_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Agent 步骤执行日志';

-- =============================================================================
-- 六、事件脉络
-- =============================================================================

CREATE TABLE IF NOT EXISTS `event` (
  `id`          INT NOT NULL AUTO_INCREMENT,
  `title`       VARCHAR(500) NOT NULL COMMENT '事件标题',
  `description` TEXT COMMENT '事件描述',
  `keywords`    VARCHAR(500) DEFAULT NULL COMMENT '关键词(逗号分隔)',
  `status`      TINYINT DEFAULT 1 COMMENT '0=草稿,1=已发布,2=已归档',
  `created_at`  DATETIME DEFAULT CURRENT_TIMESTAMP,
  `updated_at`  DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_event_title` (`title`),
  KEY `idx_event_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='事件表';

CREATE TABLE IF NOT EXISTS `event_content_relation` (
  `id`              INT NOT NULL AUTO_INCREMENT,
  `event_id`        INT NOT NULL,
  `content_id`      INT NOT NULL,
  `similarity`      DECIMAL(5,4) DEFAULT 0.0000,
  `source_priority` TINYINT DEFAULT 0,
  `created_at`      DATETIME DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_event_content` (`event_id`, `content_id`),
  KEY `idx_event_content_event` (`event_id`),
  KEY `idx_event_content_content` (`content_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='事件内容关联表';

CREATE TABLE IF NOT EXISTS `event_conflict` (
  `id`             INT NOT NULL AUTO_INCREMENT,
  `event_id`       INT NOT NULL,
  `conflict_type`  VARCHAR(50) NOT NULL COMMENT 'numeric/entity/description',
  `field_name`     VARCHAR(100) DEFAULT NULL,
  `content1_id`    INT NOT NULL,
  `content1_value` TEXT,
  `content2_id`    INT NOT NULL,
  `content2_value` TEXT,
  `similarity`     DECIMAL(5,4) DEFAULT 0.0000,
  `status`         TINYINT DEFAULT 0 COMMENT '0=待审核,1=已确认,2=已排除',
  `created_at`     DATETIME DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_event_conflict` (`event_id`),
  KEY `idx_conflict_type` (`conflict_type`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='事件冲突表';

CREATE TABLE IF NOT EXISTS `event_timeline` (
  `id`                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `topic_id`          BIGINT UNSIGNED NOT NULL COMMENT '关联 content_topic.id',
  `timeline_json`     JSON NOT NULL,
  `source_content_ids` JSON DEFAULT NULL,
  `metadata_json`     TEXT,
  `relationships_json` TEXT,
  `schema_version`    VARCHAR(20) DEFAULT '1.0',
  `generate_status`   VARCHAR(32) NOT NULL DEFAULT 'success',
  `error_message`     TEXT,
  `generated_at`      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `created_at`        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at`        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_event_timeline_topic` (`topic_id`),
  KEY `idx_event_timeline_status` (`generate_status`),
  KEY `idx_event_timeline_time` (`generated_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='事件时间线';

-- =============================================================================
-- 七、用户画像与推荐
-- =============================================================================

CREATE TABLE IF NOT EXISTS `user_interest_tag` (
  `id`         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `user_id`    BIGINT UNSIGNED NOT NULL,
  `tag`        VARCHAR(64) NOT NULL,
  `domain`     VARCHAR(32) NOT NULL DEFAULT '' COMMENT '领域/内容类型',
  `score`      DECIMAL(6,3) NOT NULL DEFAULT 0 COMMENT '兴趣分值',
  `source`     VARCHAR(16) NOT NULL DEFAULT 'behavior' COMMENT 'behavior/explicit',
  `read_count` INT NOT NULL DEFAULT 0,
  `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_user_tag_domain` (`user_id`, `tag`, `domain`),
  KEY `idx_user_tag_score` (`user_id`, `score`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='用户兴趣标签';

CREATE TABLE IF NOT EXISTS `profile_weekly_report_cache` (
  `id`                      BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `user_id`                 BIGINT UNSIGNED NOT NULL,
  `range_days`             INT NOT NULL DEFAULT 7,
  `report_date`            DATE NOT NULL,
  `input_hash`             VARCHAR(64) NOT NULL,
  `ai_summary`             TEXT,
  `ai_insights`            JSON DEFAULT NULL,
  `ai_suggestions`         JSON DEFAULT NULL,
  `ai_source`              VARCHAR(32) NOT NULL DEFAULT 'llm',
  `quality_score`          DECIMAL(3,2) NOT NULL DEFAULT 0.00,
  `page_analyses_overview`   TEXT,
  `page_analyses_trajectory` TEXT,
  `page_analyses_conclusion` TEXT,
  `reading_style`          TEXT,
  `closing`                TEXT,
  `created_at`             DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at`             DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_user_report` (`user_id`, `range_days`, `report_date`, `input_hash`),
  KEY `idx_user_date` (`user_id`, `report_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='个人阅读周报缓存';

-- =============================================================================
-- 八、运维管理
-- =============================================================================

CREATE TABLE IF NOT EXISTS `system_config` (
  `id`           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `config_key`   VARCHAR(100) NOT NULL,
  `config_value` TEXT,
  `config_type`  VARCHAR(32) NOT NULL DEFAULT 'string',
  `description`  VARCHAR(255) DEFAULT '',
  `editable`     TINYINT NOT NULL DEFAULT 1,
  `created_at`   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at`   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_config_key` (`config_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='系统配置';

CREATE TABLE IF NOT EXISTS `admin_operation_log` (
  `id`            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `operator_id`   BIGINT UNSIGNED DEFAULT NULL,
  `operator_name` VARCHAR(100) DEFAULT '',
  `operator_role` VARCHAR(50) DEFAULT '',
  `module`        VARCHAR(100) DEFAULT '',
  `action`        VARCHAR(100) DEFAULT '',
  `target_type`   VARCHAR(100) DEFAULT '',
  `target_id`     VARCHAR(100) DEFAULT '',
  `description`   VARCHAR(500) DEFAULT '',
  `ip_address`    VARCHAR(100) DEFAULT '',
  `user_agent`    VARCHAR(500) DEFAULT '',
  `result`        VARCHAR(50) DEFAULT 'success',
  `error_message` TEXT,
  `created_at`    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_admin_operation_log_operator` (`operator_id`, `created_at`),
  KEY `idx_admin_operation_log_module_action` (`module`, `action`),
  KEY `idx_admin_operation_log_result_time` (`result`, `created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='后台操作日志';

CREATE TABLE IF NOT EXISTS `backup_record` (
  `id`            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `backup_name`   VARCHAR(255) NOT NULL,
  `backup_type`   VARCHAR(50) DEFAULT 'manual',
  `file_path`     VARCHAR(500) DEFAULT '',
  `file_size`     BIGINT DEFAULT 0,
  `status`        VARCHAR(50) DEFAULT 'pending',
  `message`       TEXT,
  `operator_id`   BIGINT UNSIGNED DEFAULT NULL,
  `operator_name` VARCHAR(100) DEFAULT '',
  `created_at`    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `finished_at`   DATETIME DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `idx_backup_record_status_time` (`status`, `created_at`),
  KEY `idx_backup_record_type_time` (`backup_type`, `created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='数据备份记录';

SET FOREIGN_KEY_CHECKS = 1;

-- =============================================================================
-- 九、可选基础数据（按需执行；不执行不影响建表）
-- =============================================================================
-- INSERT IGNORE INTO `content_type` (`code`, `name`, `description`, `sort`) VALUES
--   ('article', '资讯文章', '新闻、资讯、评论等媒体类内容', 1),
--   ('paper',   '学术文献', '论文、综述、研究报告', 2),
--   ('doc',     '企业文档', '制度、方案、合同等办公文档', 3),
--   ('social',  '社交媒体', '帖子、动态、短评', 4);
--
-- INSERT IGNORE INTO `task_node` (`node_key`, `name`, `category`, `ai_function`, `sort`) VALUES
--   ('summarize',     '标题摘要生成', 'generation', 'generate-title-summary', 1),
--   ('quality_check', '内容质检',     'check',      'check-consistency',      2),
--   ('tag_extract',   '标签提取',     'extract',    'extract-elements',       3),
--   ('timeline',      '脉络梳理',     'analysis',   'generate-timeline',      4);
