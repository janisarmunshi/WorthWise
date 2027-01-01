/** Every guide page, as plain data: the sitemap, the language pairs and the article checks read it without React. */
import { HINDI_CONTENT } from '@/hi/content'
import { INDIA_GUIDES } from './india'
import type { GuideMeta } from './types'

export const GUIDE_META: GuideMeta[] = [...HINDI_CONTENT, ...INDIA_GUIDES]

export const isGuidePath = (path: string): boolean => {
  const p = path.replace(/\/+$/, '') || '/'
  return GUIDE_META.some((g) => g.path === p)
}

/** [English page, its Hindi twin, the English page's language]; /hi/ and /india/ are in the country set instead. */
export const TWIN_PAIRS: [string, string, string][] = HINDI_CONTENT
  .filter((p) => p.twin && p.twin !== '/india')
  .map((p) => [p.twin!, p.path, p.twin!.startsWith('/india') ? 'en-IN' : 'en'])
