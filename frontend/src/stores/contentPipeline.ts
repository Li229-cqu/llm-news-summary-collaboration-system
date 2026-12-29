/** 任务编排状态：子任务选择、执行轮询与结果写回，供智审生成页的侧边栏与结果区共用。 */

import { defineStore } from 'pinia'

import {
  applyExecution,
  getExecution,
  getFlowNodes,
  getFlows,
  runFlow,
  runPipeline,
  type ApplyResult,
  type ExecutionDetail,
  type ExecutionNodeDetail,
  type FlowItem,
  type FlowNodeMeta,
} from '@/api/flow'

export const APPLYABLE_NODES = ['summarize', 'tag_extract']

export const NODE_GROUP_LABELS: Record<string, string> = {
  clean: '文本处理',
  extract: '信息抽取',
  generation: '生成',
  check: '质检',
  analysis: '分析',
  other: '其他',
}

export interface PipelineContent {
  id: number
  contentTypeId: number | null
  title: string
  url: string
}

export const useContentPipelineStore = defineStore('contentPipeline', {
  state: () => ({
    content: null as PipelineContent | null,
    nodes: [] as FlowNodeMeta[],
    flows: [] as FlowItem[],
    selected: [] as string[],
    flowId: null as number | null,
    execution: null as ExecutionDetail | null,
    executionId: null as number | null,
    running: false,
    applying: false,
    loading: false,
    error: '',
  }),

  getters: {
    nodeMap(state): Record<string, FlowNodeMeta> {
      const map: Record<string, FlowNodeMeta> = {}
      state.nodes.forEach((node) => {
        map[node.node_key] = node
      })
      return map
    },

    groupedNodes(state): { category: string; label: string; items: FlowNodeMeta[] }[] {
      const order = ['clean', 'extract', 'generation', 'check', 'analysis', 'other']
      const buckets: Record<string, FlowNodeMeta[]> = {}
      state.nodes.forEach((node) => {
        const key = order.includes(node.category) ? node.category : 'other'
        buckets[key] = buckets[key] || []
        buckets[key].push(node)
      })
      return order
        .filter((key) => buckets[key]?.length)
        .map((key) => ({ category: key, label: NODE_GROUP_LABELS[key] || key, items: buckets[key] }))
    },

    /** 勾选节点 + 依赖闭包 = 实际执行计划。 */
    planKeys(state): string[] {
      const result: string[] = []
      const map: Record<string, FlowNodeMeta> = {}
      state.nodes.forEach((node) => {
        map[node.node_key] = node
      })
      const visit = (key: string) => {
        if (result.includes(key)) return
        map[key]?.requires.forEach(visit)
        result.push(key)
      }
      state.selected.forEach(visit)
      return result
    },

    autoAdded(): string[] {
      return this.planKeys.filter((key: string) => !this.selected.includes(key))
    },

    canApply(state): boolean {
      if (state.execution?.status !== 'completed') return false
      return (state.execution?.nodes || []).some(
        (node) => APPLYABLE_NODES.includes(node.node_key) && node.status === 'completed',
      )
    },

    applyTargets(state): string[] {
      return (state.execution?.nodes || [])
        .filter((node) => APPLYABLE_NODES.includes(node.node_key) && node.status === 'completed')
        .map((node) => node.node_key)
    },
  },

  actions: {
    nodeLabel(key: string) {
      return this.nodeMap[key]?.name || key
    },

    async bindContent(content: PipelineContent) {
      const changed = this.content?.id !== content.id || this.content?.contentTypeId !== content.contentTypeId
      this.content = content
      if (changed) {
        this.selected = []
        this.flowId = null
        this.execution = null
        this.executionId = null
        this.error = ''
      }
      await this.loadOptions()
      if (!this.selected.length) this.pickDefaultFlow()
    },

    async loadOptions() {
      this.loading = true
      try {
        if (!this.nodes.length) {
          const nodeResult = await getFlowNodes()
          this.nodes = nodeResult.items.filter((node) => node.enabled && node.has_executor)
        }
        const flowResult = await getFlows()
        const currentType = this.content?.contentTypeId ?? null
        this.flows = flowResult.items.filter(
          (flow) =>
            flow.status === 1 &&
            (flow.content_type_id === null || flow.content_type_id === currentType),
        )
      } catch {
        this.error = '任务清单加载失败'
      } finally {
        this.loading = false
      }
    },

    pickDefaultFlow() {
      const currentType = this.content?.contentTypeId ?? null
      const preferred =
        this.flows.find((flow) => flow.is_default && flow.content_type_id === currentType) ||
        this.flows.find((flow) => flow.content_type_id === currentType) ||
        this.flows.find((flow) => flow.is_default) ||
        this.flows.find((flow) => flow.content_type_id === null)
      if (!preferred) return
      this.flowId = preferred.id
      this.selected = preferred.nodes.map((node) => node.node_key)
    },

    toggleNode(key: string) {
      if (this.running) return
      this.flowId = null
      this.selected = this.selected.includes(key)
        ? this.selected.filter((item) => item !== key)
        : [...this.selected, key]
    },

    useFlow(flow: FlowItem) {
      if (this.running) return
      if (this.flowId === flow.id) {
        this.flowId = null
        this.selected = []
        return
      }
      this.flowId = flow.id
      this.selected = flow.nodes.map((node) => node.node_key)
    },

    async run(params: Record<string, unknown> = {}) {
      if (!this.content || this.running) return
      this.running = true
      this.execution = null
      this.executionId = null
      this.error = ''
      try {
        const result = this.flowId
          ? await runFlow(this.flowId, { content_id: this.content.id, params })
          : await runPipeline({ content_id: this.content.id, node_keys: this.planKeys, params })
        this.executionId = result.execution_id
        await this.poll()
      } catch (error) {
        this.error = error instanceof Error ? error.message : '执行失败'
        this.running = false
      }
    },

    async poll() {
      if (!this.executionId) {
        this.running = false
        return
      }
      try {
        this.execution = await getExecution(this.executionId)
      } catch {
        this.running = false
        return
      }
      if (['completed', 'failed', 'cancelled'].includes(this.execution.status)) {
        this.running = false
        return
      }
      await new Promise((resolve) => setTimeout(resolve, 1500))
      if (this.running) await this.poll()
    },

    async apply(): Promise<ApplyResult | null> {
      if (!this.executionId || !this.canApply) return null
      this.applying = true
      try {
        return await applyExecution(this.executionId, this.applyTargets)
      } finally {
        this.applying = false
      }
    },

    reset() {
      this.content = null
      this.selected = []
      this.flowId = null
      this.execution = null
      this.executionId = null
      this.running = false
      this.error = ''
    },
  },
})

export type ExecutionNodeView = ExecutionNodeDetail
