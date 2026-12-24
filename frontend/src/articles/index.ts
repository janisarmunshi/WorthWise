import type { ComponentType } from 'react'
import type { Article } from './types'
import { ARTICLE_META } from './meta'
import { NairaDollar } from './NairaDollar'
import { GroupSavings } from './GroupSavings'
import { FamilyBusinessBooks } from './FamilyBusinessBooks'
import { DepositDates } from './DepositDates'
import { FamilyBudget } from './FamilyBudget'
import { FamilyChecklist } from './FamilyChecklist'
import { NetWorthCurrencies } from './NetWorthCurrencies'
import { SendingMoneyHome } from './SendingMoneyHome'

export { articleHref } from './meta'

const BODIES: Record<string, ComponentType> = {
  'separate-books-for-a-family-business': FamilyBusinessBooks,
  'susu-and-ajo-records-everyone-trusts': GroupSavings,
  'naira-and-dollar-accounts-one-total': NairaDollar,
  'fd-and-rd-maturity-dates': DepositDates,
  'what-your-family-should-know-about-your-money': FamilyChecklist,
  'one-net-worth-four-currencies': NetWorthCurrencies,
  'share-a-family-budget-without-sharing-everything': FamilyBudget,
  'sending-money-home-to-build-a-house-in-ghana': SendingMoneyHome,
}

/** Newest first, with their text. Each one also needs a preview picture: add it to scripts/og-cards.mjs. */
export const ARTICLES: Article[] = ARTICLE_META.map((m) => ({ ...m, Body: BODIES[m.slug] }))
