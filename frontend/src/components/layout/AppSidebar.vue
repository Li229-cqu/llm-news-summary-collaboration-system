<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'
import { getNewsCategories, type NewsCategory } from '@/api/news'
import {
  getSubscriptions,
  updateSubscriptions,
  type SubscriptionCategory,
} from '@/api/profile'
import { useUserStore } from '@/stores/user'
import { displayCategoryName } from '@/utils/displayText'
import {
  NOVEL_GENRE_LABELS,
  NOVEL_GENRE_OPTIONS,
  PAPER_LANGUAGE_LABELS,
  PAPER_LANGUAGE_OPTIONS,
  normalizeNovelGenre,
  normalizePaperLanguage,
  type NovelGenre,
  type PaperLanguageKey,
} from '@/utils/contentTaxonomy'

interface SidebarCategory {
  id: string
  name: string
  code: string
}

/** 三个一级栏目 */
type GroupKey = 'news' | 'paper' | 'novel'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()

const categories = ref<SidebarCategory[]>([
  { id: '', name: '推荐', code: 'recommend' },
])
const loadingCategories = ref(false)

/** 当前展开的栏目；空串表示全部收起（首页默认态，只露出三个一级栏目） */
const openGroup = ref<GroupKey | ''>('')

const subscriptionExpanded = ref(false)
const loadingSubscriptions = ref(false)
const savingSubscriptions = ref(false)
const subscriptionCategories = ref<SubscriptionCategory[]>([])
const selectedSubscriptionIds = ref<number[]>([])

const activeCategory = computed(() => String(route.query.category_id ?? ''))
const activeFeed = computed(() => String(route.query.feed ?? '').trim())
const isSubscriptionActive = computed(() => route.query.tab === 'subscription')
const activePaperLanguage = computed<PaperLanguageKey>(
  () => normalizePaperLanguage(route.query.paper_lang),
)
const activeNovelGenre = computed<NovelGenre>(() => normalizeNovelGenre(route.query.novel_genre))

/** 选中的一级栏目：新闻组在无 feed 时才算当前 */
const isNewsActive = computed(() => !activeFeed.value)

/** 收起态右侧的小标签：当前选中的二级项 */
const newsTag = computed(() => {
  if (!isNewsActive.value) return ''
  if (isSubscriptionActive.value) return '我的订阅'
  const current = categories.value.find((item) => item.id === activeCategory.value)
  return current?.name ?? '推荐'
})
const paperTag = computed(() => (
  activeFeed.value === 'paper' ? PAPER_LANGUAGE_LABELS[activePaperLanguage.value] : ''
))
const novelTag = computed(() => (
  activeFeed.value === 'novel' ? NOVEL_GENRE_LABELS[activeNovelGenre.value] : ''
))

function normalizeCategory(category: NewsCategory): SidebarCategory {
  if (category.code === 'recommend') {
    return {
      id: '',
      name: category.name || '推荐',
      code: category.code,
    }
  }

  return {
    id: String(category.id),
    name: displayCategoryName(category.name),
    code: category.code,
  }
}

/** 根据路由判断「当前所在栏目」，用于自动展开 */
function groupFromRoute(): GroupKey | '' {
  if (activeFeed.value === 'paper') return 'paper'
  if (activeFeed.value === 'novel') return 'novel'
  if (activeCategory.value || isSubscriptionActive.value) return 'news'
  return ''
}

async function loadCategories() {
  loadingCategories.value = true
  try {
    const data = await getNewsCategories()
    // 小说已独立为单独入口，不再出现在新闻分类里
    const enabledCategories = data
      .filter((item) => item.status === 1 && item.code !== 'novel')
      .sort((a, b) => a.sort - b.sort || a.id - b.id)
      .map(normalizeCategory)

    categories.value = enabledCategories.length
      ? enabledCategories
      : [{ id: '', name: '推荐', code: 'recommend' }]
  } catch {
    categories.value = [
      { id: '', name: '推荐', code: 'recommend' },
      { id: '2', name: '时政', code: 'politics' },
      { id: '3', name: '社会', code: 'society' },
      { id: '4', name: '财经', code: 'finance' },
      { id: '5', name: '科技', code: 'technology' },
      { id: '6', name: '体育', code: 'sports' },
      { id: '7', name: '文娱', code: 'entertainment' },
      { id: '8', name: '国际', code: 'world' },
    ]
  } finally {
    loadingCategories.value = false
  }
}

/** 只展开/收起，不跳转 —— 让「看看有什么分类」和「进入栏目」互不干扰 */
function toggleGroup(group: GroupKey) {
  openGroup.value = openGroup.value === group ? '' : group
}

/** 一级标题：进入该栏目的默认子项（论文=中文，小说=古典），同时展开 */
function openNews() {
  openGroup.value = 'news'
  selectCategory('')
}

function openPaper() {
  openGroup.value = 'paper'
  router.push({ path: '/home', query: { feed: 'paper', paper_lang: 'zh' } })
}

function openNovel() {
  openGroup.value = 'novel'
  router.push({ path: '/home', query: { feed: 'novel', novel_genre: 'classical' } })
}

function selectCategory(categoryId: string) {
  const nextQuery = { ...route.query }
  delete nextQuery.keyword
  delete nextQuery.tab
  delete nextQuery.feed
  delete nextQuery.subscription_updated
  delete nextQuery.paper_lang
  delete nextQuery.novel_genre
  delete nextQuery.novel_book

  if (categoryId) {
    nextQuery.category_id = categoryId
  } else {
    delete nextQuery.category_id
  }

  openGroup.value = 'news'
  router.push({
    path: '/home',
    query: nextQuery,
  })
}

function selectPaperLanguage(language: PaperLanguageKey) {
  openGroup.value = 'paper'
  router.push({ path: '/home', query: { feed: 'paper', paper_lang: language } })
}

function selectNovelGenre(genre: NovelGenre) {
  openGroup.value = 'novel'
  router.push({ path: '/home', query: { feed: 'novel', novel_genre: genre } })
}

function selectSubscriptionTab() {
  const nextQuery = { ...route.query }
  delete nextQuery.keyword
  delete nextQuery.category_id
  delete nextQuery.feed
  delete nextQuery.subscription_updated
  delete nextQuery.paper_lang
  delete nextQuery.novel_genre
  delete nextQuery.novel_book
  nextQuery.tab = 'subscription'

  openGroup.value = 'news'
  router.push({
    path: '/home',
    query: nextQuery,
  })
}

function ensureLogin() {
  if (userStore.isLoggedIn) {
    return true
  }

  ElMessage.warning('请先登录后再使用订阅管理')
  router.push({
    path: '/login',
    query: { redirect: route.fullPath },
  })
  return false
}

async function loadSubscriptionOptions() {
  loadingSubscriptions.value = true
  try {
    const data = await getSubscriptions()
    subscriptionCategories.value = data.categories
    selectedSubscriptionIds.value = [...data.subscribed_category_ids]
  } catch {
    ElMessage.error('订阅信息加载失败，请稍后重试')
  } finally {
    loadingSubscriptions.value = false
  }
}

async function handleSubscriptionClick() {
  selectSubscriptionTab()

  if (!ensureLogin()) {
    subscriptionExpanded.value = false
    return
  }

  subscriptionExpanded.value = !subscriptionExpanded.value
  if (subscriptionExpanded.value && !subscriptionCategories.value.length) {
    await loadSubscriptionOptions()
  }
}

async function saveSubscriptions() {
  savingSubscriptions.value = true
  try {
    const data = await updateSubscriptions(selectedSubscriptionIds.value)
    subscriptionCategories.value = data.categories
    selectedSubscriptionIds.value = [...data.subscribed_category_ids]
    ElMessage.success('订阅已更新')
    if (isSubscriptionActive.value) {
      router.replace({
        path: '/home',
        query: {
          ...route.query,
          tab: 'subscription',
          subscription_updated: String(Date.now()),
        },
      })
    }
  } catch {
    ElMessage.error('订阅更新失败，请稍后重试')
  } finally {
    savingSubscriptions.value = false
  }
}

/** 进入某个具体分类/栏目时，自动展开对应分组；停留在首页则保持用户手动状态 */
watch(
  () => route.fullPath,
  () => {
    const next = groupFromRoute()
    if (next) {
      openGroup.value = next
    }
  },
)

onMounted(() => {
  openGroup.value = groupFromRoute()
  loadCategories()
})
</script>

<template>
  <aside class="app-sidebar">
    <div class="app-sidebar__title">内容浏览</div>

    <nav class="sidebar-groups">
      <!-- ===== 新闻 ===== -->
      <section class="sidebar-group" :class="{ 'is-open': openGroup === 'news' }">
        <div class="sidebar-group__head">
          <button
            class="sidebar-group__trigger"
            :class="{ 'is-active': isNewsActive }"
            type="button"
            @click="openNews"
          >
            <span class="app-sidebar__dot" aria-hidden="true"></span>
            <span class="sidebar-group__name">新闻</span>
            <span v-if="newsTag" class="sidebar-group__tag">{{ newsTag }}</span>
          </button>
          <button
            class="sidebar-group__toggle"
            type="button"
            :aria-expanded="openGroup === 'news'"
            :aria-label="openGroup === 'news' ? '收起新闻分类' : '展开新闻分类'"
            @click="toggleGroup('news')"
          >
            <svg class="sidebar-group__chevron" viewBox="0 0 12 12" aria-hidden="true">
              <path
                d="M2.5 4.5 6 8l3.5-3.5"
                fill="none"
                stroke="currentColor"
                stroke-width="1.6"
                stroke-linecap="round"
                stroke-linejoin="round"
              />
            </svg>
          </button>
        </div>

        <el-collapse-transition>
          <div v-show="openGroup === 'news'" class="sidebar-group__panel">
            <el-skeleton v-if="loadingCategories" animated :rows="4" class="sidebar-group__loading" />
            <ul v-else class="sidebar-sub-list">
              <li v-for="category in categories" :key="category.code">
                <button
                  class="sidebar-sub-item"
                  :class="{
                    'is-active': isNewsActive
                      && !isSubscriptionActive
                      && category.id === activeCategory,
                  }"
                  type="button"
                  @click="selectCategory(category.id)"
                >
                  <span class="sidebar-sub-item__mark" aria-hidden="true"></span>
                  <span>{{ category.name }}</span>
                </button>
              </li>
              <li>
                <button
                  class="sidebar-sub-item"
                  :class="{ 'is-active': isSubscriptionActive }"
                  type="button"
                  @click="selectSubscriptionTab"
                >
                  <span class="sidebar-sub-item__mark" aria-hidden="true"></span>
                  <span>我的订阅</span>
                </button>
              </li>
            </ul>
          </div>
        </el-collapse-transition>
      </section>

      <!-- ===== 学术论文 ===== -->
      <section class="sidebar-group" :class="{ 'is-open': openGroup === 'paper' }">
        <div class="sidebar-group__head">
          <button
            class="sidebar-group__trigger"
            :class="{ 'is-active': activeFeed === 'paper' }"
            type="button"
            @click="openPaper"
          >
            <span class="app-sidebar__dot" aria-hidden="true"></span>
            <span class="sidebar-group__name">学术论文</span>
            <span v-if="paperTag" class="sidebar-group__tag">{{ paperTag }}</span>
          </button>
          <button
            class="sidebar-group__toggle"
            type="button"
            :aria-expanded="openGroup === 'paper'"
            :aria-label="openGroup === 'paper' ? '收起论文分类' : '展开论文分类'"
            @click="toggleGroup('paper')"
          >
            <svg class="sidebar-group__chevron" viewBox="0 0 12 12" aria-hidden="true">
              <path
                d="M2.5 4.5 6 8l3.5-3.5"
                fill="none"
                stroke="currentColor"
                stroke-width="1.6"
                stroke-linecap="round"
                stroke-linejoin="round"
              />
            </svg>
          </button>
        </div>

        <el-collapse-transition>
          <div v-show="openGroup === 'paper'" class="sidebar-group__panel">
            <ul class="sidebar-sub-list">
              <li v-for="option in PAPER_LANGUAGE_OPTIONS" :key="option.value">
                <button
                  class="sidebar-sub-item"
                  :class="{
                    'is-active': activeFeed === 'paper'
                      && activePaperLanguage === option.value,
                  }"
                  type="button"
                  @click="selectPaperLanguage(option.value)"
                >
                  <span class="sidebar-sub-item__mark" aria-hidden="true"></span>
                  <span>{{ option.label }}</span>
                </button>
              </li>
            </ul>
          </div>
        </el-collapse-transition>
      </section>

      <!-- ===== 小说 ===== -->
      <section class="sidebar-group" :class="{ 'is-open': openGroup === 'novel' }">
        <div class="sidebar-group__head">
          <button
            class="sidebar-group__trigger"
            :class="{ 'is-active': activeFeed === 'novel' }"
            type="button"
            @click="openNovel"
          >
            <span class="app-sidebar__dot" aria-hidden="true"></span>
            <span class="sidebar-group__name">小说</span>
            <span v-if="novelTag" class="sidebar-group__tag">{{ novelTag }}</span>
          </button>
          <button
            class="sidebar-group__toggle"
            type="button"
            :aria-expanded="openGroup === 'novel'"
            :aria-label="openGroup === 'novel' ? '收起小说分类' : '展开小说分类'"
            @click="toggleGroup('novel')"
          >
            <svg class="sidebar-group__chevron" viewBox="0 0 12 12" aria-hidden="true">
              <path
                d="M2.5 4.5 6 8l3.5-3.5"
                fill="none"
                stroke="currentColor"
                stroke-width="1.6"
                stroke-linecap="round"
                stroke-linejoin="round"
              />
            </svg>
          </button>
        </div>

        <el-collapse-transition>
          <div v-show="openGroup === 'novel'" class="sidebar-group__panel">
            <ul class="sidebar-sub-list">
              <li v-for="option in NOVEL_GENRE_OPTIONS" :key="option.value">
                <button
                  class="sidebar-sub-item"
                  :class="{
                    'is-active': activeFeed === 'novel'
                      && activeNovelGenre === option.value,
                  }"
                  type="button"
                  @click="selectNovelGenre(option.value)"
                >
                  <span class="sidebar-sub-item__mark" aria-hidden="true"></span>
                  <span>{{ option.label }}</span>
                </button>
              </li>
            </ul>
          </div>
        </el-collapse-transition>
      </section>
    </nav>

    <div class="app-sidebar__subscription">
      <button
        class="app-sidebar__subscription-trigger"
        :class="{ 'is-active': isSubscriptionActive }"
        type="button"
        @click="handleSubscriptionClick"
      >
        <span class="app-sidebar__dot" aria-hidden="true"></span>
        <span>订阅管理</span>
        <span class="app-sidebar__subscription-action">{{ subscriptionExpanded ? '收起' : '展开' }}</span>
      </button>

      <el-collapse-transition>
        <div v-show="subscriptionExpanded" class="app-sidebar__subscription-panel">
          <el-skeleton v-if="loadingSubscriptions" animated :rows="3" />
          <el-empty
            v-else-if="!subscriptionCategories.length"
            description="暂无可订阅分类"
          />
          <template v-else>
            <div class="subscription-panel__header">
              <p class="subscription-panel__title">选择订阅</p>
              <p class="subscription-panel__desc">勾选你关注的新闻频道，我们将优先为你推荐</p>
            </div>
            <el-checkbox-group v-model="selectedSubscriptionIds" class="subscription-list">
              <el-checkbox
                v-for="category in subscriptionCategories"
                :key="category.id"
                :label="category.id"
              >
                {{ displayCategoryName(category.name) }}
              </el-checkbox>
            </el-checkbox-group>
            <div class="app-sidebar__subscription-footer">
              <button class="sub-btn sub-btn--cancel" type="button" @click.stop="loadSubscriptionOptions">
                重置
              </button>
              <button
                class="sub-btn sub-btn--save"
                type="button"
                :disabled="savingSubscriptions"
                @click.stop="saveSubscriptions"
              >
                <span v-if="savingSubscriptions" class="sub-btn__spinner"></span>
                {{ savingSubscriptions ? '保存中...' : '保存订阅' }}
              </button>
            </div>
          </template>
        </div>
      </el-collapse-transition>
    </div>
  </aside>
</template>

<style scoped>
/* ========================================
   侧边栏容器
   ======================================== */
.app-sidebar {
  width: 100%;
  height: 100%;
  max-height: 100%;
  overflow-y: auto;
  padding: 14px 10px 16px;
  background: var(--color-bg-card);
  border-radius: 16px;
  border: 1px solid var(--color-border);
}

/* ========================================
   标题区
   ======================================== */
.app-sidebar__title {
  padding: 0 12px 6px;
  margin: 0;
  color: var(--color-text-primary);
  font-size: 15px;
  font-weight: 700;
  letter-spacing: .02em;
}

.app-sidebar__title::before {
  content: '';
  display: inline-block;
  width: 3px;
  height: 14px;
  margin-right: 8px;
  border-radius: 2px;
  background: var(--color-primary);
  vertical-align: text-bottom;
}

.app-sidebar__title::after {
  content: '点击箭头展开子栏目';
  display: block;
  margin-top: 4px;
  padding-left: 11px;
  color: var(--color-text-secondary);
  font-size: 12px;
  font-weight: 400;
  letter-spacing: 0;
}

/* ========================================
   一级栏目（手风琴）
   ======================================== */
.sidebar-groups {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin-top: 10px;
}

.sidebar-group__head {
  display: flex;
  align-items: center;
  gap: 2px;
}

.sidebar-group__trigger {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 10px;
  height: 40px;
  padding: 0 4px 0 12px;
  border: 0;
  border-radius: 12px 0 0 12px;
  background: transparent;
  color: var(--color-text-primary);
  font-size: 14px;
  text-align: left;
  cursor: pointer;
  transition:
    background .2s ease,
    color .2s ease,
    box-shadow .2s ease;
}

.sidebar-group__trigger:hover {
  color: var(--color-primary);
  background: color-mix(in srgb, var(--color-primary) 5%, var(--color-bg-card));
}

.sidebar-group__trigger.is-active {
  color: #991b1b;
  background: color-mix(in srgb, var(--color-primary) 10%, var(--color-bg-card));
  font-weight: 600;
  box-shadow: inset 3px 0 0 var(--color-primary);
}

/* 展开中但非当前栏目：给一点轻量提示 */
.sidebar-group.is-open .sidebar-group__trigger:not(.is-active) {
  font-weight: 600;
}

.sidebar-group__name {
  flex-shrink: 0;
}

.sidebar-group__tag {
  margin-left: auto;
  max-width: 84px;
  overflow: hidden;
  color: var(--color-text-secondary);
  font-size: 11px;
  font-weight: 400;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sidebar-group__trigger.is-active .sidebar-group__tag {
  color: color-mix(in srgb, var(--color-primary) 70%, var(--color-text-secondary));
}

/* 展开箭头按钮 */
.sidebar-group__toggle {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  margin-right: 2px;
  border: 0;
  border-radius: 10px;
  background: transparent;
  color: var(--color-text-secondary);
  cursor: pointer;
  transition:
    background .2s ease,
    color .2s ease;
}

.sidebar-group__toggle:hover {
  color: var(--color-primary);
  background: color-mix(in srgb, var(--color-primary) 8%, var(--color-bg-card));
}

.sidebar-group__chevron {
  width: 12px;
  height: 12px;
  transform: rotate(-90deg);
  transition: transform .2s ease;
}

.sidebar-group.is-open .sidebar-group__chevron {
  transform: rotate(0deg);
}

/* ========================================
   二级列表（展开面板）
   ======================================== */
.sidebar-group__panel {
  padding: 2px 0 6px;
}

.sidebar-group__loading {
  padding: 8px 12px 12px;
}

.sidebar-sub-list {
  position: relative;
  list-style: none;
  margin: 0;
  padding: 2px 0 2px 20px;
}

/* 层级引导线 */
.sidebar-sub-list::before {
  content: '';
  position: absolute;
  left: 9px;
  top: 6px;
  bottom: 6px;
  width: 1px;
  background: color-mix(in srgb, var(--color-primary) 14%, var(--color-border));
}

.sidebar-sub-item {
  display: flex;
  align-items: center;
  gap: 9px;
  width: 100%;
  padding: 7px 10px;
  border: 0;
  border-radius: 10px;
  background: transparent;
  color: var(--color-text-primary);
  font-size: 13px;
  text-align: left;
  cursor: pointer;
  transition:
    background .18s ease,
    color .18s ease,
    padding-left .18s ease;
}

.sidebar-sub-item:hover {
  color: var(--color-primary);
  background: color-mix(in srgb, var(--color-primary) 6%, var(--color-bg-card));
  padding-left: 13px;
}

.sidebar-sub-item.is-active {
  color: #991b1b;
  background: color-mix(in srgb, var(--color-primary) 10%, var(--color-bg-card));
  font-weight: 600;
  box-shadow: inset 2px 0 0 var(--color-primary);
  padding-left: 13px;
}

.sidebar-sub-item__mark {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--color-text-secondary);
  opacity: .65;
  flex-shrink: 0;
  transition: background .18s ease, opacity .18s ease, transform .18s ease;
}

.sidebar-sub-item:hover .sidebar-sub-item__mark,
.sidebar-sub-item.is-active .sidebar-sub-item__mark {
  background: var(--color-primary);
  opacity: 1;
  transform: scale(1.25);
}

/* ========================================
   圆点指示器（一级）
   ======================================== */
.app-sidebar__dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--color-text-secondary);
  flex-shrink: 0;
  transition: background .2s ease, transform .2s ease;
}

.sidebar-group__trigger:hover .app-sidebar__dot,
.sidebar-group__trigger.is-active .app-sidebar__dot,
.app-sidebar__subscription-trigger:hover .app-sidebar__dot,
.app-sidebar__subscription-trigger.is-active .app-sidebar__dot {
  background: var(--color-primary);
  transform: scale(1.3);
}

/* ========================================
   订阅区域
   ======================================== */
.app-sidebar__subscription {
  margin-top: 12px;
  padding: 12px 2px 0;
  border-top: 1px solid color-mix(in srgb, var(--color-primary) 8%, var(--color-border));
}

.app-sidebar__subscription-trigger {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  height: 40px;
  padding: 0 12px;
  border: 0;
  border-radius: 12px;
  background: transparent;
  color: var(--color-text-primary);
  font-size: 14px;
  text-align: left;
  cursor: pointer;
  transition:
    background .2s ease,
    color .2s ease,
    padding-left .2s ease;
}

.app-sidebar__subscription-trigger:hover {
  color: var(--color-primary);
  background: color-mix(in srgb, var(--color-primary) 5%, var(--color-bg-card));
  padding-left: 16px;
}

.app-sidebar__subscription-trigger.is-active {
  color: #991b1b;
  background: color-mix(in srgb, var(--color-primary) 10%, var(--color-bg-card));
  font-weight: 600;
  box-shadow: inset 3px 0 0 var(--color-primary);
  padding-left: 16px;
}

.app-sidebar__subscription-action {
  margin-left: auto;
  color: var(--color-text-secondary);
  font-size: 12px;
  transition: color .2s ease;
}

.app-sidebar__subscription-trigger:hover .app-sidebar__subscription-action,
.app-sidebar__subscription-trigger.is-active .app-sidebar__subscription-action {
  color: var(--color-primary);
}

/* ========================================
   订阅展开面板
   ======================================== */
.app-sidebar__subscription-panel {
  margin: 8px 0 0;
  padding: 16px;
  border: 1px solid color-mix(in srgb, var(--color-primary) 18%, var(--color-border));
  border-radius: 16px;
  background: var(--color-bg-card);
}

.subscription-panel__header {
  margin-bottom: 14px;
}

.subscription-panel__title {
  margin: 0;
  color: var(--color-text-primary);
  font-size: 14px;
  font-weight: 700;
}

.subscription-panel__desc {
  margin: 4px 0 0;
  color: var(--color-text-secondary);
  font-size: 12px;
  line-height: 1.5;
}

/* ========================================
   订阅分类 checkbox —— 红白胶囊选项
   ======================================== */
.subscription-list {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
}

.subscription-list :deep(.el-checkbox) {
  height: auto;
  margin-right: 0;
  white-space: normal;
}

.subscription-list :deep(.el-checkbox__label) {
  padding: 6px 14px;
  border: 1px solid var(--color-border);
  border-radius: 999px;
  background: var(--color-bg-card);
  color: var(--color-text-primary);
  font-size: 13px;
  transition:
    background .18s ease,
    border-color .18s ease,
    color .18s ease;
  cursor: pointer;
}

.subscription-list :deep(.el-checkbox__input) {
  display: none;
}

.subscription-list :deep(.el-checkbox:hover .el-checkbox__label) {
  border-color: color-mix(in srgb, var(--color-primary) 35%, var(--color-border));
  background: color-mix(in srgb, var(--color-primary) 5%, var(--color-bg-card));
  color: var(--color-primary);
}

.subscription-list :deep(.el-checkbox.is-checked .el-checkbox__label) {
  border-color: var(--color-primary);
  background: var(--color-primary);
  color: #fff;
  font-weight: 500;
}

/* ========================================
   订阅按钮组
   ======================================== */
.app-sidebar__subscription-footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 16px;
}

.sub-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 16px;
  border: 1px solid transparent;
  border-radius: 10px;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition:
    background .18s ease,
    border-color .18s ease,
    color .18s ease;
}

.sub-btn--cancel {
  border-color: color-mix(in srgb, var(--color-primary) 25%, var(--color-border));
  background: transparent;
  color: var(--color-text-secondary);
}

.sub-btn--cancel:hover {
  border-color: var(--color-primary);
  color: var(--color-primary);
  background: color-mix(in srgb, var(--color-primary) 5%, var(--color-bg-card));
}

.sub-btn--save {
  border-color: var(--color-primary);
  background: var(--color-primary);
  color: #fff;
}

.sub-btn--save:hover:not(:disabled) {
  background: #b91c1c;
  border-color: #b91c1c;
}

.sub-btn--save:disabled {
  opacity: .6;
  cursor: not-allowed;
}

.sub-btn__spinner {
  display: inline-block;
  width: 13px;
  height: 13px;
  border: 2px solid rgba(255,255,255,.3);
  border-top-color: #fff;
  border-radius: 50%;
  animation: sub-spin .7s linear infinite;
}

@keyframes sub-spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

/* 暗色模式适配 */
:root.dark .app-sidebar__subscription-panel {
  border-color: color-mix(in srgb, var(--color-primary) 16%, rgba(255,255,255,.08));
}

:root.dark .subscription-list :deep(.el-checkbox__label) {
  border-color: rgba(255,255,255,.1);
  background: transparent;
}

:root.dark .subscription-list :deep(.el-checkbox:hover .el-checkbox__label) {
  border-color: color-mix(in srgb, var(--color-primary) 40%, rgba(255,255,255,.15));
  background: color-mix(in srgb, var(--color-primary) 10%, transparent);
}

:root.dark .sub-btn--cancel {
  border-color: rgba(255,255,255,.12);
  color: #aeb8c4;
}

:root.dark .sub-btn--cancel:hover {
  border-color: var(--color-primary);
  color: var(--color-primary);
}

:root.dark .sidebar-group__trigger:hover,
:root.dark .sidebar-sub-item:hover {
  background: color-mix(in srgb, var(--color-primary) 8%, rgba(255,255,255,.04));
}

:root.dark .sidebar-group__trigger.is-active,
:root.dark .sidebar-sub-item.is-active {
  background: color-mix(in srgb, var(--color-primary) 12%, rgba(255,255,255,.04));
}

:root.dark .sidebar-group__tag {
  color: var(--color-text-muted);
}

/* 窄屏：侧边栏变横排时压缩留白 */
@media (max-width: 1200px) {
  .app-sidebar {
    padding: 12px;
  }

  .sidebar-groups {
    flex-direction: column;
  }
}
</style>
