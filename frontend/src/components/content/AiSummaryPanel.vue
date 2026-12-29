<!-- 内容详情页的 AI 摘要块：长摘要与短摘要分开展示，两者都在时先长后短 -->
<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(defineProps<{
  /** AI 短摘要（约 50 字） */
  summaryShort?: string
  /** AI 长摘要（约 300-500 字） */
  summaryLong?: string
  /** 兜底摘要：长短都没有时才用，默认不展示 */
  fallback?: string
}>(), { summaryShort: '', summaryLong: '', fallback: '' })

const shortText = computed(() => (props.summaryShort || '').trim())
const longText = computed(() => (props.summaryLong || '').trim())
const fallbackText = computed(() => (props.fallback || '').trim())

const blocks = computed(() => {
  const items: { key: string; label: string; text: string; tone: 'long' | 'short' | 'plain' }[] = []
  if (longText.value) items.push({ key: 'long', label: 'AI 长摘要', text: longText.value, tone: 'long' })
  if (shortText.value) items.push({ key: 'short', label: 'AI 短摘要', text: shortText.value, tone: 'short' })
  if (!items.length && fallbackText.value) {
    items.push({ key: 'plain', label: '摘要', text: fallbackText.value, tone: 'plain' })
  }
  return items
})
</script>

<template>
  <div v-if="blocks.length" class="ai-summary">
    <section
      v-for="block in blocks"
      :key="block.key"
      class="ai-summary__block"
      :class="`is-${block.tone}`"
    >
      <header class="ai-summary__head">
        <span class="ai-summary__label">{{ block.label }}</span>
        <span class="ai-summary__count">{{ block.text.length }} 字</span>
      </header>
      <p class="ai-summary__text">{{ block.text }}</p>
    </section>
  </div>
</template>

<style scoped>
.ai-summary {
  display: grid;
  gap: 12px;
  width: 100%;
}

.ai-summary__block {
  border: 1px solid var(--color-border);
  border-left: 3px solid var(--color-primary);
  border-radius: 12px;
  padding: 14px 18px 16px;
  background: var(--color-bg-card);
}

.ai-summary__block.is-short {
  border-left-color: var(--color-primary-light);
  background: var(--color-bg-hover);
}

.ai-summary__block.is-plain {
  border-left-color: var(--color-border);
  background: transparent;
}

.ai-summary__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 8px;
}

.ai-summary__label {
  font-size: 12.5px;
  font-weight: 600;
  letter-spacing: 0.4px;
  color: var(--color-primary);
}

.ai-summary__block.is-plain .ai-summary__label {
  color: var(--color-text-secondary);
}

.ai-summary__count {
  font-size: 11.5px;
  color: var(--color-text-muted);
}

.ai-summary__text {
  margin: 0;
  font-size: 16px;
  line-height: 1.95;
  color: var(--color-text-primary);
  text-align: justify;
  white-space: pre-wrap;
}

.ai-summary__block.is-short .ai-summary__text {
  font-size: 15px;
  line-height: 1.8;
  color: var(--color-text-secondary);
}

:root.dark .ai-summary__text { color: #d1d5db; }

@media (max-width: 768px) {
  .ai-summary__block { padding: 12px 14px 14px; }
  .ai-summary__text { font-size: 15px; line-height: 1.9; }
  .ai-summary__block.is-short .ai-summary__text { font-size: 14px; }
}
</style>
