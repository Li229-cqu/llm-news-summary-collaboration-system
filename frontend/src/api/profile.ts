import request from '@/api/http'
import type { NewsItem } from '@/api/news'

export interface ProfileOverview {
  user_id: number
  browse_count: number
  favorite_count: number
  comment_count: number
  ai_generate_count: number
}

/** 个人中心内容类型桶：新闻 / 学术论文 / 小说 / 企业文档 / 社区帖子 */
export type ProfileContentKind = 'news' | 'paper' | 'novel' | 'doc' | 'post'

export interface BrowseHistoryItem {
  news_id: number
  title: string
  category_name: string
  browse_time: string
  type?: ProfileContentKind
  content_type_id?: number | null
  target_id?: number | null
  target_title?: string
}

export interface FavoriteItem {
  news_id: number
  target_id?: number | null
  title: string
  summary: string
  category_name: string
  source: string
  publish_time: string
  favorited_at?: string
  target_type?: ProfileContentKind
  content_type_id?: number | null
}

export interface CommentRecordItem {
  comment_id: number
  news_id: number
  news_title: string
  category_name: string
  content: string
  like_count: number
  status: number
  create_time: string
  type?: ProfileContentKind
  content_type_id?: number | null
  target_id?: number | null
  target_title?: string
}

export interface AIRecordItem {
  id: number | string
  source: 'manual' | 'news'
  source_news_id?: number | string | null
  source_title: string
  input_text: string
  candidate_titles: string[]
  summary_short: string
  summary_long?: string
  risk_level?: string
  create_time?: string
  title_count?: number
}

export interface SubscriptionCategory {
  id: number
  name: string
  code: string
  subscribed: boolean
}

export interface SubscriptionResponse {
  subscribed_category_ids: number[]
  categories: SubscriptionCategory[]
}

export interface PaginationResponse<T> {
  list: T[]
  total: number
  page: number
  page_size: number
}

export async function getProfileOverview(): Promise<ProfileOverview> {
  return request.get('/api/profile/overview')
}

export async function getBrowseHistory(
  page: number = 1,
  pageSize: number = 10,
  type: ProfileContentKind = 'news'
): Promise<PaginationResponse<BrowseHistoryItem>> {
  return request.get('/api/profile/browse-history', {
    params: { page, page_size: pageSize, type },
  })
}

export async function getFavorites(
  page: number = 1,
  pageSize: number = 10,
  type?: ProfileContentKind
): Promise<PaginationResponse<FavoriteItem>> {
  return request.get('/api/profile/favorites', {
    params: { page, page_size: pageSize, type: type || 'news' },
  })
}

export async function getComments(
  page: number = 1,
  pageSize: number = 10,
  type: ProfileContentKind = 'news'
): Promise<PaginationResponse<CommentRecordItem>> {
  return request.get('/api/profile/comments', {
    params: { page, page_size: pageSize, type },
  })
}

export async function getAIRecords(
  page: number = 1,
  pageSize: number = 10
): Promise<PaginationResponse<AIRecordItem>> {
  return request.get('/api/profile/ai-records', {
    params: { page, page_size: pageSize },
  })
}

export async function getSubscriptions(): Promise<SubscriptionResponse> {
  return request.get('/api/profile/subscriptions')
}

export async function updateSubscriptions(categoryIds: number[]): Promise<SubscriptionResponse> {
  return request.post('/api/profile/subscriptions', {
    category_ids: categoryIds,
  })
}

export async function getRecommendations(
  limit: number = 10
): Promise<PaginationResponse<NewsItem>> {
  return request.get('/api/profile/recommendations', {
    params: { limit },
  })
}

export interface ReadingTrajectoryParams {
  days?: number
  limit?: number
}

export interface ReadingTrajectorySummary {
  total_reads: number
  unique_news_count: number
  category_count: number
  topic_count: number
  top_category: string
  top_topic: string
  date_range: string
}

export interface ReadingTrajectoryNode {
  id: string
  name: string
  type: 'category' | 'topic' | 'news'
  value: number
  read_count?: number
  news_id?: number | null
  category_id?: number | null
  topic_id?: number | null
  category_name?: string | null
  topic_name?: string | null
  browse_time?: string | null
}

export interface ReadingTrajectoryEdge {
  source: string
  target: string
  value: number
  type: 'category_topic' | 'topic_news' | 'sequence'
}

export interface ReadingTopCategory {
  category_id?: number | null
  category_name: string
  read_count: number
}

export interface ReadingTopTopic {
  topic_id?: number | null
  topic_name: string
  read_count: number
}

export interface ReadingRecentNews {
  news_id: number
  title: string
  category_name: string
  topic_name: string
  browse_time: string
}

export interface ReadingTrajectoryResponse {
  summary: ReadingTrajectorySummary
  nodes: ReadingTrajectoryNode[]
  edges: ReadingTrajectoryEdge[]
  top_categories: ReadingTopCategory[]
  top_topics: ReadingTopTopic[]
  recent_news: ReadingRecentNews[]
}

export async function getReadingTrajectory(
  params?: ReadingTrajectoryParams
): Promise<ReadingTrajectoryResponse> {
  return request.get('/api/profile/reading-trajectory', {
    params: { days: 30, limit: 100, ...params },
  })
}

export interface ReadingTimelineParams {
  days?: number
  group_by?: string
}

export interface ReadingTimelineSummary {
  total_days: number
  total_reads: number
  most_active_date: string
  most_active_category: string
}

export interface ReadingTimelineCategoryItem {
  category_id?: number | null
  category_name: string
  read_count: number
}

export interface ReadingTimelineTopicItem {
  topic_id?: number | null
  topic_name: string
  read_count: number
}

export interface ReadingTimelineNewsItem {
  news_id: number
  title: string
  category_name: string
  topic_name: string
  browse_time: string
}

export interface ReadingTimelineDateItem {
  date: string
  total_reads: number
  categories: ReadingTimelineCategoryItem[]
  topics: ReadingTimelineTopicItem[]
  news: ReadingTimelineNewsItem[]
}

export interface ReadingTimelineResponse {
  summary: ReadingTimelineSummary
  items: ReadingTimelineDateItem[]
}

export async function getReadingTimeline(
  params?: ReadingTimelineParams
): Promise<ReadingTimelineResponse> {
  return request.get('/api/profile/reading-timeline', {
    params: { days: 30, group_by: 'day', ...params },
  })
}

export interface ReadingHeatmapParams {
  days?: number
  dimension?: string
}

export interface ReadingHeatmapCell {
  x: string
  y: string
  value: number
  news_count: number
}

export interface ReadingHeatmapSummary {
  max_value: number
  most_active_category: string
  most_active_date: string
}

export interface ReadingHeatmapResponse {
  x_axis: string[]
  y_axis: string[]
  cells: ReadingHeatmapCell[]
  summary: ReadingHeatmapSummary
}

export async function getReadingHeatmap(
  params?: ReadingHeatmapParams
): Promise<ReadingHeatmapResponse> {
  return request.get('/api/profile/reading-heatmap', {
    params: { days: 30, dimension: 'category', ...params },
  })
}


// ===== 近 7 天阅读报告 =====

export interface WeeklyReportRange {
  days: number
  start_date: string
  end_date: string
}

export interface WeeklyReportPersona {
  title: string
  description: string
}

export interface WeeklyReportOverview {
  browse_count: number
  favorite_count: number
  comment_count: number
  ai_count: number
  active_days: number
}

export interface WeeklyReportScores {
  reading: number
  collecting: number
  interaction: number
  ai_usage: number
}

export interface DailyActivityItem {
  date: string
  count: number
}

export interface TopicRankItem {
  name: string
  count: number
  percent: number
}

export interface ContentTypeItem {
  code: string
  name: string
  count: number
  percent: number
  extra: string
}

export interface WeeklyReportHighlight {
  label: string
  value: string
  desc: string
  icon: string
  narrative: string
}

export interface PageAnalyses {
  overview: string
  trajectory: string
  conclusion: string
}

export interface AiAnalysisResult {
  enabled: boolean
  source: string
  summary: string
  insights: string[]
  suggestions: string[]
  page_analyses: PageAnalyses
  reading_style: string
  closing: string
  quality_score: number
}

export interface AnalysisTexts {
  profile_analysis: string
  behavior_analysis: string
  activity_analysis: string
  topic_analysis: string
}

export interface WeeklyReportResponse {
  range: WeeklyReportRange
  persona: WeeklyReportPersona
  summary: string
  overview: WeeklyReportOverview
  behavior_scores: WeeklyReportScores
  daily_activity: DailyActivityItem[]
  topic_rank: TopicRankItem[]
  content_types: ContentTypeItem[]
  highlights: WeeklyReportHighlight[]
  ai_analysis: AiAnalysisResult
  analysis_texts: AnalysisTexts
  empty: boolean
}

export async function getWeeklyReport(): Promise<WeeklyReportResponse> {
  return request.get('/api/profile/weekly-report', { timeout: 60000 })
}
