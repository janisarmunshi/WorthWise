/** Every guide page with its drawing: the Hindi pages and the English /india/ guides. Written ready-made at
 * build time with no app script; the calls to action are plain links into the app. */
import type { ComponentType } from 'react'
import { publicHref } from '@/components/landing/audiences'
import { HINDI_PAGES } from '@/hi/pages'
import { GuidePage } from './GuidePage'
import { guideHead } from './head'
import { INDIA_GUIDES } from './india'
import type { GuideUi } from './kit'
import type { GuideContent, GuideMeta } from './types'

export { guideHead }

export interface GuidePageEntry extends GuideMeta {
  Page: ComponentType
}

/** The English words of the shared guide pieces. */
export function englishUi(page: GuideContent): GuideUi {
  return {
    home: { href: '/', label: 'CountPanda home' },
    navLabel: 'Language and sign-in',
    other: page.twin ? { href: publicHref(page.twin), label: 'हिन्दी', lang: 'hi', hrefLang: 'hi-IN' } : undefined,
    signin: { href: '/india/?signin=1', label: 'Sign in' },
    signup: { href: `/india/?signup=1&src=${page.source}`, label: 'Create free account', short: 'Create free account' },
    faqButton: 'Questions answered',
    note: 'Free for ever, every feature. No ads, no bank login, and your data is never sold.',
    crumbs: [['CountPanda', '/'], ['India', '/india/'], [page.heading, '']],
    footer: [
      [{ href: '/india/', label: 'CountPanda for India' }, ...INDIA_GUIDES.map((g) => ({ href: publicHref(g.path), label: g.heading }))],
      [
        { href: '/articles/', label: 'Articles' },
        { href: '/features/', label: 'All features' },
        { href: '/hi/', label: 'हिन्दी', lang: 'hi', hrefLang: 'hi-IN' },
      ],
    ],
  }
}

export const GUIDE_PAGES: GuidePageEntry[] = [
  ...HINDI_PAGES,
  ...INDIA_GUIDES.map((p) => ({ ...p, Page: () => <GuidePage page={p} ui={englishUi(p)} /> })),
]
