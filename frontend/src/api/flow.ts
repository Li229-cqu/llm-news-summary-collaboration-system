/** 任务编排 API：节点注册表、流程、执行与写回。 */

import request from './request'

export interface FlowNodeMeta {
  id: number | null
  node_key: string
  name: string
  category: string
  description: string
  ai_function: string
  enabled: boolean
  sort: number
  requires: string[]
  has_executor: boolean
  config: Record<string, unknown>
}

export interface FlowNodeMetaList {
  items: FlowNodeMeta[]
  total: number
}

export interface FlowNodeItem {
  node_id: number | null
  node_key: string
  name: string
  order_index: number
  parallel_group: string
  enabled: boolean
  config: Record<string, unknown>
}

export interface FlowItem {
  id: number
  name: string
  content_type_id: number | null
  creator_id: number | null
  scope: string
  is_default: boolean
  status: number
  remark: string
  created_at: string | null
  nodes: FlowNodeItem[]
}

export interface FlowList {
  items: FlowItem[]
  total: number
}

export interface RunResult {
  execution_id: number
  flow_id: number
  total_nodes: number
}

export interface ExecutionNodeDetail {
  execution_node_id: number
  node_key: string
  name: string
  parallel_group: string
  status: 'pending' | 'running' | 'completed' | 'failed' | 'skipped'
  output: Record<string, unknown>
  provider: string
  model: string
  request_tokens: number
  response_tokens: number
  response_ms: number
  retry_count: number
  error_message: string
  started_at: string | null
  completed_at: string | null
}

export interface ExecutionDetail {
  id: number
  flow_id: number | null
  content_id: number | null
  trigger_type: string
  status: 'pending' | 'running' | 'completed' | 'failed' | 'cancelled'
  progress: number
  total_nodes: number
  completed_nodes: number
  error_message: string
  started_at: string | null
  completed_at: string | null
  created_at: string | null
  nodes: ExecutionNodeDetail[]
}

export interface ApplyResult {
  content_id: number
  updated: string[]
  summary: string
  summary_short: string
  summary_long: string
  tags: string[]
}

/** 节点注册表：库里定义与代码执行器对齐后的清单。 */
export function getFlowNodes() {
  return request.get<FlowNodeMetaList, FlowNodeMetaList>('/api/ai/nodes')
}

/** 流程列表，可按内容类型过滤。 */
export function getFlows(contentTypeId?: number) {
  const params = contentTypeId ? { content_type_id: contentTypeId } : undefined
  return request.get<FlowList, FlowList>('/api/ai/flows', { params })
}

/** 临时组合执行：详情页勾选任务即跑。params 为侧栏生成参数的临时覆盖。 */
export function runPipeline(payload: { content_id: number; node_keys: string[]; params?: Record<string, unknown> }) {
  return request.post<RunResult, RunResult>('/api/ai/pipeline/run', payload)
}

/** 按已保存的流程执行。 */
export function runFlow(flowId: number, payload: { content_id: number; params?: Record<string, unknown> }) {
  return request.post<RunResult, RunResult>(`/api/ai/flows/${flowId}/run`, payload)
}

/** 轮询执行进度与逐节点结果。 */
export function getExecution(executionId: number) {
  return request.get<ExecutionDetail, ExecutionDetail>(`/api/ai/executions/${executionId}`)
}

/** 把执行结果写回内容（只覆盖摘要与标签）。 */
export function applyExecution(executionId: number, nodeKeys: string[]) {
  return request.post<ApplyResult, ApplyResult>(`/api/ai/executions/${executionId}/apply`, {
    node_keys: nodeKeys,
  })
}
