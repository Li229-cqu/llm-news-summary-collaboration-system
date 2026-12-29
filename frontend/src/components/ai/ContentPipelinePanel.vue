<!-- 智审生成页主区：编排执行结果（进度、逐节点结果、写回） -->
<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'

import { useContentPipelineStore } from '@/stores/contentPipeline'
import type { ExecutionNodeDetail } from '@/api/flow'

const pipeline = useContentPipelineStore()
const router = useRouter()

const execution = computed(() => pipeline.execution)
const statusText = computed(() => {
  if (pipeline.running) return '执行中'
  if (!execution.value) return ''
  if (execution.value.status === 'completed') return '已完成'
  if (execution.value.status === 'failed') return '部分未完成'
  return '排队中'
})

const progressStatus = computed(() => {
  if (execution.value?.status === 'completed') return 'success'
  if (execution.value?.status === 'failed') return 'exception'
  return undefined
})

const unfinishedNodes = computed(() =>
  (execution.value?.nodes || []).filter((node) => node.status === 'failed'),
)

function nodeStatusText(status: ExecutionNodeDetail['status']) {
  if (status === 'pending') return '等待'
  if (status === 'running') return '执行中'
  if (status === 'completed') return '完成'
  if (status === 'failed') return '未完成'
  return '跳过'
}

function textOf(node: ExecutionNodeDetail, key: string) {
  const value = node.output?.[key]
  return typeof value === 'string' ? value : ''
}

function keywordsOf(node: ExecutionNodeDetail) {
  const value = node.output?.keywords
  return Array.isArray(value) ? value.map((item) => String(item)).filter(Boolean) : []
}

function listOf(node: ExecutionNodeDetail, key: string) {
  const value = node.output?.[key]
  if (!Array.isArray(value)) return [] as string[]
  return value.map((item) => (typeof item === 'string' ? item : JSON.stringify(item)))
}

interface CheckItemView {
  name: string
  status: string
  statusLabel: string
  message: string
}

const CHECK_STATUS_LABELS: Record<string, string> = {
  pass: '通过',
  ok: '通过',
  warn: '注意',
  warning: '注意',
  fail: '不通过',
  error: '不通过',
}

/** 质检明细：ai-service 返回 {name,status,message}，按字段拆开展示 */
function checkItemsOf(node: ExecutionNodeDetail): CheckItemView[] {
  const value = node.output?.check_items
  if (!Array.isArray(value)) return []
  return value
    .map((item) => {
      if (typeof item === 'string') {
        return { name: item, status: '', statusLabel: '', message: '' }
      }
      const record = (item || {}) as Record<string, unknown>
      const status = String(record.status || '').toLowerCase()
      return {
        name: String(record.name || record.item || record.label || ''),
        status,
        statusLabel: CHECK_STATUS_LABELS[status] || '',
        message: String(record.message || record.detail || record.reason || ''),
      }
    })
    .filter((item) => item.name || item.message)
}

interface SuggestionView {
  type: string
  priority: string
  reason: string
  suggested: string
  detail: string
  original: string
}

/** 编辑建议：ai-service 返回 {type,reason,suggested,detail,original,priority} */
function editSuggestionsOf(node: ExecutionNodeDetail): SuggestionView[] {
  const value = node.output?.suggestions
  if (!Array.isArray(value)) return []
  return value
    .map((item) => {
      if (typeof item === 'string') {
        return { type: '', priority: '', reason: item, suggested: '', detail: '', original: '' }
      }
      const record = (item || {}) as Record<string, unknown>
      return {
        type: String(record.type || record.category || ''),
        priority: String(record.priority || ''),
        reason: String(record.reason || record.title || ''),
        suggested: String(record.suggested || record.suggestion || ''),
        detail: String(record.detail || record.description || ''),
        original: String(record.original || ''),
      }
    })
    .filter((item) => item.reason || item.suggested || item.detail)
}

async function handleApply() {
  const result = await pipeline.apply()
  if (result) {
    ElMessage.success(`已更新${result.updated.length ? result.updated.join('、') : '内容'}`)
  }
}

function openSource() {
  if (pipeline.content?.url) router.push(pipeline.content.url)
}

function exitPipeline() {
  pipeline.reset()
  sessionStorage.removeItem('ai_pipeline_content')
  router.replace({ path: '/ai-generate' })
}
</script>

<template>
  <section class="cp">
    <header class="cp__head">
      <div class="cp__head-text">
        <div class="cp__head-label">AI 处理</div>
        <h1 class="cp__head-title">{{ pipeline.content?.title || '未绑定内容' }}</h1>
      </div>
      <div class="cp__head-actions">
        <button v-if="pipeline.content?.url" class="cp__link" type="button" @click="openSource">
          查看原文
        </button>
        <button class="cp__link" type="button" @click="exitPipeline">退出处理</button>
      </div>
    </header>

    <p v-if="!pipeline.content" class="cp__hint">
      从新闻、论文或小说详情页点击「AI 处理」，这里会显示处理进度和结果。
    </p>

    <template v-else>
      <el-empty
        v-if="!execution"
        :description="pipeline.running ? '正在执行，请稍候…' : '左侧勾选子任务后点「开始处理」'"
      />

      <template v-else>
        <div class="cp__progress">
          <el-progress :percentage="execution.progress" :status="progressStatus" />
          <span class="cp__status" :class="`is-${execution.status}`">{{ statusText }}</span>
        </div>

        <el-alert
          v-if="unfinishedNodes.length"
          type="warning"
          :closable="false"
          class="cp__alert"
          :title="`有 ${unfinishedNodes.length} 个节点未完成：${unfinishedNodes.map((node) => node.name).join('、')}`"
          description="各节点原因见下方结果卡片"
        />

        <div class="cp__nodes">
          <article
            v-for="node in execution.nodes"
            :key="node.execution_node_id"
            class="cp__node"
          >
            <div class="cp__node-head">
              <span class="cp__node-name">{{ node.name }}</span>
              <span class="cp__node-meta" :class="`is-${node.status}`">
                {{ nodeStatusText(node.status) }}
                <template v-if="node.response_ms">· {{ node.response_ms }}ms</template>
                <template v-if="node.retry_count">· 重试 {{ node.retry_count }}</template>
              </span>
            </div>

            <p v-if="node.status === 'skipped'" class="cp__node-empty">前置任务未完成，已跳过</p>
            <p v-else-if="node.status === 'failed'" class="cp__node-error">
              {{ node.error_message || '执行失败' }}
            </p>
            <div v-else-if="node.status === 'completed'" class="cp__node-body">
              <template v-if="node.node_key === 'summarize'">
                <p v-if="textOf(node, 'summary_short')" class="cp__summary">
                  {{ textOf(node, 'summary_short') }}
                </p>
                <p v-if="textOf(node, 'summary_long')" class="cp__summary cp__summary--long">
                  {{ textOf(node, 'summary_long') }}
                </p>
                <div v-if="keywordsOf(node).length" class="cp__tags">
                  <span v-for="tag in keywordsOf(node)" :key="tag" class="cp__tag">{{ tag }}</span>
                </div>
              </template>

              <template v-else-if="node.node_key === 'tag_extract'">
                <div v-if="keywordsOf(node).length" class="cp__tags">
                  <span v-for="tag in keywordsOf(node)" :key="tag" class="cp__tag">{{ tag }}</span>
                </div>
                <p v-else class="cp__node-empty">未提取到关键词</p>
              </template>

              <template v-else-if="node.node_key === 'quality_check'">
                <div class="cp__kv">
                  <span>风险等级</span>
                  <b :class="`risk-${String(node.output?.risk_level || 'low')}`">
                    {{ node.output?.risk_label || node.output?.risk_level || '低' }}
                  </b>
                </div>
                <ul v-if="checkItemsOf(node).length" class="cp__checks">
                  <li v-for="(item, i) in checkItemsOf(node)" :key="i" class="cp__check">
                    <span class="cp__check-name">{{ item.name }}</span>
                    <span v-if="item.statusLabel" class="cp__check-status" :class="`is-${item.status}`">
                      {{ item.statusLabel }}
                    </span>
                    <span v-if="item.message" class="cp__check-message">{{ item.message }}</span>
                  </li>
                </ul>
                <ul v-if="listOf(node, 'suggestions').length" class="cp__list cp__list--tips">
                  <li v-for="(item, i) in listOf(node, 'suggestions')" :key="i">{{ item }}</li>
                </ul>
              </template>

              <template v-else-if="node.node_key === 'edit_suggestions'">
                <div class="cp__kv">
                  <span>整体评分</span>
                  <b>{{ node.output?.overall_score ?? '-' }}</b>
                </div>
                <div class="cp__kv">
                  <span>可发布</span>
                  <b>{{ node.output?.ready_to_publish ? '是' : '建议再改' }}</b>
                </div>
                <div v-if="editSuggestionsOf(node).length" class="cp__edits">
                  <div v-for="(item, i) in editSuggestionsOf(node)" :key="i" class="cp__edit">
                    <div class="cp__edit-head">
                      <span v-if="item.type" class="cp__edit-type">{{ item.type }}</span>
                      <span v-if="item.priority" class="cp__edit-priority">优先级 {{ item.priority }}</span>
                    </div>
                    <p v-if="item.reason" class="cp__edit-reason">{{ item.reason }}</p>
                    <p v-if="item.detail" class="cp__edit-line">依据：{{ item.detail }}</p>
                    <p v-if="item.original" class="cp__edit-line">原文：{{ item.original }}</p>
                    <p v-if="item.suggested" class="cp__edit-suggested">建议改为：{{ item.suggested }}</p>
                  </div>
                </div>
                <p v-else class="cp__node-empty">暂无修改建议</p>
              </template>

              <template v-else-if="node.node_key === 'comment_summary'">
                <p v-if="node.output?.empty || !Number(node.output?.comment_count ?? 0)" class="cp__node-empty">
                  该内容暂无评论，暂无内容可总结
                </p>
                <template v-else>
                  <p v-if="textOf(node, 'summary')" class="cp__summary">{{ textOf(node, 'summary') }}</p>
                  <p v-if="textOf(node, 'sentiment')" class="cp__node-empty">
                    情绪：{{ textOf(node, 'sentiment') }}
                  </p>
                  <p v-if="node.output?.comment_count" class="cp__node-empty">
                    参与总结的评论：{{ node.output?.comment_count }} 条
                  </p>
                  <p v-if="textOf(node, 'source')" class="cp__node-empty">
                    来源：{{ textOf(node, 'source') }}
                  </p>
                </template>
              </template>

              <template v-else-if="node.node_key === 'clean_text'">
                <div class="cp__kv">
                  <span>清洗后长度</span>
                  <b>{{ node.output?.length ?? '-' }} 字</b>
                </div>
                <div class="cp__kv">
                  <span>移除字符</span>
                  <b>{{ node.output?.removed_chars ?? '-' }}</b>
                </div>
              </template>

              <pre v-else class="cp__raw">{{ JSON.stringify(node.output, null, 2).slice(0, 1200) }}</pre>
            </div>
          </article>
        </div>

        <footer v-if="pipeline.canApply" class="cp__apply">
          <span class="cp__apply-text">
            写回内容：{{ pipeline.applyTargets.map((key: string) => pipeline.nodeLabel(key)).join('、') }}
          </span>
          <el-button :loading="pipeline.applying" @click="handleApply">应用到内容</el-button>
        </footer>
      </template>
    </template>
  </section>
</template>

<style scoped>
.cp {
  display: flex;
  flex-direction: column;
  gap: 14px;
  background: var(--color-bg-card);
  border: 1px solid var(--color-border);
  border-radius: 12px;
  padding: 18px 22px 20px;
}

.cp__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  border-bottom: 1px solid var(--color-border);
  padding-bottom: 12px;
}

.cp__head-label {
  font-size: 13px;
  color: var(--color-text-secondary);
  margin-bottom: 5px;
}

.cp__head-title {
  margin: 0;
  font-size: 20px;
  line-height: 1.4;
  color: var(--color-text-primary);
}

.cp__head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.cp__link {
  flex-shrink: 0;
  border: 1px solid var(--color-border);
  background: transparent;
  border-radius: 999px;
  padding: 5px 13px;
  font-size: 13.5px;
  color: var(--color-text-secondary);
  cursor: pointer;
}

.cp__hint {
  margin: 0;
  font-size: 14px;
  color: var(--color-text-secondary);
  line-height: 1.8;
}

.cp__progress {
  display: flex;
  align-items: center;
  gap: 12px;
}

.cp__progress :deep(.el-progress) {
  flex: 1;
}

.cp__status {
  font-size: 13px;
  color: var(--color-text-secondary);
  white-space: nowrap;
}

.cp__status.is-completed {
  color: #1f9d55;
}

.cp__status.is-failed {
  color: #d64545;
}

.cp__alert {
  margin-top: -4px;
}

.cp__nodes {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.cp__node {
  border: 1px solid var(--color-border);
  border-radius: 10px;
  padding: 12px 14px;
}

.cp__node-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}

.cp__node-name {
  font-size: 15.5px;
  font-weight: 600;
  color: var(--color-text-primary);
}

.cp__node-meta {
  font-size: 13px;
  color: var(--color-text-secondary);
}

.cp__node-meta.is-completed {
  color: #1f9d55;
}

.cp__node-meta.is-failed {
  color: #d64545;
}

.cp__node-empty {
  margin: 0;
  font-size: 13.5px;
  color: var(--color-text-secondary);
  line-height: 1.7;
}

.cp__node-error {
  margin: 0;
  font-size: 13.5px;
  color: #d64545;
  line-height: 1.7;
}

.cp__node-body {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.cp__summary {
  margin: 0;
  font-size: 15px;
  line-height: 1.9;
  color: var(--color-text-primary);
}

.cp__summary--long {
  font-size: 14.5px;
  color: var(--color-text-secondary);
}

.cp__tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.cp__tag {
  font-size: 13px;
  color: var(--color-primary);
  background: var(--color-primary-faint, #fdf1f0);
  border-radius: 999px;
  padding: 3px 11px;
}

.cp__kv {
  display: flex;
  gap: 8px;
  font-size: 13.5px;
  color: var(--color-text-secondary);
}

.cp__list {
  margin: 0;
  padding-left: 18px;
  font-size: 13.5px;
  line-height: 1.85;
  color: var(--color-text-secondary);
}

.cp__list--tips {
  color: #8a6d3b;
}

.cp__raw {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.6;
  background: var(--color-bg-hover);
  border-radius: 8px;
  padding: 10px;
  overflow: auto;
  color: var(--color-text-secondary);
}

/* 质检明细：每条一行，名称 + 状态 + 说明 */
.cp__checks {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.cp__check {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px;
  font-size: 13.5px;
  line-height: 1.85;
}

.cp__check-name {
  color: var(--color-text-primary);
  font-weight: 500;
}

.cp__check-status {
  font-size: 12.5px;
  border-radius: 999px;
  padding: 1px 8px;
  background: var(--color-bg-hover);
  color: var(--color-text-secondary);
}

.cp__check-status.is-pass,
.cp__check-status.is-ok {
  color: #1f9d55;
  background: rgba(31, 157, 85, 0.1);
}

.cp__check-status.is-warn,
.cp__check-status.is-warning {
  color: #d46b08;
  background: rgba(212, 107, 8, 0.1);
}

.cp__check-status.is-fail,
.cp__check-status.is-error {
  color: #d64545;
  background: rgba(214, 69, 69, 0.1);
}

.cp__check-message {
  color: var(--color-text-secondary);
}

/* 编辑建议：一张一张卡片，不再挤成 JSON 串 */
.cp__edits {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.cp__edit {
  border: 1px solid var(--color-border);
  border-radius: 8px;
  padding: 9px 11px;
  background: var(--color-bg-hover);
}

.cp__edit-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
}

.cp__edit-type {
  font-size: 12.5px;
  color: var(--color-primary);
  background: var(--color-primary-faint, #fdf1f0);
  border-radius: 999px;
  padding: 2px 9px;
}

.cp__edit-priority {
  font-size: 12.5px;
  color: var(--color-text-muted);
}

.cp__edit-reason {
  margin: 0 0 5px;
  font-size: 14px;
  line-height: 1.75;
  color: var(--color-text-primary);
}

.cp__edit-line {
  margin: 0;
  font-size: 13px;
  line-height: 1.75;
  color: var(--color-text-secondary);
}

.cp__edit-suggested {
  margin: 5px 0 0;
  font-size: 14px;
  line-height: 1.75;
  color: #1f9d55;
}

.cp__apply {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  border-top: 1px dashed var(--color-border);
  padding-top: 12px;
}

.cp__apply-text {
  font-size: 13.5px;
  color: var(--color-text-secondary);
}

.risk-low {
  color: #1f9d55;
}

.risk-medium {
  color: #d46b08;
}

.risk-high {
  color: #d64545;
}
</style>
