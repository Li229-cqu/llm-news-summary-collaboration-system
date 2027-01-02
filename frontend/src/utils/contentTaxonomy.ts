/**
 * 内容分类口径。
 *
 * 论文只分中文 / 英文，小说只分古典 / 现代，均不设「全部」项：
 * - 古典：章回体、演义、志怪、谴责等近代以前的作品；
 * - 现代：白话新文学与民国通俗小说（武侠、言情等）。
 *
 * 后端 novel_book 表暂未提供 genre_code 字段，先用兜底规则推断；
 * 后续补数据时若接口返回 genre_code，则优先使用接口值。
 */

/** 论文语言（不含「全部」） */
export type PaperLanguageKey = 'zh' | 'en'

export const PAPER_LANGUAGE_LABELS: Record<PaperLanguageKey, string> = {
  zh: '中文',
  en: 'English',
}

/** 论文侧边栏备选列表 */
export const PAPER_LANGUAGE_OPTIONS: Array<{ value: PaperLanguageKey; label: string }> = [
  { value: 'zh', label: '中文论文' },
  { value: 'en', label: 'English' },
]

/** 收敛成合法语言，缺省按中文（历史链接里的 all 也归到中文） */
export function normalizePaperLanguage(value: unknown): PaperLanguageKey {
  return value === 'en' ? 'en' : 'zh'
}

/** 小说体裁（不含「全部」） */
export type NovelGenre = 'classical' | 'modern'

export const NOVEL_GENRE_LABELS: Record<NovelGenre, string> = {
  classical: '古典',
  modern: '现代',
}

/** 小说侧边栏备选列表 */
export const NOVEL_GENRE_OPTIONS: Array<{ value: NovelGenre; label: string }> = [
  { value: 'classical', label: '古典' },
  { value: 'modern', label: '现代' },
]

/** 收敛成合法体裁，缺省按古典（历史链接里的 all 也归到古典） */
export function normalizeNovelGenre(value: unknown): NovelGenre {
  return value === 'modern' ? 'modern' : 'classical'
}

/** 已知书目兜底（接口未返回 genre_code 时按 book_key 命中） */
const NOVEL_GENRE_BOOK_MAP: Record<string, NovelGenre> = {
  'shuihu-zhuan': 'classical',
  niehaihua: 'classical',
  'laocan-youji': 'classical',
}

/** 现代白话 / 民国通俗小说作者 */
const MODERN_AUTHOR_KEYWORDS = [
  '鲁迅',
  '老舍',
  '张恨水',
  '萧红',
  '郁达夫',
  '徐志摩',
  '平江不肖生',
  '还珠楼主',
]

/** 现代白话 / 民国通俗小说书名关键字 */
const MODERN_TITLE_KEYWORDS = [
  '呐喊',
  '彷徨',
  '故事新编',
  '骆驼祥子',
  '猫城记',
  '四世同堂',
  '呼兰河传',
  '沉沦',
  '啼笑因缘',
  '金粉世家',
  '江湖奇侠传',
  '蜀山剑侠传',
]

interface NovelGenreSource {
  book_key?: string
  book_title?: string
  author?: string
  genre_code?: string
  /** 兼容后端可能返回的其它写法 */
  genre?: string
}

/** 推断单本书的体裁：接口字段 > book_key 映射 > 作者/书名关键字 > 默认古典 */
export function resolveNovelGenre(book: NovelGenreSource): NovelGenre {
  const code = String(book.genre_code ?? book.genre ?? '').trim()
  if (code === 'classical' || code === 'modern') return code

  const mapped = NOVEL_GENRE_BOOK_MAP[String(book.book_key ?? '').trim()]
  if (mapped) return mapped

  const author = String(book.author ?? '')
  if (MODERN_AUTHOR_KEYWORDS.some((keyword) => author.includes(keyword))) return 'modern'

  const title = String(book.book_title ?? '')
  if (MODERN_TITLE_KEYWORDS.some((keyword) => title.includes(keyword))) return 'modern'

  return 'classical'
}

/** 按体裁过滤书目 */
export function filterNovelBooksByGenre<T extends NovelGenreSource>(
  books: T[],
  genre: NovelGenre,
): T[] {
  return books.filter((book) => resolveNovelGenre(book) === genre)
}
