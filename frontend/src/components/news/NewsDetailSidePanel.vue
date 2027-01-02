<template>
  <aside class="news-detail-side-panel">
    <el-card class="news-detail-side-panel__card" shadow="never">
      <RelatedNewsList title="推荐阅读" :list="recommendedNews" />
    </el-card>
  </aside>
</template>

<script setup lang="ts">
import RelatedNewsList, { type RelatedNewsItem } from './RelatedNewsList.vue'

defineProps<{
  recommendedNews: RelatedNewsItem[]
}>()
</script>

<style scoped>
.news-detail-side-panel {
  display: grid;
  gap: 16px;
}

.news-detail-side-panel__card {
  border-color: var(--color-border);
  border-radius: var(--border-radius-card);
}

.news-detail-side-panel__card :deep(.el-card__body) {
  display: grid;
  gap: 14px;
}
</style>
