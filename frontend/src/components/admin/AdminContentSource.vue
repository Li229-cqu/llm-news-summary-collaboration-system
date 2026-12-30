<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Refresh, VideoPlay } from '@element-plus/icons-vue'
import {
  crawlAdminContentSource,
  getAdminContentSources,
  updateAdminContentSourceStatus,
  type AdminContentSourceItem,
} from '@/api/admin'

const loading = ref(false)
const crawlingId = ref<number | null>(null)
const items = ref<AdminContentSourceItem[]>([])

const STATUS_LABELS: Record<string, string> = {
  running: '抓取中',
  success: '成功',
  partial: '部分成功',
  failed: '失败',
}

const STATUS_TAG_TYPES: Record<string, 'info' | 'success' | 'warning' | 'danger'> = {
  running: 'info',
  success: 'success',
  partial: 'warning',
  failed: 'danger',
}

const POLL_INTERVAL_MS = 3000
const POLL_MAX_TIMES = 100

function sleep(ms: number) {
  return new Promise(resolve => setTimeout(resolve, ms))
}

async function loadSources() {
  loading.value = true
  try {
    const data = await getAdminContentSources()
    items.value = data.items
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '内容源列表加载失败')
  } finally {
    loading.value = false
  }
}

async function toggleSource(row: AdminContentSourceItem, enabled: boolean) {
  try {
    await updateAdminContentSourceStatus(row.id, enabled)
    row.enabled = enabled
    ElMessage.success(enabled ? '已启用' : '已停用')
  } catch (error) {
    row.enabled = !enabled
    ElMessage.error(error instanceof Error ? error.message : '状态更新失败')
  }
}

async function crawlNow(row: AdminContentSourceItem) {
  crawlingId.value = row.id
  try {
    await crawlAdminContentSource(row.id)
    row.last_crawl_status = 'running'
    ElMessage.info(`已开始抓取「${row.name}」，完成后会自动刷新`)

    for (let index = 0; index < POLL_MAX_TIMES; index += 1) {
      await sleep(POLL_INTERVAL_MS)
      const data = await getAdminContentSources()
      items.value = data.items
      const current = items.value.find(item => item.id === row.id)
      if (current && current.last_crawl_status !== 'running') {
        const label = STATUS_LABELS[current.last_crawl_status] || current.last_crawl_status || '未知'
        if (current.last_crawl_status === 'success') {
          ElMessage.success(`「${current.name}」抓取完成：${label}`)
        } else {
          ElMessage.warning(`「${current.name}」抓取结束：${label}${current.last_error ? `（${current.last_error}）` : ''}`)
        }
        break
      }
    }
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '抓取失败')
    await loadSources()
  } finally {
    crawlingId.value = null
  }
}

onMounted(loadSources)
</script>

<template>
  <el-card class="source-panel" shadow="never">
    <div class="panel-header">
      <div>
        <h2>内容源</h2>
        <p>读取 content_source 配置。新增源 = 在 scripts/crawlers 下按 base.py 约定注册适配器。</p>
      </div>
      <el-button :icon="Refresh" :loading="loading" @click="loadSources">刷新</el-button>
    </div>

    <el-table v-loading="loading" :data="items" class="source-table" row-key="id">
      <el-table-column prop="name" label="名称" min-width="200" />
      <el-table-column prop="source_type" label="类型" width="100" />
      <el-table-column prop="adapter_key" label="适配器" min-width="200">
        <template #default="{ row }">
          <span>{{ row.adapter_key }}</span>
          <el-tag v-if="!row.adapter_ready" size="small" type="info" class="adapter-tag">未实现</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="启用" width="90">
        <template #default="{ row }">
          <el-switch
            :model-value="row.enabled"
            @update:model-value="(value: boolean) => toggleSource(row, value)"
          />
        </template>
      </el-table-column>
      <el-table-column prop="last_crawl_at" label="最近抓取" width="180">
        <template #default="{ row }">{{ row.last_crawl_at || '—' }}</template>
      </el-table-column>
      <el-table-column label="最近结果" width="150">
        <template #default="{ row }">
          <el-tooltip :content="row.last_error" :disabled="!row.last_error" placement="top">
            <el-tag
              v-if="row.last_crawl_status"
              size="small"
              :type="STATUS_TAG_TYPES[row.last_crawl_status] || 'info'"
            >
              {{ STATUS_LABELS[row.last_crawl_status] || row.last_crawl_status }}
            </el-tag>
            <span v-else>—</span>
          </el-tooltip>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="130" fixed="right">
        <template #default="{ row }">
          <el-button
            size="small"
            type="primary"
            :icon="VideoPlay"
            :disabled="!row.adapter_ready || row.last_crawl_status === 'running'"
            :loading="crawlingId === row.id"
            @click="crawlNow(row)"
          >
            立即抓取
          </el-button>
        </template>
      </el-table-column>
    </el-table>
  </el-card>
</template>

<style scoped>
.source-panel {
  border-radius: 16px;
}

.panel-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  margin-bottom: 16px;
}

.panel-header h2 {
  margin: 0 0 6px;
}

.panel-header p {
  margin: 0;
  color: var(--color-text-secondary);
  font-size: 13px;
}

.adapter-tag {
  margin-left: 8px;
}
</style>
