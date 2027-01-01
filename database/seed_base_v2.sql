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
-- 注意：preview 库里 7=娱乐(entertainment)、8=国际(world)，与本文件写法不同；
-- 因此这里用 INSERT IGNORE，已存在的分类一律不覆盖，避免把「娱乐」改名成「文化」。
INSERT IGNORE INTO `content_category` (`id`, `content_type_id`, `name`, `code`, `description`, `sort`, `status`) VALUES
  (1, NULL, '推荐', 'recommend',     '首页推荐内容',       1, 1),
  (2, NULL, '时政', 'politics',      '时政要闻',           2, 1),
  (3, NULL, '社会', 'society',       '社会民生',           3, 1),
  (4, NULL, '财经', 'finance',       '财经商业',           4, 1),
  (5, NULL, '科技', 'technology',    '科技数码',           5, 1),
  (6, NULL, '体育', 'sports',        '体育赛事',           6, 1),
  (7, NULL, '文化', 'culture',       '文化艺术',           7, 1),
  (8, NULL, '国际', 'international', '国际新闻',           8, 1);

-- 3. 内容话题（事件脉络用）
INSERT INTO `content_topic` (`id`, `topic_name`, `summary`, `keyword_list`, `heat_score`, `source_type`, `status`) VALUES
  (1, '人工智能技术发展', '人工智能从模型能力展示走向产业落地', JSON_ARRAY('人工智能', '大模型', '产业应用'), 80, 'manual', 1)
ON DUPLICATE KEY UPDATE `topic_name` = VALUES(`topic_name`), `summary` = VALUES(`summary`);

-- 4. 测试账号（密码明文，与后端 auth 校验逻辑一致）
-- 用 INSERT IGNORE：已有账号一律不改，避免覆盖 preview 库里真实用户的角色与密码。
INSERT IGNORE INTO `user` (`id`, `username`, `password`, `nickname`, `role`, `avatar`, `status`) VALUES
  (1, 'user',   '123456', '普通用户',   'user',   '', 1),
  (2, 'editor', '123456', '审核编辑',   'editor', '', 1),
  (3, 'admin',  '123456', '系统管理员', 'admin',  '', 1);

-- 5. 可编排处理节点
-- 只补缺失节点，不覆盖库里已有定义（当前 6 个节点由迁移 035 维护）。
-- 注意：这里不再插入 timeline（脉络梳理）节点——项目已决定把它从编排里移除，
-- 事件脉络只保留独立 /timeline 模块呈现。
INSERT IGNORE INTO `task_node` (`node_key`, `name`, `category`, `description`, `ai_function`, `sort`, `enabled`) VALUES
  ('summarize',     '标题摘要生成', 'generation', '生成候选标题与长短摘要',     'generate-title-summary', 1, 1),
  ('quality_check', '内容质检',     'check',      '一致性与风险检查',           'check-consistency',      2, 1),
  ('tag_extract',   '标签提取',     'extract',    '关键词与内容要素抽取',       'extract-elements',       3, 1);

-- 6. 默认提示词模板
-- 已由 database/seed_prompt_templates.py 统一按「function_type + content_type」幂等写入
-- （模板正文以 backend/app/modules/ai/prompt_templates.py 内置字典为准）。
-- 这里不再重复插入，避免出现 'all' 与 'general' 两套互不匹配的模板。
