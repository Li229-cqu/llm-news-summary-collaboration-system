/** 统一内容模块 API。 */

import request from './request'

const API_ORIGIN = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000').replace(/\/+$/, '')

/** 将后端返回的相对资源地址补全为可直接用于 <img> 的地址。 */
export function resolveContentUrl(url?: string | null): string {
  if (!url) return ''
  if (/^(https?:|data:|blob:)/i.test(url)) return url
  return `${API_ORIGIN}${url.startsWith('/') ? url : `/${url}`}`
}

export type PaperLanguage = 'all' | 'zh' | 'en'

export interface PaperItem {
  id: number
  title: string
  summary: string
  /** AI 生成短摘要，未跑编排时为空 */
  summary_short?: string
  /** AI 生成长摘要，未跑编排时为空 */
  summary_long?: string
  abstract: string
  authors: string[]
  author: string
  journal: string
  doi: string
  arxiv_id: string
  publish_year: number | null
  publish_time: string
  language: Exclude<PaperLanguage, 'all'>
  keywords: string[]
  tags: string[]
  source: string
  source_url: string
  pdf_url: string
  citation_count: number
  full_text_status?: string
  full_text_chars?: number
  has_full_text?: boolean
  view_count?: number
  like_count?: number
  favorite_count?: number
  comment_count?: number
  is_liked?: boolean
  is_favorited?: boolean
}

export interface PaperListResponse {
  list: PaperItem[]
  total: number
  page: number
  page_size: number
  language: PaperLanguage
}

export interface PaperListParams {
  language?: PaperLanguage
  page?: number
  page_size?: number
  keyword?: string
}

export interface PaperAsset {
  id: number
  url: string
  mime: string
  width: number | null
  height: number | null
  file_size: number | null
  page_no: number | null
  asset_type: number
}

export interface PaperBlock {
  id: number
  seq: number
  block_type: number
  text: string
  page_no: number | null
  meta: Record<string, unknown>
  asset: PaperAsset | null
}

export interface PaperDetail extends PaperItem {
  abstract: string
  page_count: number | null
  full_text_status: 'pending' | 'success' | 'failed' | 'skipped' | string
  full_text_source: string
  full_text_chars: number
  figure_count: number
  full_text_at: string
  blocks: PaperBlock[]
  has_full_text: boolean
  view_count: number
  like_count: number
  favorite_count: number
  comment_count: number
  is_liked: boolean
  is_favorited: boolean
}

export function getPaperList(params: PaperListParams = {}) {
  return request.get<PaperListResponse, PaperListResponse>('/api/content/papers', { params })
}

export function getPaperDetail(id: number | string) {
  return request.get<PaperDetail, PaperDetail>(`/api/content/papers/${id}`)
}

/** ===== 小说连载 ===== */

export interface NovelBook {
  book_key: string
  book_title: string
  author: string
  chapter_count: number
  total_chars: number
  first_chapter_no: number
  last_chapter_no: number
  declared_chapter_count: number
  gutenberg_id: number
  license: string
}

export interface NovelChapterItem {
  id: number
  book_key: string
  book_title: string
  author: string
  chapter_no: number
  chapter_label: string
  chapter_title: string
  chapter_count: number
  char_count: number
  summary: string
  /** AI 生成短摘要，未跑编排时为空 */
  summary_short?: string
  /** AI 生成长摘要，未跑编排时为空 */
  summary_long?: string
  publish_time: string
  view_count: number
  like_count: number
  favorite_count: number
  comment_count: number
}

export interface NovelListResponse {
  list: NovelChapterItem[]
  total: number
  page: number
  page_size: number
  book_key: string
}

export interface NovelListParams {
  book?: string
  page?: number
  page_size?: number
}

export interface NovelCatalogItem {
  id: number
  chapter_no: number
  chapter_label: string
  chapter_title: string
  char_count: number
}

export interface NovelDetail extends NovelChapterItem {
  content: string
  paragraphs: string[]
  paragraph_count: number
  catalog: NovelCatalogItem[]
  prev_id: number | null
  next_id: number | null
  source: string
  source_url: string
  license: string
  gutenberg_id: number
  language: string
  is_liked: boolean
  is_favorited: boolean
}

export function getNovelBooks() {
  return request.get<NovelBook[], NovelBook[]>('/api/content/novels/books')
}

export function getNovelChapters(params: NovelListParams = {}) {
  return request.get<NovelListResponse, NovelListResponse>('/api/content/novels', { params })
}

export function getNovelDetail(id: number | string) {
  return request.get<NovelDetail, NovelDetail>(`/api/content/novels/${id}`)
}
