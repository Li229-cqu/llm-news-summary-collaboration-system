-- =============================================================================
-- 智汇内容协作平台 · 基础数据（测试账号 + 字典数据）
-- 对应 schema_v2.sql，可重复执行
-- =============================================================================

SET NAMES utf8mb4;

-- 1. 内容类型
INSERT INTO `content_type` (`code`, `name`, `description`, `adapter_key`, `sort`, `status`) VALUES
  ('article', '资讯文章', '新闻、资讯、评论等媒体类内容', 'rss',    1, 1),
  ('paper',   '学术文献', '论文、综述、研究报告',           'openalex', 2, 1),
  ('doc',     '企业文档', '制度、方案、合同等办公文档',     'upload',  3, 1),
  ('social',  '社交媒体', '帖子、动态、短评',               'manual',  4, 1)
ON DUPLICATE KEY UPDATE `name` = VALUES(`name`), `description` = VALUES(`description`), `sort` = VALUES(`sort`);

-- 2. 内容分类
INSERT INTO `content_category` (`id`, `content_type_id`, `name`, `code`, `description`, `sort`, `status`) VALUES
  (1, NULL, '推荐', 'recommend',     '首页推荐内容',       1, 1),
  (2, NULL, '时政', 'politics',      '时政要闻',           2, 1),
  (3, NULL, '社会', 'society',       '社会民生',           3, 1),
  (4, NULL, '财经', 'finance',       '财经商业',           4, 1),
  (5, NULL, '科技', 'technology',    '科技数码',           5, 1),
  (6, NULL, '体育', 'sports',        '体育赛事',           6, 1),
  (7, NULL, '文化', 'culture',       '文化艺术',           7, 1),
  (8, NULL, '国际', 'international', '国际新闻',           8, 1)
ON DUPLICATE KEY UPDATE `name` = VALUES(`name`), `content_type_id` = VALUES(`content_type_id`), `sort` = VALUES(`sort`);

-- 3. 内容话题（事件脉络用）
INSERT INTO `content_topic` (`id`, `topic_name`, `summary`, `keyword_list`, `heat_score`, `source_type`, `status`) VALUES
  (1, '人工智能技术发展', '人工智能从模型能力展示走向产业落地', JSON_ARRAY('人工智能', '大模型', '产业应用'), 80, 'manual', 1)
ON DUPLICATE KEY UPDATE `topic_name` = VALUES(`topic_name`), `summary` = VALUES(`summary`);

-- 4. 测试账号（密码明文，与后端 auth 校验逻辑一致）
INSERT INTO `user` (`id`, `username`, `password`, `nickname`, `role`, `avatar`, `status`) VALUES
  (1, 'user',   '123456', '普通用户',   'user',   '', 1),
  (2, 'editor', '123456', '审核编辑',   'editor', '', 1),
  (3, 'admin',  '123456', '系统管理员', 'admin',  '', 1)
ON DUPLICATE KEY UPDATE `password` = VALUES(`password`), `nickname` = VALUES(`nickname`), `role` = VALUES(`role`), `status` = VALUES(`status`);

-- 5. 可编排处理节点
INSERT INTO `task_node` (`node_key`, `name`, `category`, `description`, `ai_function`, `sort`, `enabled`) VALUES
  ('summarize',     '标题摘要生成', 'generation', '生成候选标题与长短摘要',     'generate-title-summary', 1, 1),
  ('quality_check', '内容质检',     'check',      '一致性与风险检查',           'check-consistency',      2, 1),
  ('tag_extract',   '标签提取',     'extract',    '关键词与内容要素抽取',       'extract-elements',       3, 1),
  ('timeline',      '脉络梳理',     'analysis',   '事件时间线生成',             'generate-timeline',      4, 1)
ON DUPLICATE KEY UPDATE `name` = VALUES(`name`), `ai_function` = VALUES(`ai_function`), `sort` = VALUES(`sort`);

-- 6. 默认提示词模板
INSERT INTO `ai_prompt_template` (`name`, `content_type`, `function_type`, `prompt_content`, `version`, `status`, `is_default`, `remark`) VALUES
  ('通用摘要生成', 'all', 'summary_generation', '请阅读以下内容，生成 {{length}} 字摘要，保持客观中立，不添加原文没有的信息。\n\n{{content}}', 'v1', 1, 1, '通用默认模板'),
  ('通用标题生成', 'all', 'title_generation',   '请为以下内容生成 {{title_count}} 个候选标题，风格：{{style}}。\n\n{{content}}', 'v1', 1, 1, '通用默认模板'),
  ('关键词提取',   'all', 'keyword_extraction', '请从以下内容中提取 {{keyword_count}} 个关键词，按重要性排序，输出 JSON 数组。\n\n{{content}}', 'v1', 1, 1, '通用默认模板'),
  ('一致性质检',   'all', 'quality_check',      '请检查以下内容是否存在事实矛盾、表述风险与逻辑问题，输出问题清单与修改建议。\n\n{{content}}', 'v1', 1, 1, '通用默认模板')
ON DUPLICATE KEY UPDATE `prompt_content` = VALUES(`prompt_content`), `remark` = VALUES(`remark`);
