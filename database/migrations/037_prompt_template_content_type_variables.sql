-- 037 提示词模板配置化：补齐内容类型与变量声明列，并预置默认模板。
-- 说明：
-- 1. ai_prompt_template 原表见 019；这里补充 content_type（内容类型维度）与
--    variables_json（模板可用变量声明）两列，重复执行时“Duplicate column”被忽略。
-- 2. 默认模板文本以代码内置字典（backend/app/modules/ai/prompt_templates.py）为准，
--    由 database/seed_prompt_templates.py 幂等写入；本文件只保证列结构就位。

ALTER TABLE `ai_prompt_template`
  ADD COLUMN `content_type` VARCHAR(32) NOT NULL DEFAULT 'general' COMMENT '内容类型: general/news/paper/post 等' AFTER `function_type`;

ALTER TABLE `ai_prompt_template`
  ADD COLUMN `variables_json` JSON NULL COMMENT '模板可用变量声明(JSON数组)' AFTER `prompt_content`;

-- 索引：按 内容类型 + 处理任务 检索默认模板
ALTER TABLE `ai_prompt_template`
  ADD KEY `idx_content_type` (`content_type`);
