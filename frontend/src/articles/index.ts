import type { Article } from './types'
import { DepositDates } from './DepositDates'
import { FamilyBudget } from './FamilyBudget'
import { FamilyChecklist } from './FamilyChecklist'
import { NetWorthCurrencies } from './NetWorthCurrencies'
import { SendingMoneyHome } from './SendingMoneyHome'

/** Newest first. Each one also needs a preview picture: add it to scripts/og-cards.mjs. */
export const ARTICLES: Article[] = [
  {
    slug: 'fd-and-rd-maturity-dates',
    title: 'Track FD and RD maturity dates: never miss one | WorthWise',
    description: 'A simple way to track FD and RD maturity dates: one list in date order, a plan for each deposit, and two reminders. With an example to copy.',
    heading: 'FD and RD maturity dates: a simple way never to miss one',
    summary: 'One list sorted by maturity date, a plan for each deposit, and two reminders: a month before to decide, and on the day to check.',
    published: '2026-12-24',
    minutes: 5,
    closing: 'One list, soonest first. Two dates for each deposit.',
    next: { path: '/india/?src=article-deposits', label: 'See WorthWise for Indian families' },
    Body: DepositDates,
  },
  {
    slug: 'what-your-family-should-know-about-your-money',
    title: 'What your family should know about your money: a checklist | WorthWise',
    description: 'A list of bank accounts and investments for your family: what to write down, an example to copy, and the mistakes that leave families searching for months.',
    heading: 'What your family should know about your money, and a checklist to fill in',
    summary: 'What you have, where it is, what you owe and who to call: a checklist, an example to copy, and the mistakes to avoid.',
    published: '2026-12-24',
    minutes: 5,
    closing: 'Write the list. Tell one person where it is.',
    next: { path: '/nominee/?src=article-checklist', label: 'See how nominee access works' },
    Body: FamilyChecklist,
  },
  {
    slug: 'one-net-worth-four-currencies',
    title: 'One net worth, four currencies: adding up £, $, GH₵ and ₦ | WorthWise',
    description: "How to add up money in pounds, dollars, cedis and naira: keep each account in its own currency, convert at one day's rate, and see what the rates did.",
    heading: 'One net worth, four currencies: adding up £, $, GH₵ and ₦',
    summary: 'Keep each account in its own currency, count everything at one day\'s rate, and split each change into what you did and what the rates did.',
    published: '2026-12-24',
    minutes: 5,
    closing: 'Every currency in its own column. One honest total.',
    next: { path: '/?src=article-currencies', label: 'See how WorthWise works' },
    Body: NetWorthCurrencies,
  },
  {
    slug: 'share-a-family-budget-without-sharing-everything',
    title: 'Share a family budget, keep your own money private | WorthWise',
    description: 'How to share a family budget and keep personal money private: decide what is shared, agree what each person puts in, and talk for ten minutes a month.',
    heading: 'Sharing a family budget without sharing everything',
    summary: 'Decide together what is shared, agree what each person puts in, and look at one page once a month.',
    published: '2026-12-21',
    minutes: 5,
    closing: 'Share the home. Keep the rest your own.',
    next: { path: '/?src=article-sharing', label: 'See how WorthWise works' },
    Body: FamilyBudget,
  },
  {
    slug: 'sending-money-home-to-build-a-house-in-ghana',
    title: 'Building a house in Ghana from abroad: track the money | WorthWise',
    description: 'Sending money home to build a house in Ghana? Record three figures each time, pay by stage and check what is left every week. With an example to copy.',
    heading: 'Sending money home to build a house in Ghana: how to keep track of every cedi',
    summary: 'Three figures to write down each time you send money, and one message a week so both of you see the same figures.',
    published: '2026-12-21',
    minutes: 5,
    closing: 'Keep the house money in one place you can both see.',
    next: { path: '/ghana/?src=article-house', label: 'See WorthWise for Ghanaian families' },
    Body: SendingMoneyHome,
  },
]

export const articleHref = (slug: string): string => `/articles/${slug}/`
