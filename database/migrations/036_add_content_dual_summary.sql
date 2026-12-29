-- 036_add_content_dual_summary.sql
-- 目标库：llm_content_v2_preview
-- 摘要拆分：AI 生成会同时产出短摘要与长摘要，原 content.summary 一列装不下，
-- 新增 summary_short / summary_long 两列；summary 保留为「当前展示摘要」（写回时长摘要优先）。

ALTER TABLE `content`
  ADD COLUMN `summary_short` TEXT DEFAULT NULL COMMENT 'AI 生成的短摘要（约 50 字）' AFTER `summary`,
  ADD COLUMN `summary_long`  TEXT DEFAULT NULL COMMENT 'AI 生成长摘要（约 300-500 字）' AFTER `summary_short`;
