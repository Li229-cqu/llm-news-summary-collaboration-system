<template>
  <main class="novel-detail-page">
    <el-skeleton v-if="loading" animated :rows="12" />

    <el-alert v-else-if="error" :title="error" type="error" show-icon>
      <template #default>
        <div class="novel-detail-page__error-actions">
          <button class="back-btn" type="button" @click="goBack">
            <span class="back-btn__arrow">←</span>
            <span>返回小说列表</span>
          </button>
        </div>
      </template>
    </el-alert>

    <el-empty v-else-if="!novel" description="小说章节不存在">
      <button class="back-btn" type="button" @click="goBack">
        <span class="back-btn__arrow">←</span>
        <span>返回小说列表</span>
      </button>
    </el-empty>

    <div v-else class="novel-detail-layout">
      <section class="novel-detail-main">
        <el-card class="novel-detail-card" shadow="never">
          <div class="novel-detail-card__header">
            <button class="back-btn" type="button" @click="goBack">
              <span class="back-btn__arrow">←</span>
              <span>返回小说列表</span>
            </button>
            <div class="novel-detail-card__header-actions">
              <ShareButton target-selector=".novel-detail-main" :title="novel.chapter_title" />
              <el-button size="small" @click="goToPipeline">AI 处理</el-button>
              <el-button size="small" @click="catalogVisible = true">
                目录（{{ novel.catalog.length }} 回）
              </el-button>
            </div>
          </div>

          <!-- 书籍 + 回目信息 -->
          <header class="novel-hero">
            <span class="novel-hero__cover" :class="accentClass">{{ coverChar }}</span>
            <div class="novel-hero__text">
              <div class="novel-hero__line">
                <span class="novel-hero__book">{{ novel.book_title }}</span>
                <span class="novel-hero__chapter-label">{{ novel.chapter_label }}</span>
                <span class="novel-hero__progress">
                  第 {{ novel.chapter_no }} / {{ novel.chapter_count }} 回
                </span>
              </div>
              <h1 class="novel-hero__title">{{ novel.chapter_title }}</h1>
              <div class="novel-hero__meta">
                <span>{{ novel.author }}</span>
                <span class="novel-hero__dot">·</span>
                <span>{{ novel.source }}</span>
                <span class="novel-hero__dot">·</span>
                <span>{{ novel.char_count.toLocaleString() }} 字</span>
                <span class="novel-hero__dot">·</span>
                <span>{{ novel.paragraph_count }} 段</span>
                <template v-if="novel.publish_time">
                  <span class="novel-hero__dot">·</span>
                  <span>{{ novel.publish_time.slice(0, 10) }}</span>
                </template>
              </div>
            </div>
          </header>

          <NewsAudioPlayer :segments="speechSegments" />

          <!-- AI 摘要：本回长短摘要，跑过编排才有值 -->
          <AiSummaryPanel
            :summary-short="novel.summary_short"
            :summary-long="novel.summary_long"
          />

          <!-- 正文：按段落渲染，首行缩进 + 两端对齐 -->
          <article class="novel-reading">
            <template v-if="novel.paragraphs.length">
              <p
                v-for="(paragraph, index) in novel.paragraphs"
                :key="`p-${index}`"
                class="novel-paragraph"
              >
                {{ paragraph }}
              </p>
            </template>
            <p v-else class="novel-reading__empty">本回正文暂未入库。</p>
          </article>

          <!-- 章回导航 -->
          <nav class="novel-chapter-nav">
            <button
              class="novel-nav-btn"
              type="button"
              :disabled="!novel.prev_id"
              @click="goChapter(novel.prev_id)"
            >
              ← 上一回
            </button>
            <button class="novel-nav-btn novel-nav-btn--catalog" type="button" @click="catalogVisible = true">
              目录
            </button>
            <button
              class="novel-nav-btn"
              type="button"
              :disabled="!novel.next_id"
              @click="goChapter(novel.next_id)"
            >
              下一回 →
            </button>
          </nav>

          <div class="novel-detail-actions">
            <div class="novel-detail-actions__left">
              <LikeButton
                :news-id="novel.id"
                :liked="novel.is_liked"
                :count="novel.like_count"
                :loading="actionLoading === 'like' || actionLoading === 'unlike'"
                @toggle="handleLikeToggle"
              />
              <FavoriteButton
                :news-id="novel.id"
                :is-favorited="novel.is_favorited"
                :count="novel.favorite_count"
                :loading="actionLoading === 'favorite' || actionLoading === 'unfavorite'"
                @toggle="handleFavoriteToggle"
              />
            </div>
            <span class="novel-detail-actions__views">阅读 {{ novel.view_count }}</span>
          </div>
        </el-card>

        <el-card class="novel-detail-card novel-detail-card--comments" shadow="never">
          <div class="novel-section-title">
            <span>评论区</span>
            <span class="novel-section-title__count">共 {{ commentTotal }} 条</span>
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

      <!-- 目录抽屉：同书全部回目 -->
      <el-drawer v-model="catalogVisible" title="目录" direction="rtl" size="330px">
        <div v-if="novel" class="novel-catalog">
          <div class="novel-catalog__book">
            {{ novel.book_title }}
            <span class="novel-catalog__author">{{ novel.author }}</span>
          </div>
          <button
            v-for="item in novel.catalog"
            :key="item.id"
            type="button"
            class="novel-catalog__item"
            :class="{ 'is-current': item.id === novel.id }"
            @click="goChapter(item.id)"
          >
            <span class="novel-catalog__label">{{ item.chapter_label }}</span>
            <span class="novel-catalog__title">{{ item.chapter_title }}</span>
          </button>
        </div>
      </el-drawer>
    </div>
  </main>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getNovelDetail, type NovelDetail } from '@/api/content'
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
import NewsAudioPlayer from '@/components/news/NewsAudioPlayer.vue'
import AiSummaryPanel from '@/components/content/AiSummaryPanel.vue'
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

const novel = ref<NovelDetail | null>(null)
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
const catalogVisible = ref(false)

const chapterId = computed(() => String(route.params.id ?? '').trim())

const coverChar = computed(() => (novel.value?.book_title || '书').trim().charAt(0))

/** 与列表页保持一致的 3 本书色系 */
const accentClass = computed(() => {
  const palette: Record<string, string> = {
    'shuihu-zhuan': 'is-shuihu',
    niehaihua: 'is-niehaihua',
    'laocan-youji': 'is-laocan',
  }
  return palette[novel.value?.book_key ?? ''] ?? 'is-default'
})

/** 朗读分段：标题 + 每个正文段落 */
const speechSegments = computed<SpeechSegment[]>(() => {
  const result: SpeechSegment[] = []
  if (!novel.value) return result

  let index = 0
  result.push({
    id: index++,
    text: `${novel.value.book_title} ${novel.value.chapter_label} ${novel.value.chapter_title}`,
    type: 'title',
  })

  novel.value.paragraphs.forEach((text) => {
    result.push({ id: index++, text, type: 'paragraph' })
  })

  return result
})

async function loadComments() {
  if (!chapterId.value) {
    comments.value = []
    commentTotal.value = 0
    return
  }

  loadingComments.value = true
  try {
    const result = await getNewsComments(chapterId.value)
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
  if (!chapterId.value) {
    novel.value = null
    error.value = '无效的章节 ID'
    return
  }

  loading.value = true
  error.value = ''
  comments.value = []
  commentTotal.value = 0

  try {
    novel.value = await getNovelDetail(chapterId.value)

    try {
      await recordBrowse(chapterId.value)
    } catch {
      // 浏览记录失败不影响正文展示
    }

    await loadComments()
  } catch (requestError) {
    novel.value = null
    const message = requestError instanceof Error ? requestError.message : '获取小说章节失败'
    error.value = message.includes('404') || message.includes('不存在') ? '小说章节不存在' : message
    ElMessage.error(error.value)
  } finally {
    loading.value = false
  }
}

function goToPipeline() {
  if (!novel.value) return

  sessionStorage.setItem(
    'ai_pipeline_content',
    JSON.stringify({
      id: novel.value.id,
      title: `${novel.value.book_title} ${novel.value.chapter_label} ${novel.value.chapter_title}`,
      url: `/novels/${novel.value.id}`,
      contentTypeId: 5,
    }),
  )

  router.push({
    path: '/ai-generate',
    query: { contentId: String(novel.value.id), contentType: '5' },
  })
}

function goBack() {
  if (window.history.length > 1) {
    router.back()
    return
  }
  router.push({ path: '/home', query: { feed: 'novel' } })
}

/** 切换回目：目录、上一回、下一回共用 */
function goChapter(id: number | null) {
  if (!id) return
  catalogVisible.value = false
  router.push(`/novels/${id}`)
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

async function handleLikeToggle(targetId: number | string) {
  if (!requireLogin() || !novel.value) return

  actionLoading.value = novel.value.is_liked ? 'unlike' : 'like'
  try {
    const result = novel.value.is_liked ? await unlikeNews(targetId) : await likeNews(targetId)
    novel.value = {
      ...novel.value,
      is_liked: result.status,
      like_count: result.like_count ?? novel.value.like_count,
    }
  } catch (requestError) {
    ElMessage.error(requestError instanceof Error ? requestError.message : '操作失败')
  } finally {
    actionLoading.value = ''
  }
}

async function handleFavoriteToggle(targetId: number | string) {
  if (!requireLogin() || !novel.value) return

  actionLoading.value = novel.value.is_favorited ? 'unfavorite' : 'favorite'
  try {
    const result = novel.value.is_favorited
      ? await unfavoriteNews(targetId)
      : await favoriteNews(targetId)
    novel.value = {
      ...novel.value,
      is_favorited: result.status,
      favorite_count: result.favorite_count ?? novel.value.favorite_count,
    }
  } catch (requestError) {
    ElMessage.error(requestError instanceof Error ? requestError.message : '操作失败')
  } finally {
    actionLoading.value = ''
  }
}

async function handleCreateComment(content: string, mediaJson?: CommentMediaJson | null) {
  if (!requireLogin() || !novel.value) return

  submittingComment.value = true
  try {
    const newComment = await createNewsComment(novel.value.id, {
      content: content || ' ',
      media_json: mediaJson ?? null,
    })
    const item: RichCommentItemData = { ...newComment, replies: newComment.replies || [] }
    comments.value.unshift(item)
    commentTotal.value += 1
    novel.value.comment_count += 1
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
  if (!requireLogin() || !novel.value) return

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
    novel.value.comment_count += 1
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
  if (!requireLogin() || !novel.value) return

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
    novel.value.comment_count = result.comment_count ?? Math.max(0, novel.value.comment_count - 1)
    ElMessage.success('评论已删除')
  } catch (requestError) {
    ElMessage.error(requestError instanceof Error ? requestError.message : '删除评论失败')
  } finally {
    deletingCommentId.value = null
  }
}

watch(
  () => route.params.id,
  async () => {
    catalogVisible.value = false
    await loadDetail()
    window.scrollTo({ top: 0 })
  },
)

onMounted(() => {
  if (!userStore.userInfo) {
    userStore.loadFromStorage()
  }
  loadDetail()
})
</script>

<style scoped>
.novel-detail-page {
  width: 100%;
  max-width: 1080px;
  margin: 0 auto;
  padding: 24px 16px 48px;
}

.back-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  border: 1px solid var(--color-border);
  border-radius: 999px;
  background: var(--color-bg-card);
  color: var(--color-text-primary);
  font-size: 13px;
  cursor: pointer;
  transition: border-color .2s ease, color .2s ease;
}

.back-btn:hover {
  border-color: var(--color-primary);
  color: var(--color-primary);
}

.novel-detail-page__error-actions {
  margin-top: 8px;
}

.novel-detail-card {
  border-radius: 18px;
  margin-bottom: 20px;
}

.novel-detail-card__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 18px;
}

.novel-detail-card__header-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}

/* ===== 头部信息 ===== */
.novel-hero {
  display: flex;
  gap: 16px;
  margin-bottom: 8px;
}

.novel-hero__cover {
  flex: 0 0 64px;
  width: 64px;
  height: 88px;
  border-radius: 8px;
  display: grid;
  place-items: center;
  color: #fff;
  font-size: 28px;
  font-weight: 700;
  letter-spacing: 1px;
}

.novel-hero__text {
  flex: 1;
  min-width: 0;
}

.novel-hero__line {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 12px;
  color: var(--color-text-secondary);
  margin-bottom: 6px;
}

.novel-hero__book {
  font-weight: 600;
  color: var(--color-text-primary);
}

.novel-hero__progress {
  padding: 1px 8px;
  border: 1px solid var(--color-border);
  border-radius: 999px;
}

.novel-hero__title {
  font-size: 26px;
  line-height: 1.45;
  font-weight: 700;
  color: var(--color-text-primary);
  margin: 0 0 10px;
}

.novel-hero__meta {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 13px;
  color: var(--color-text-secondary);
}

.novel-hero__dot {
  opacity: .5;
}

/* ===== 正文排版 ===== */
.novel-reading {
  max-width: 720px;
  margin: 20px auto 28px;
  padding: 0 4px;
}

.novel-paragraph {
  font-size: 17.5px;
  line-height: 1.95;
  text-indent: 2em;
  text-align: justify;
  color: var(--color-text-primary);
  margin: 0 0 .7em;
  word-break: break-word;
}

.novel-reading__empty {
  font-size: 14px;
  color: var(--color-text-secondary);
  text-align: center;
}

/* ===== 章回导航 ===== */
.novel-chapter-nav {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  padding: 16px 0;
  border-top: 1px solid var(--color-border);
  border-bottom: 1px solid var(--color-border);
  margin-bottom: 16px;
}

.novel-nav-btn {
  padding: 8px 18px;
  border: 1px solid var(--color-border);
  border-radius: 999px;
  background: var(--color-bg-card);
  color: var(--color-text-primary);
  font-size: 13px;
  cursor: pointer;
  transition: border-color .2s ease, color .2s ease, opacity .2s ease;
}

.novel-nav-btn:hover:not(:disabled) {
  border-color: var(--color-primary);
  color: var(--color-primary);
}

.novel-nav-btn:disabled {
  opacity: .45;
  cursor: not-allowed;
}

.novel-nav-btn--catalog {
  font-weight: 600;
}

/* ===== 互动 ===== */
.novel-detail-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 4px 0 6px;
}

.novel-detail-actions__left {
  display: flex;
  align-items: center;
  gap: 12px;
}

.novel-detail-actions__views {
  font-size: 13px;
  color: var(--color-text-secondary);
}

.novel-section-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 16px;
  font-weight: 600;
  color: var(--color-text-primary);
  margin-bottom: 14px;
}

.novel-section-title__count {
  font-size: 12px;
  font-weight: 400;
  color: var(--color-text-secondary);
}

/* ===== 目录抽屉 ===== */
.novel-catalog {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.novel-catalog__book {
  display: flex;
  align-items: baseline;
  gap: 8px;
  font-size: 14px;
  font-weight: 600;
  color: var(--color-text-primary);
  padding: 0 4px 10px;
  border-bottom: 1px solid var(--color-border);
  margin-bottom: 8px;
}

.novel-catalog__author {
  font-size: 12px;
  font-weight: 400;
  color: var(--color-text-secondary);
}

.novel-catalog__item {
  display: flex;
  align-items: baseline;
  gap: 8px;
  width: 100%;
  padding: 9px 8px;
  border: none;
  border-radius: 8px;
  background: transparent;
  text-align: left;
  cursor: pointer;
  font-size: 13px;
  color: var(--color-text-primary);
  transition: background .16s ease, color .16s ease;
}

.novel-catalog__item:hover {
  background: color-mix(in srgb, var(--color-primary) 8%, transparent);
}

.novel-catalog__item.is-current {
  background: color-mix(in srgb, var(--color-primary) 12%, transparent);
  color: var(--color-primary);
  font-weight: 600;
}

.novel-catalog__label {
  flex-shrink: 0;
  color: inherit;
}

.novel-catalog__title {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: inherit;
}

/* 3 本书固定色系，与首页卡片保持一致 */
.is-shuihu {
  background: linear-gradient(160deg, #b8462c, #7d2114);
}

.is-niehaihua {
  background: linear-gradient(160deg, #3f6396, #243c60);
}

.is-laocan {
  background: linear-gradient(160deg, #5c7d52, #35502e);
}

.is-default {
  background: linear-gradient(160deg, #6b7280, #414852);
}

@media (max-width: 640px) {
  .novel-detail-page {
    padding: 16px 12px 40px;
  }

  .novel-hero__title {
    font-size: 21px;
  }

  .novel-paragraph {
    font-size: 17px;
    line-height: 1.9;
  }

  .novel-chapter-nav {
    gap: 8px;
  }

  .novel-nav-btn {
    padding: 8px 12px;
    font-size: 12px;
  }
}
</style>
