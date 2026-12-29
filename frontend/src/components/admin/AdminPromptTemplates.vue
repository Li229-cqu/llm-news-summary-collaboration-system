<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import PaginationBar from '@/components/common/PaginationBar.vue'
import {
  createPromptTemplate,
  getPromptTemplateList,
  getPromptTemplateOptions,
  setPromptTemplateDefault,
  setPromptTemplateStatus,
  updatePromptTemplate,
  type PromptTemplateItem,
  type PromptTemplateOption,
  type PromptTemplatePayload,
} from '@/api/admin'

const emit = defineEmits<{ changed: [] }>()

const loading = ref(false)
const options = ref<PromptTemplateOption[]>([])
const list = ref<PromptTemplateItem[]>([])
const total = ref(0)

const query = reactive({ function_type: '', keyword: '', status: null as number | null, page: 1, page_size: 10 })

const CONTENT_TYPE_OPTIONS = [
  { value: 'general', label: '通用' },
  { value: 'news', label: '新闻' },
  { value: 'paper', label: '论文' },
  { value: 'post', label: '帖子' },
]

const dialogVisible = ref(false)
const editingId = ref<number | null>(null)
const submitting = ref(false)
const form = reactive({
  name: '',
  function_type: '',
  content_type: 'general',
  prompt_content: '',
  variables_text: '',
  version: 'v1',
  status: 1,
  is_default: 0,
  remark: '',
})

const functionTypeLabel = computed(() => (value: string) => {
  const hit = options.value.find((o) => o.value === value)
  return hit ? hit.label : value
})

const contentLabel = computed(() => (value: string) => {
  const hit = CONTENT_TYPE_OPTIONS.find((o) => o.value === value)
  return hit ? hit.label : value
})

async function loadOptions() {
  try {
    const res = await getPromptTemplateOptions()
    options.value = res.function_types || []
  } catch (error) {
    options.value = []
    ElMessage.error(error instanceof Error ? error.message : '任务类型加载失败')
  }
}

async function loadList() {
  loading.value = true
  try {
    const res = await getPromptTemplateList({ ...query })
    list.value = res.items || []
    total.value = res.total || 0
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '模板列表加载失败')
  } finally {
    loading.value = false
  }
}

function resetQuery() {
  Object.assign(query, { function_type: '', keyword: '', status: null, page: 1 })
  void loadList()
}

function resetForm() {
  Object.assign(form, {
    name: '',
    function_type: '',
    content_type: 'general',
    prompt_content: '',
    variables_text: '',
    version: 'v1',
    status: 1,
    is_default: 0,
    remark: '',
  })
  editingId.value = null
}

function openCreate() {
  resetForm()
  dialogVisible.value = true
}

function openEdit(row: PromptTemplateItem) {
  editingId.value = row.id
  Object.assign(form, {
    name: row.name,
    function_type: row.function_type,
    content_type: row.content_type || 'general',
    prompt_content: row.prompt_content,
    variables_text: (row.variables_json || []).join(', '),
    version: row.version || 'v1',
    status: row.status,
    is_default: row.is_default,
    remark: row.remark || '',
  })
  dialogVisible.value = true
}

function buildPayload(): PromptTemplatePayload {
  const variables = form.variables_text
    .split(/[,，]/)
    .map((v) => v.trim())
    .filter(Boolean)
  return {
    name: form.name.trim(),
    function_type: form.function_type,
    content_type: form.content_type,
    prompt_content: form.prompt_content,
    variables_json: variables,
    version: form.version.trim() || 'v1',
    status: form.status,
    is_default: form.is_default,
    remark: form.remark.trim(),
  }
}

async function submitForm() {
  if (!form.name.trim()) {
    ElMessage.warning('请填写模板名称')
    return
  }
  if (!form.function_type) {
    ElMessage.warning('请选择处理任务类型')
    return
  }
  if (!form.prompt_content.trim()) {
    ElMessage.warning('请填写提示词模板内容')
    return
  }
  submitting.value = true
  try {
    const payload = buildPayload()
    if (editingId.value == null) {
      await createPromptTemplate(payload)
      ElMessage.success('模板已创建')
    } else {
      await updatePromptTemplate(editingId.value, payload)
      ElMessage.success('模板已保存')
    }
    dialogVisible.value = false
    await loadList()
    emit('changed')
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '保存失败')
  } finally {
    submitting.value = false
  }
}

async function toggleStatus(row: PromptTemplateItem) {
  const next = row.status === 1 ? 0 : 1
  const action = next === 1 ? '启用' : '停用'
  await ElMessageBox.confirm(`确认${action}模板「${row.name}」？`, '操作确认', { type: 'warning' })
  await setPromptTemplateStatus(row.id, next)
  ElMessage.success(`${action}成功`)
  await loadList()
  emit('changed')
}

async function markDefault(row: PromptTemplateItem) {
  await ElMessageBox.confirm(`确认将「${row.name}」设为该任务的默认模板？`, '操作确认', { type: 'warning' })
  await setPromptTemplateDefault(row.id)
  ElMessage.success('已设为默认模板')
  await loadList()
  emit('changed')
}

onMounted(async () => {
  await Promise.allSettled([loadOptions(), loadList()])
})
</script>

<template>
  <section class="admin-prompt-templates">
    <el-card shadow="never" class="module-card">
      <div class="panel-header">
        <div>
          <h3>提示词模板配置</h3>
          <p>按「内容类型 + 处理任务」维护 AI 提示词模板，后台编辑即可调整 AI 处理策略，无需修改代码。</p>
        </div>
        <el-button type="primary" @click="openCreate">新建模板</el-button>
      </div>

      <div class="filter-row">
        <el-select v-model="query.function_type" placeholder="处理任务" clearable>
          <el-option v-for="item in options" :key="item.value" :label="item.label" :value="item.value" />
        </el-select>
        <el-input v-model="query.keyword" placeholder="模板名称 / 备注" clearable />
        <el-select v-model="query.status" placeholder="状态" clearable>
          <el-option label="启用" :value="1" />
          <el-option label="停用" :value="0" />
        </el-select>
        <el-button type="primary" @click="query.page = 1; loadList()">查询</el-button>
        <el-button @click="resetQuery">重置</el-button>
      </div>

      <el-table v-loading="loading" :data="list" border empty-text="暂无提示词模板">
        <el-table-column prop="name" label="模板名称" min-width="180" show-overflow-tooltip />
        <el-table-column label="处理任务" width="130">
          <template #default="scope">{{ functionTypeLabel(scope.row.function_type) }}</template>
        </el-table-column>
        <el-table-column label="内容类型" width="100">
          <template #default="scope">{{ contentLabel(scope.row.content_type) }}</template>
        </el-table-column>
        <el-table-column label="变量" width="90">
          <template #default="scope">{{ (scope.row.variables_json || []).length }}</template>
        </el-table-column>
        <el-table-column prop="version" label="版本" width="90" />
        <el-table-column label="状态" width="90">
          <template #default="scope">
            <el-tag :type="scope.row.status === 1 ? 'success' : 'info'" size="small">
              {{ scope.row.status === 1 ? '启用' : '停用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="默认" width="80">
          <template #default="scope">
            <el-tag v-if="scope.row.is_default === 1" type="primary" size="small">默认</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="updated_at" label="更新时间" width="170" />
        <el-table-column label="操作" width="260" fixed="right">
          <template #default="scope">
            <el-button size="small" text type="primary" @click="openEdit(scope.row)">编辑</el-button>
            <el-button size="small" text :type="scope.row.status === 1 ? 'warning' : 'success'" @click="toggleStatus(scope.row)">
              {{ scope.row.status === 1 ? '停用' : '启用' }}
            </el-button>
            <el-button
              size="small"
              text
              type="primary"
              :disabled="scope.row.is_default === 1"
              @click="markDefault(scope.row)"
            >
              设默认
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <PaginationBar
        :current-page="query.page"
        :total-pages="Math.ceil(total / query.page_size)"
        @change="(p: number) => { query.page = p; loadList(); }"
      />
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editingId == null ? '新建提示词模板' : '编辑提示词模板'" width="720px" top="6vh">
      <el-form label-width="100px">
        <el-form-item label="模板名称">
          <el-input v-model="form.name" placeholder="例如：标题生成默认模板" />
        </el-form-item>
        <el-form-item label="处理任务">
          <el-select v-model="form.function_type" placeholder="选择任务类型" style="width: 100%">
            <el-option v-for="item in options" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="内容类型">
          <el-select v-model="form.content_type" style="width: 100%">
            <el-option v-for="item in CONTENT_TYPE_OPTIONS" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="模板变量">
          <el-input v-model="form.variables_text" placeholder="逗号分隔，如：text, title_count, keywords" />
        </el-form-item>
        <el-form-item label="版本号">
          <el-input v-model="form.version" placeholder="v1" />
        </el-form-item>
        <el-form-item label="提示词内容">
          <el-input
            v-model="form.prompt_content"
            type="textarea"
            :rows="14"
            placeholder="使用 {变量名} 占位；用 ---USER--- 分隔系统提示词与用户消息。"
          />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.remark" placeholder="可选" />
        </el-form-item>
        <el-form-item label="状态">
          <el-radio-group v-model="form.status">
            <el-radio :value="1">启用</el-radio>
            <el-radio :value="0">停用</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="设为默认">
          <el-switch v-model="form.is_default" :active-value="1" :inactive-value="0" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitForm">保存</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.admin-prompt-templates { width: 100%; }
.module-card { border-radius: 18px; }
.panel-header { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; margin-bottom: 16px; }
.panel-header h3 { margin: 0 0 6px; color: var(--color-text-primary); }
.panel-header p { margin: 0; color: var(--color-text-secondary); }
.filter-row { display: flex; flex-wrap: wrap; gap: 10px; margin: 16px 0; }
.filter-row .el-input { width: 240px; }
.filter-row .el-select { width: 150px; }
@media (max-width: 720px) {
  .filter-row .el-input,
  .filter-row .el-select { width: 100%; }
}
</style>
