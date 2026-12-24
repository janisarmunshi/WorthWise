import type { Article } from './types'
import { NairaDollar } from './NairaDollar'
import { GroupSavings } from './GroupSavings'
import { FamilyBusinessBooks } from './FamilyBusinessBooks'
import { DepositDates } from './DepositDates'
import { FamilyBudget } from './FamilyBudget'
import { FamilyChecklist } from './FamilyChecklist'
import { NetWorthCurrencies } from './NetWorthCurrencies'
import { SendingMoneyHome } from './SendingMoneyHome'

/** Newest first. Each one also needs a preview picture: add it to scripts/og-cards.mjs. */
export const ARTICLES: Article[] = [
  {
    slug: 'separate-books-for-a-family-business',
    title: 'Separate books for a family business and the family | WorthWise',
    description: 'Keep separate books for each part of a family business and for the family: record money moving as money moving, and give each person the right access.',
    heading: 'Shop, warehouse, family: separate books for a family business',
    summary: 'One book for each part of the business and one for the family, money moving recorded as money moving, and each person seeing what they run.',
    published: '2026-12-24',
    minutes: 5,
    closing: "One book for each part. The family's share in plain sight.",
    next: { path: '/family-business/?src=article-business', label: 'See WorthWise for family businesses' },
    Body: FamilyBusinessBooks,
  },
  {
    slug: 'susu-and-ajo-records-everyone-trusts',
    title: 'Susu and ajo records everyone trusts | WorthWise',
    description: 'How a susu, ajo or esusu group keeps a record everyone trusts: what to write down, rules that keep it fair, and a month to copy.',
    heading: 'Keeping susu and ajo records everyone trusts',
    summary: 'Every payment written down the same day, by one named person, where every member can see it, and corrected in the open.',
    published: '2026-12-24',
    minutes: 5,
    closing: 'One record, written the same day, seen by everyone.',
    next: { path: '/ghana/?src=article-susu', label: 'See WorthWise for Ghanaian families' },
    Body: GroupSavings,
  },
  {
    slug: 'naira-and-dollar-accounts-one-total',
    title: 'Naira and dollar accounts: how to see one honest total | WorthWise',
    description: 'Keep naira and dollar accounts in their own currency, convert at a rate you can really get, and read the total both ways. With a worked example.',
    heading: 'Naira and dollar accounts: how to see one honest total',
    summary: 'Count at one rate you could really get, and look at the total in both currencies: when they disagree, the rate moved, not your savings.',
    published: '2026-12-24',
    minutes: 5,
    closing: 'Dollars in dollars, naira in naira. One honest total.',
    next: { path: '/nigeria/?src=article-naira', label: 'See WorthWise for Nigerian families' },
    Body: NairaDollar,
  },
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
