-- 035 补全任务编排的基础数据
-- 说明：task_node / task_flow / task_flow_node 三张表此前已建好但没有任何数据，
--      这里登记节点（与代码里的执行器一一对应）、声明依赖、并预置三条系统默认流程。
--      全部写成幂等语句，可重复执行。

-- 1. 新增节点（已有 3 个：summarize / quality_check / tag_extract）
INSERT INTO task_node (node_key, name, category, description, ai_function, default_config, enabled, sort)
SELECT 'clean_text', '文本清洗', 'clean', '本地规则清洗正文，去 HTML、合并空行、丢广告行', '', '{"requires": [], "drop_lines": []}', 1, 0
WHERE NOT EXISTS (SELECT 1 FROM task_node WHERE node_key = 'clean_text');

INSERT INTO task_node (node_key, name, category, description, ai_function, default_config, enabled, sort)
SELECT 'edit_suggestions', '编辑建议', 'generation', '基于质检结果给出可执行的修改建议与发布判断', 'edit-suggestions', '{"requires": ["quality_check"]}', 1, 5
WHERE NOT EXISTS (SELECT 1 FROM task_node WHERE node_key = 'edit_suggestions');

INSERT INTO task_node (node_key, name, category, description, ai_function, default_config, enabled, sort)
SELECT 'comment_summary', '评论总结', 'analysis', '汇总评论区观点、情绪与关键点', 'comment-summary', '{"requires": [], "max_comments": 50}', 1, 7
WHERE NOT EXISTS (SELECT 1 FROM task_node WHERE node_key = 'comment_summary');

-- 2. 给原有节点补依赖声明（此前 default_config 为 NULL）
UPDATE task_node SET default_config = '{"requires": ["clean_text"]}' WHERE node_key = 'summarize';
UPDATE task_node SET default_config = '{"requires": ["clean_text", "summarize"]}' WHERE node_key = 'quality_check';
UPDATE task_node SET default_config = '{"requires": ["clean_text"]}' WHERE node_key = 'tag_extract';

-- 2.1 事件脉络相关节点下线（话题匹配、脉络梳理）
DELETE FROM task_node WHERE node_key IN ('timeline', 'topic_match');

-- 3. 系统默认流程
INSERT INTO task_flow (name, content_type_id, creator_id, scope, is_default, status, remark)
SELECT '内容标准化（通用）', NULL, NULL, 'system', 1, 1, '清洗 → 标签 → 摘要'
WHERE NOT EXISTS (SELECT 1 FROM task_flow WHERE name = '内容标准化（通用）' AND scope = 'system');

INSERT INTO task_flow (name, content_type_id, creator_id, scope, is_default, status, remark)
SELECT '新闻发布前质检', 1, NULL, 'system', 1, 1, '清洗 → 摘要 → 质检 → 编辑建议'
WHERE NOT EXISTS (SELECT 1 FROM task_flow WHERE name = '新闻发布前质检' AND scope = 'system');

INSERT INTO task_flow (name, content_type_id, creator_id, scope, is_default, status, remark)
SELECT '论文要点提炼', 2, NULL, 'system', 1, 1, '清洗 → 摘要 → 标签'
WHERE NOT EXISTS (SELECT 1 FROM task_flow WHERE name = '论文要点提炼' AND scope = 'system');

-- 4. 流程节点（order_index 按层级排，parallel_group 标记同层可并发）
INSERT INTO task_flow_node (flow_id, node_id, order_index, parallel_group, enabled)
SELECT f.id, n.id, 1, 'g1', 1 FROM task_flow f JOIN task_node n ON n.node_key = 'clean_text'
WHERE f.name = '内容标准化（通用）' AND f.scope = 'system'
  AND NOT EXISTS (SELECT 1 FROM task_flow_node x WHERE x.flow_id = f.id AND x.node_id = n.id);

INSERT INTO task_flow_node (flow_id, node_id, order_index, parallel_group, enabled)
SELECT f.id, n.id, 2, 'g2', 1 FROM task_flow f JOIN task_node n ON n.node_key = 'tag_extract'
WHERE f.name = '内容标准化（通用）' AND f.scope = 'system'
  AND NOT EXISTS (SELECT 1 FROM task_flow_node x WHERE x.flow_id = f.id AND x.node_id = n.id);

INSERT INTO task_flow_node (flow_id, node_id, order_index, parallel_group, enabled)
SELECT f.id, n.id, 2, 'g2', 1 FROM task_flow f JOIN task_node n ON n.node_key = 'summarize'
WHERE f.name = '内容标准化（通用）' AND f.scope = 'system'
  AND NOT EXISTS (SELECT 1 FROM task_flow_node x WHERE x.flow_id = f.id AND x.node_id = n.id);

INSERT INTO task_flow_node (flow_id, node_id, order_index, parallel_group, enabled)
SELECT f.id, n.id, 1, 'g1', 1 FROM task_flow f JOIN task_node n ON n.node_key = 'clean_text'
WHERE f.name = '新闻发布前质检' AND f.scope = 'system'
  AND NOT EXISTS (SELECT 1 FROM task_flow_node x WHERE x.flow_id = f.id AND x.node_id = n.id);

INSERT INTO task_flow_node (flow_id, node_id, order_index, parallel_group, enabled)
SELECT f.id, n.id, 2, 'g2', 1 FROM task_flow f JOIN task_node n ON n.node_key = 'summarize'
WHERE f.name = '新闻发布前质检' AND f.scope = 'system'
  AND NOT EXISTS (SELECT 1 FROM task_flow_node x WHERE x.flow_id = f.id AND x.node_id = n.id);

INSERT INTO task_flow_node (flow_id, node_id, order_index, parallel_group, enabled)
SELECT f.id, n.id, 3, 'g3', 1 FROM task_flow f JOIN task_node n ON n.node_key = 'quality_check'
WHERE f.name = '新闻发布前质检' AND f.scope = 'system'
  AND NOT EXISTS (SELECT 1 FROM task_flow_node x WHERE x.flow_id = f.id AND x.node_id = n.id);

INSERT INTO task_flow_node (flow_id, node_id, order_index, parallel_group, enabled)
SELECT f.id, n.id, 4, 'g4', 1 FROM task_flow f JOIN task_node n ON n.node_key = 'edit_suggestions'
WHERE f.name = '新闻发布前质检' AND f.scope = 'system'
  AND NOT EXISTS (SELECT 1 FROM task_flow_node x WHERE x.flow_id = f.id AND x.node_id = n.id);

INSERT INTO task_flow_node (flow_id, node_id, order_index, parallel_group, enabled)
SELECT f.id, n.id, 1, 'g1', 1 FROM task_flow f JOIN task_node n ON n.node_key = 'clean_text'
WHERE f.name = '论文要点提炼' AND f.scope = 'system'
  AND NOT EXISTS (SELECT 1 FROM task_flow_node x WHERE x.flow_id = f.id AND x.node_id = n.id);

INSERT INTO task_flow_node (flow_id, node_id, order_index, parallel_group, enabled)
SELECT f.id, n.id, 2, 'g2', 1 FROM task_flow f JOIN task_node n ON n.node_key = 'summarize'
WHERE f.name = '论文要点提炼' AND f.scope = 'system'
  AND NOT EXISTS (SELECT 1 FROM task_flow_node x WHERE x.flow_id = f.id AND x.node_id = n.id);

INSERT INTO task_flow_node (flow_id, node_id, order_index, parallel_group, enabled)
SELECT f.id, n.id, 2, 'g2', 1 FROM task_flow f JOIN task_node n ON n.node_key = 'tag_extract'
WHERE f.name = '论文要点提炼' AND f.scope = 'system'
  AND NOT EXISTS (SELECT 1 FROM task_flow_node x WHERE x.flow_id = f.id AND x.node_id = n.id);
