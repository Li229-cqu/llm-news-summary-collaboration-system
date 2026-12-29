<!-- 智审生成页左侧：子任务选择（流程模板 + 勾选节点 + 开始处理） -->
<script setup lang="ts">
import { computed } from 'vue'
import { ElMessage } from 'element-plus'

import { useAIDraftStore } from '@/stores/aiDraft'
import { useContentPipelineStore } from '@/stores/contentPipeline'

const pipeline = useContentPipelineStore()
const aiDraft = useAIDraftStore()

const summarizeSelected = computed(
  () => pipeline.selected.includes('summarize') || pipeline.planKeys.includes('summarize'),
)

const statusText = computed(() => {
  if (pipeline.running) return '执行中'
  if (!pipeline.execution) return ''
  if (pipeline.execution.status === 'completed') return '已完成'
  if (pipeline.execution.status === 'failed') return '部分未完成'
  return ''
})

const runLabel = computed(
  () => `开始处理（${pipeline.flowId ? pipeline.selected.length : pipeline.planKeys.length} 个节点）`,
)

async function handleRun() {
  if (!pipeline.content) {
    ElMessage.warning('请从新闻 / 论文 / 小说详情页点击「AI 处理」进入')
    return
  }
  // 侧栏的生成参数只在本次执行里覆盖「标题摘要生成」节点的默认配置
  await pipeline.run({ ...aiDraft.params })
}
</script>

<template>
  <div class="tp">
    <div class="tp__title">处理任务</div>

    <div v-if="!pipeline.content" class="tp__empty">
      从新闻、论文或小说详情页点击「AI 处理」，这里会出现可勾选的子任务。
    </div>

    <template v-else>
      <div class="tp__content">
        <span class="tp__content-label">当前内容</span>
        <span class="tp__content-title" :title="pipeline.content.title">{{ pipeline.content.title }}</span>
      </div>

      <div v-if="pipeline.flows.length" class="tp__flows">
        <button
          v-for="flow in pipeline.flows"
          :key="flow.id"
          type="button"
          class="tp__flow"
          :class="{ 'is-active': pipeline.flowId === flow.id }"
          :disabled="pipeline.running"
          @click="pipeline.useFlow(flow)"
        >
          {{ flow.name }}
        </button>
      </div>

      <div class="tp__groups">
        <div v-for="group in pipeline.groupedNodes" :key="group.category" class="tp__group">
          <div class="tp__group-label">{{ group.label }}</div>
          <label
            v-for="node in group.items"
            :key="node.node_key"
            class="tp__node"
            :class="{ 'is-checked': pipeline.selected.includes(node.node_key) }"
          >
            <el-checkbox
              :model-value="pipeline.selected.includes(node.node_key)"
              :disabled="pipeline.running"
              @change="pipeline.toggleNode(node.node_key)"
            />
            <span class="tp__node-name">{{ node.name }}</span>
          </label>
        </div>
      </div>

      <div v-if="pipeline.autoAdded.length" class="tp__auto">
        自动补前置：{{ pipeline.autoAdded.map((key: string) => pipeline.nodeLabel(key)).join('、') }}
      </div>

      <div v-if="!summarizeSelected" class="tp__note">
        未勾选「标题摘要生成」，下方生成参数本次不生效
      </div>

      <div class="tp__run">
        <el-button
          type="primary"
          class="tp__run-btn"
          :loading="pipeline.running"
          :disabled="!pipeline.selected.length"
          @click="handleRun"
        >
          {{ runLabel }}
        </el-button>
        <span v-if="statusText" class="tp__status" :class="`is-${pipeline.execution?.status}`">
          {{ statusText }}
        </span>
      </div>
      <p v-if="pipeline.error" class="tp__error">{{ pipeline.error }}</p>
    </template>
  </div>
</template>

<style scoped>
.tp {
  display: flex;
  flex-direction: column;
  padding-bottom: 14px;
}

/* 与下方「生成参数」块统一：同为细号灰标题 */
.tp__title {
  padding: 16px 20px 10px;
  font-size: 13px;
  font-weight: 600;
  letter-spacing: 0.4px;
  color: var(--color-text-secondary);
}

.tp__empty {
  padding: 4px 20px 12px;
  font-size: 13px;
  line-height: 1.75;
  color: var(--color-text-secondary);
}

.tp__content {
  display: flex;
  flex-direction: column;
  gap: 5px;
  margin: 0 16px 12px;
  padding: 11px 13px;
  border-radius: 9px;
  background: var(--color-bg-hover);
}

.tp__content-label {
  font-size: 12px;
  color: var(--color-text-muted);
}

.tp__content-title {
  font-size: 14px;
  font-weight: 500;
  line-height: 1.55;
  color: var(--color-text-primary);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  word-break: break-word;
}

.tp__flows {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  padding: 0 16px 12px;
}

.tp__flow {
  border: 1px solid var(--color-border);
  background: transparent;
  border-radius: 999px;
  padding: 5px 12px;
  font-size: 12.5px;
  line-height: 1.2;
  color: var(--color-text-secondary);
  cursor: pointer;
  transition: all 0.15s;
}

.tp__flow:hover {
  border-color: var(--color-primary-light);
  color: var(--color-primary);
}

.tp__flow.is-active {
  border-color: var(--color-primary);
  color: var(--color-primary);
  background: var(--color-primary-faint, #fdf1f0);
}

/* 分组标题压成小节标签，节点行放大到 14px */
.tp__groups {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 0 16px 4px;
}

.tp__group {
  padding-top: 6px;
}

.tp__group-label {
  font-size: 12px;
  letter-spacing: 0.3px;
  color: var(--color-text-muted);
  padding-left: 5px;
  margin-bottom: 4px;
}

.tp__node {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 3px 5px;
  border-radius: 7px;
  cursor: pointer;
  transition: background 0.15s;
}

.tp__node:hover {
  background: var(--color-bg-hover);
}

.tp__node.is-checked {
  background: var(--color-bg-hover);
}

.tp__node-name {
  font-size: 14px;
  line-height: 1.6;
  color: var(--color-text-primary);
}

.tp__auto {
  padding: 4px 20px 6px;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--color-primary);
}

.tp__note {
  padding: 4px 20px 6px;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--color-text-secondary);
}

.tp__run {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 16px 0;
}

.tp__run-btn {
  flex: 1;
  font-size: 14px;
}

.tp__status {
  font-size: 13px;
  color: var(--color-text-secondary);
}

.tp__status.is-completed {
  color: #1f9d55;
}

.tp__status.is-failed {
  color: #d64545;
}

.tp__error {
  margin: 8px 20px 0;
  font-size: 12.5px;
  line-height: 1.7;
  color: #d64545;
}
</style>
