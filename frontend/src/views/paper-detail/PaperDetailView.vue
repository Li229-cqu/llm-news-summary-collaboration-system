<template>
  <main class="paper-detail-page">
    <el-skeleton v-if="loading" animated :rows="12" />

    <el-alert v-else-if="error" :title="error" type="error" show-icon>
      <template #default>
        <div class="paper-detail-page__error-actions">
          <button class="back-btn" type="button" @click="goBack">
            <span class="back-btn__arrow">←</span>
            <span>返回论文列表</span>
          </button>
        </div>
      </template>
    </el-alert>

    <el-empty v-else-if="!paper" description="论文不存在">
      <button class="back-btn" type="button" @click="goBack">
        <span class="back-btn__arrow">←</span>
        <span>返回论文列表</span>
      </button>
    </el-empty>

    <div v-else class="paper-detail-layout">
      <section class="paper-detail-main">
        <el-card class="paper-detail-card" shadow="never">
          <div class="paper-detail-card__header">
            <button class="back-btn" type="button" @click="goBack">
              <span class="back-btn__arrow">←</span>
              <span>返回论文列表</span>
            </button>
            <div class="paper-detail-card__header-actions">
              <ShareButton target-selector=".paper-detail-main" :title="paper.title" />
              <button class="ai-gen-btn" type="button" @click="goToAiGenerate">
                用 AI 生成标题和摘要
              </button>
            </div>
          </div>

          <NewsMeta :news="metaSource" />
          <NewsAudioPlayer :segments="speechSegments" />

          <article class="paper-detail-content">
            <h1 class="paper-detail-content__title">{{ paper.title }}</h1>

            <div class="paper-detail-content__meta">
              <el-tag size="small" :type="paper.language === 'zh' ? 'danger' : 'primary'" effect="light">
                {{ paper.language === 'zh' ? '中文论文' : 'English Paper' }}
              </el-tag>
              <el-tag
                v-for="tag in displayTags"
                :key="tag"
                size="small"
                type="info"
                effect="light"
              >
                {{ tag }}
              </el-tag>
            </div>

            <div class="paper-bibliographic">
              <div class="paper-bibliographic__authors">
                <span class="paper-bibliographic__label">作者</span>
                <span>{{ paper.authors.length ? paper.authors.join(', ') : paper.author || paper.source }}</span>
              </div>
              <div v-if="paper.journal" class="paper-bibliographic__item">
                <span class="paper-bibliographic__label">期刊/来源</span>
                <span>{{ paper.journal }}</span>
              </div>
              <div v-if="paper.publish_year" class="paper-bibliographic__item">
                <span class="paper-bibliographic__label">发表年份</span>
                <span>{{ paper.publish_year }}</span>
              </div>
              <div v-if="paper.doi" class="paper-bibliographic__item">
                <span class="paper-bibliographic__label">DOI</span>
                <span class="paper-bibliographic__value">{{ paper.doi }}</span>
              </div>
              <div v-if="paper.arxiv_id" class="paper-bibliographic__item">
                <span class="paper-bibliographic__label">arXiv</span>
                <span class="paper-bibliographic__value">{{ paper.arxiv_id }}</span>
              </div>
              <div v-if="paper.citation_count" class="paper-bibliographic__item">
                <span class="paper-bibliographic__label">被引次数</span>
                <span>{{ paper.citation_count }}</span>
              </div>
              <div v-if="paper.page_count" class="paper-bibliographic__item">
                <span class="paper-bibliographic__label">页数</span>
                <span>{{ paper.page_count }}</span>
              </div>
              <div class="paper-bibliographic__item">
                <span class="paper-bibliographic__label">全文状态</span>
                <span :class="['paper-fulltext-badge', `is-${paper.full_text_status}`]">
                  {{ fullTextStatusText }}
                </span>
              </div>
              <div v-if="paper.source_url || paper.pdf_url" class="paper-bibliographic__links">
                <el-button
                  v-if="paper.source_url"
                  size="small"
                  tag="a"
                  :href="paper.source_url"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  查看原文
                </el-button>
                <el-button
                  v-if="paper.pdf_url"
                  size="small"
                  tag="a"
                  :href="paper.pdf_url"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  打开 PDF
                </el-button>
              </div>
            </div>

            <el-alert
              v-if="!paper.has_full_text"
              class="paper-detail-content__notice"
              :title="paper.full_text_status === 'failed'
                ? '全文自动解析失败，当前展示摘要，可通过原文链接查看完整内容。'
                : '当前论文全文尚未入库，先展示摘要和元数据。'"
              type="warning"
              :closable="false"
              show-icon
            />

            <div class="paper-detail-content__body">
              <template v-if="paper.blocks.length">
                <template v-for="block in paper.blocks" :key="block.id">
                  <h2 v-if="block.block_type === 1" class="paper-block-heading">{{ block.text }}</h2>
                  <p v-else-if="block.block_type === 2" class="paper-block-paragraph">{{ block.text }}</p>
                  <figure
                    v-else-if="[3, 7].includes(block.block_type) && block.asset"
                    class="paper-block-figure"
                  >
                    <img
                      :src="resolveContentUrl(block.asset.url)"
                      :alt="`论文图片${block.page_no ? `，第 ${block.page_no} 页` : ''}`"
                      loading="lazy"
                    />
                    <figcaption v-if="block.meta.caption">{{ block.meta.caption }}</figcaption>
                  </figure>
                </template>
              </template>

              <section v-else class="paper-abstract">
                <h2>摘要</h2>
                <p>{{ paper.abstract || paper.summary || '暂无摘要' }}</p>
              </section>
            </div>
          </article>

          <div class="paper-detail-actions">
            <div class="paper-detail-actions__left">
              <LikeButton
                :news-id="paper.id"
                :liked="paper.is_liked"
                :count="paper.like_count"
                :loading="actionLoading === 'like' || actionLoading === 'unlike'"
                @toggle="handleLikeToggle"
              />
              <FavoriteButton
                :news-id="paper.id"
                :is-favorited="paper.is_favorited"
                :count="paper.favorite_count"
                :loading="actionLoading === 'favorite' || actionLoading === 'unfavorite'"
                @toggle="handleFavoriteToggle"
              />
            </div>
            <span class="paper-detail-actions__views">阅读 {{ paper.view_count }}</span>
          </div>
        </el-card>

        <el-card class="paper-detail-card paper-detail-card--comments" shadow="never">
          <div class="paper-detail-section-title">
            <span>评论区</span>
            <span class="paper-detail-section-title__count">共 {{ commentTotal }} 条</span>
          </div>
          <CommentBox
            placeholder="写下你的评论"
            button-text="发布评论"
            :loading="submittingComment"
            :show-ai-button="false"
            @submit="handleCreateComment"
          />
          <CommentList
            :comments="comments"
            :loading="loadingComments"
            :total="commentTotal"
            :replying-id="replyingId"
            :loading-like-id="commentLikeLoadingId"
            :loading-reply="submittingComment"
            :deleting-id="deletingCommentId"
            :current-user-id="userStore.userInfo?.id ?? null"
            :current-user-role="userStore.role"
            @like="handleLikeComment"
            @reply="handleReplyComment"
            @delete="handleDeleteComment"
            @reload-comments="loadComments"
          />
        </el-card>
      </section>
    </div>
  </main>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getPaperDetail, resolveContentUrl, type PaperDetail } from '@/api/content'
import { recordBrowse } from '@/api/news'
import {
  createNewsComment,
  deleteNewsComment,
  favoriteNews,
  getNewsComments,
  likeComment,
  likeNews,
  replyComment,
  unfavoriteNews,
  unlikeNews,
} from '@/api/interaction'
import { useUserStore } from '@/stores/user'
import { useAIDraftStore } from '@/stores/aiDraft'
import NewsMeta from '@/components/news/NewsMeta.vue'
import NewsAudioPlayer from '@/components/news/NewsAudioPlayer.vue'
import LikeButton from '@/components/interaction/LikeButton.vue'
import FavoriteButton from '@/components/interaction/FavoriteButton.vue'
import ShareButton from '@/components/interaction/ShareButton.vue'
import CommentBox from '@/components/interaction/CommentBox.vue'
import CommentList from '@/components/interaction/CommentList.vue'
import {
  type CommentItemData as RichCommentItemData,
  type CommentMediaJson,
} from '@/components/interaction/CommentItem.vue'
import type { SpeechSegment } from '@/composables/useSpeech'
import { markReplyForceVisible, scrollToComment } from '@/utils/commentVisibility'

type ActionType = 'like' | 'unlike' | 'favorite' | 'unfavorite' | ''

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()
const aiDraft = useAIDraftStore()

const paper = ref<PaperDetail | null>(null)
const comments = ref<RichCommentItemData[]>([])
const loading = ref(false)
const loadingComments = ref(false)
const submittingComment = ref(false)
const actionLoading = ref<ActionType>('')
const deletingCommentId = ref<number | null>(null)
const commentLikeLoadingId = ref<number | null>(null)
const error = ref('')
const commentTotal = ref(0)
const replyingId = ref<number | null>(null)

const paperId = computed(() => String(route.params.id ?? '').trim())

const metaSource = computed(() => ({
  source: paper.value?.journal || paper.value?.source || '学术论文',
  publish_time: paper.value?.publish_time || (paper.value?.publish_year ? String(paper.value.publish_year) : ''),
}))

const displayTags = computed(() => {
  if (!paper.value?.tags?.length) return []
  const hiddenTags = new Set(['中文论文', '英文论文'])
  return paper.value.tags.filter((tag) => tag && !hiddenTags.has(tag))
})

const plainText = computed(() => {
  if (!paper.value) return ''
  if (paper.value.blocks.length) {
    return paper.value.blocks
      .filter((block) => [1, 2].includes(block.block_type) && block.text.trim())
      .map((block) => block.text.trim())
      .join('\n\n')
  }
  return paper.value.abstract || paper.value.summary || ''
})

const speechSegments = computed<SpeechSegment[]>(() => {
  const result: SpeechSegment[] = []
  let index = 0

  if (paper.value?.title?.trim()) {
    result.push({ id: index++, text: paper.value.title.trim(), type: 'title' })
  }

  plainText.value
    .split(/\n+/)
    .map((item) => item.trim())
    .filter(Boolean)
    .forEach((text) => {
      result.push({ id: index++, text, type: 'paragraph' })
    })

  return result
})

const fullTextStatusText = computed(() => {
  if (!paper.value) return ''
  if (paper.value.has_full_text) {
    return `全文已入库 · ${paper.value.full_text_chars} 字`
  }
  const statusMap: Record<string, string> = {
    failed: '自动解析失败',
    skipped: '已跳过全文抓取',
    pending: '尚未抓取全文',
    success: '正文文本不足',
  }
  return statusMap[paper.value.full_text_status] || '尚未抓取全文'
})

async function loadComments() {
  if (!paperId.value) {
    comments.value = []
    commentTotal.value = 0
    return
  }

  loadingComments.value = true
  try {
    const result = await getNewsComments(paperId.value)
    comments.value = result.list as RichCommentItemData[]
    commentTotal.value = result.total
  } catch (requestError) {
    comments.value = []
    commentTotal.value = 0
    ElMessage.error(requestError instanceof Error ? requestError.message : '获取评论失败')
  } finally {
    loadingComments.value = false
  }
}

async function loadDetail() {
  if (!paperId.value) {
    paper.value = null
    error.value = '无效的论文 ID'
    return
  }

  loading.value = true
  error.value = ''
  comments.value = []
  commentTotal.value = 0

  try {
    paper.value = await getPaperDetail(paperId.value)

    try {
      await recordBrowse(paperId.value)
    } catch {
      // 浏览记录失败不影响论文正文展示
    }

    await loadComments()
  } catch (requestError) {
    paper.value = null
    const message = requestError instanceof Error ? requestError.message : '获取论文详情失败'
    error.value = message.includes('404') || message.includes('不存在') ? '论文不存在' : message
    ElMessage.error(error.value)
  } finally {
    loading.value = false
  }
}

function goBack() {
  if (window.history.length > 1) {
    router.back()
    return
  }
  router.push({ path: '/home', query: { feed: 'paper' } })
}

function goToLogin() {
  router.push({
    path: '/login',
    query: { redirect: route.fullPath },
  })
}

function requireLogin() {
  if (userStore.isLoggedIn) return true
  ElMessage.warning('请先登录后再操作')
  goToLogin()
  return false
}

function goToAiGenerate() {
  if (!plainText.value.trim()) {
    ElMessage.warning('当前论文正文为空，无法导入 AI 生成')
    return
  }
  if (!paper.value) return

  aiDraft.setFromNews({
    id: paper.value.id,
    title: paper.value.title,
    content: plainText.value,
  })

  sessionStorage.setItem(
    'ai_draft_from_news',
    JSON.stringify({
      source: 'news',
      news_id: paper.value.id,
      title: paper.value.title,
      summary: paper.value.abstract || paper.value.summary,
      content: plainText.value,
      category_name: paper.value.language === 'zh' ? '中文论文' : '英文论文',
      source_name: paper.value.journal || paper.value.source,
      publish_time: paper.value.publish_time,
    }),
  )

  router.push({
    path: '/ai-generate',
    query: {
      source: 'news',
      newsId: paper.value.id,
    },
  })
}

async function handleLikeToggle(targetId: number | string) {
  if (!requireLogin() || !paper.value) return

  actionLoading.value = paper.value.is_liked ? 'unlike' : 'like'
  try {
    const result = paper.value.is_liked ? await unlikeNews(targetId) : await likeNews(targetId)
    paper.value = {
      ...paper.value,
      is_liked: result.status,
      like_count: result.like_count ?? paper.value.like_count,
    }
  } catch (requestError) {
    ElMessage.error(requestError instanceof Error ? requestError.message : '操作失败')
  } finally {
    actionLoading.value = ''
  }
}

async function handleFavoriteToggle(targetId: number | string) {
  if (!requireLogin() || !paper.value) return

  actionLoading.value = paper.value.is_favorited ? 'unfavorite' : 'favorite'
  try {
    const result = paper.value.is_favorited
      ? await unfavoriteNews(targetId)
      : await favoriteNews(targetId)
    paper.value = {
      ...paper.value,
      is_favorited: result.status,
      favorite_count: result.favorite_count ?? paper.value.favorite_count,
    }
  } catch (requestError) {
    ElMessage.error(requestError instanceof Error ? requestError.message : '操作失败')
  } finally {
    actionLoading.value = ''
  }
}

async function handleCreateComment(content: string, mediaJson?: CommentMediaJson | null) {
  if (!requireLogin() || !paper.value) return

  submittingComment.value = true
  try {
    const newComment = await createNewsComment(paper.value.id, {
      content: content || ' ',
      media_json: mediaJson ?? null,
    })
    const item: RichCommentItemData = { ...newComment, replies: newComment.replies || [] }
    comments.value.unshift(item)
    commentTotal.value += 1
    paper.value.comment_count += 1
    markReplyForceVisible(item.id)
    await nextTick()
    scrollToComment(item.id)
  } catch (requestError) {
    ElMessage.error(requestError instanceof Error ? requestError.message : '评论发布失败')
  } finally {
    submittingComment.value = false
  }
}

async function handleReplyComment(
  comment: RichCommentItemData,
  content: string,
  mediaJson?: CommentMediaJson | null,
) {
  if (!requireLogin() || !paper.value) return

  if (content === '__toggle__') {
    replyingId.value = replyingId.value === comment.id ? null : comment.id
    return
  }

  if (!content && !mediaJson) {
    replyingId.value = null
    return
  }

  submittingComment.value = true
  try {
    await replyComment(comment.id, { content, media_json: mediaJson ?? null })
    replyingId.value = null
    commentTotal.value += 1
    paper.value.comment_count += 1
    markReplyForceVisible(comment.id)
    await loadComments()
    await nextTick()
    scrollToComment(comment.id)
  } catch (requestError) {
    ElMessage.error(requestError instanceof Error ? requestError.message : '回复失败')
  } finally {
    submittingComment.value = false
  }
}

async function handleLikeComment(comment: RichCommentItemData) {
  if (!requireLogin()) return
  commentLikeLoadingId.value = comment.id
  try {
    await likeComment(comment.id)
  } catch (requestError) {
    ElMessage.error(requestError instanceof Error ? requestError.message : '评论点赞失败')
  } finally {
    commentLikeLoadingId.value = null
  }
}

async function handleDeleteComment(comment: RichCommentItemData) {
  if (!requireLogin() || !paper.value) return

  try {
    await ElMessageBox.confirm('确定删除这条评论吗？', '删除评论', {
      confirmButtonText: '删除',
      cancelButtonText: '取消',
      type: 'warning',
    })
  } catch {
    return
  }

  deletingCommentId.value = comment.id
  try {
    const result = await deleteNewsComment(comment.id)
    await loadComments()
    paper.value.comment_count = result.comment_count ?? Math.max(0, paper.value.comment_count - 1)
    ElMessage.success('评论已删除')
  } catch (requestError) {
    ElMessage.error(requestError instanceof Error ? requestError.message : '删除评论失败')
  } finally {
    deletingCommentId.value = null
  }
}

watch(() => route.params.id, loadDetail)

onMounted(() => {
  if (!userStore.userInfo) {
    userStore.loadFromStorage()
  }
  loadDetail()
})
</script>

<style scoped>
.paper-detail-page {
  width: 100%;
  box-sizing: border-box;
}

.paper-detail-layout {
  width: 100%;
  max-width: 980px;
  margin: 0 auto;
}

.paper-detail-main {
  min-width: 0;
  display: grid;
  gap: 20px;
}

.paper-detail-card {
  border-color: var(--color-border);
  border-radius: var(--border-radius-card);
  background: var(--color-bg-card);
}

.paper-detail-card :deep(.el-card__body) {
  display: grid;
  gap: 18px;
  padding: 20px;
}

.paper-detail-card--comments :deep(.el-card__body) {
  gap: 14px;
}

.paper-detail-card__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}

.paper-detail-card__header-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
}

.back-btn,
.ai-gen-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 7px 18px;
  border-radius: 999px;
  background: var(--color-bg-card);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: background .18s ease, border-color .18s ease, color .18s ease;
  white-space: nowrap;
}

.back-btn {
  border: 1px solid color-mix(in srgb, var(--color-primary) 22%, var(--color-border));
  color: var(--color-primary);
}

.back-btn:hover {
  background: color-mix(in srgb, var(--color-primary) 6%, var(--color-bg-card));
  border-color: var(--color-primary);
}

.ai-gen-btn {
  border: 1px solid color-mix(in srgb, var(--color-primary) 30%, var(--color-border));
  color: var(--color-primary);
}

.ai-gen-btn:hover {
  background: var(--color-primary);
  border-color: var(--color-primary);
  color: #fff;
}

.paper-detail-content {
  display: grid;
  gap: 18px;
}

.paper-detail-content__title {
  margin: 0;
  color: var(--color-text-primary);
  font-size: 30px;
  line-height: 1.35;
  word-break: break-word;
  overflow-wrap: anywhere;
}

.paper-detail-content__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.paper-bibliographic {
  display: grid;
  gap: 10px;
  padding: 14px 16px;
  border: 1px solid var(--color-border);
  border-radius: 14px;
  background: color-mix(in srgb, var(--color-primary) 4%, var(--color-bg-card));
  color: var(--color-text-secondary);
  font-size: 13px;
  line-height: 1.7;
}

.paper-bibliographic__authors,
.paper-bibliographic__item {
  display: grid;
  grid-template-columns: 76px minmax(0, 1fr);
  gap: 10px;
}

.paper-bibliographic__label {
  color: var(--color-text-tertiary, #98a2b3);
  flex-shrink: 0;
}

.paper-bibliographic__value {
  word-break: break-all;
}

.paper-bibliographic__links {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding-left: 86px;
}

.paper-fulltext-badge {
  color: #b54708;
}

.paper-fulltext-badge.is-success {
  color: #067647;
}

.paper-detail-content__notice {
  margin: 2px 0;
}

.paper-detail-content__body {
  display: grid;
  gap: 20px;
}

.paper-block-heading {
  margin: 8px 0 0;
  color: var(--color-text-primary);
  font-size: 20px;
  line-height: 1.5;
}

.paper-block-paragraph,
.paper-abstract p {
  margin: 0;
  color: var(--color-text-primary);
  font-size: 17px;
  line-height: 2;
  text-align: justify;
  white-space: pre-wrap;
  word-break: break-word;
}

.paper-block-paragraph {
  text-indent: 2em;
}

.paper-block-figure {
  margin: 8px 0;
  text-align: center;
}

.paper-block-figure img {
  display: block;
  max-width: 100%;
  height: auto;
  margin: 0 auto;
  border: 1px solid var(--color-border);
  border-radius: 12px;
  background: #fff;
}

.paper-block-figure figcaption {
  margin-top: 10px;
  color: var(--color-text-secondary);
  font-size: 12px;
  line-height: 1.7;
}

.paper-abstract h2 {
  margin: 0 0 12px;
  font-size: 20px;
}

.paper-detail-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding-top: 12px;
  border-top: 1px solid var(--color-border);
}

.paper-detail-actions__left {
  display: flex;
  align-items: center;
  gap: 10px;
}

.paper-detail-actions__views {
  color: var(--color-text-secondary);
  font-size: 13px;
  white-space: nowrap;
}

.paper-detail-section-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  color: var(--color-text-primary);
  font-size: 18px;
  font-weight: 600;
}

.paper-detail-section-title__count {
  color: var(--color-text-secondary);
  font-size: 13px;
  font-weight: 400;
}

.paper-detail-page__error-actions {
  margin-top: 12px;
}

:root.dark .paper-block-paragraph,
:root.dark .paper-abstract p {
  color: #d1d5db;
}

@media (max-width: 768px) {
  .paper-detail-page {
    padding: 12px;
  }

  .paper-detail-card :deep(.el-card__body) {
    padding: 16px;
  }

  .paper-detail-card__header,
  .paper-detail-actions {
    flex-direction: column;
    align-items: flex-start;
  }

  .paper-detail-card__header-actions,
  .paper-detail-actions__left {
    width: 100%;
  }

  .back-btn,
  .ai-gen-btn {
    flex: 1;
  }

  .paper-detail-content__title {
    font-size: 23px;
  }

  .paper-block-paragraph,
  .paper-abstract p {
    font-size: 15px;
  }

  .paper-bibliographic__authors,
  .paper-bibliographic__item {
    grid-template-columns: 64px minmax(0, 1fr);
  }

  .paper-bibliographic__links {
    padding-left: 0;
  }
}
</style>
