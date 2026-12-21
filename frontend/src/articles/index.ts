import type { Article } from './types'
import { SendingMoneyHome } from './SendingMoneyHome'

/** Newest first. Each one also needs a preview picture: add it to scripts/og-cards.mjs. */
export const ARTICLES: Article[] = [
  {
    slug: 'sending-money-home-to-build-a-house-in-ghana',
    title: 'Building a house in Ghana from abroad: track the money | WorthWise',
    description: 'Sending money home to build a house in Ghana? Record three figures each time, pay by stage and check what is left every week. With an example to copy.',
    heading: 'Sending money home to build a house in Ghana: how to keep track of every cedi',
    summary: 'Three figures to write down each time you send money, and one message a week so both of you see the same figures.',
    published: '2026-12-21',
    minutes: 5,
    next: { path: '/ghana/?src=article-house', label: 'See WorthWise for Ghanaian families' },
    Body: SendingMoneyHome,
  },
]

export const articleHref = (slug: string): string => `/articles/${slug}/`
