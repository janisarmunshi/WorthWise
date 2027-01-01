import { existsSync } from 'node:fs'
import { resolve } from 'node:path'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { SITE, articleHead, sitemapXml } from '@/components/landing/seo'
import { resolvePublicPath } from '@/components/landing/audiences'
import { isGuidePath } from '@/guides/registry'
import { articles } from '@/prerender'
import { sourceFrom } from '@/lib/signupSource'
import { ARTICLES, articleHref } from '.'
import { ArticlePage, ArticlesIndex } from './ArticlePages'
import { HOME, SHARES } from './FamilyBudget'
import { LEFT, SENT, SPENT } from './SendingMoneyHome'
import { DOLLARS, DOLLARS_LATER, NAIRA, NAIRA_LATER } from './NairaDollar'
import { COLLECTED, MEMBERS, MONTH, POT, SHARE } from './GroupSavings'
import { BUSINESS_PROFIT, LEFT_IN_BUSINESS, SHOP_PROFIT, TAKEN_HOME, WAREHOUSE_COST } from './FamilyBusinessBooks'
import { DEPOSITS, PUT_IN } from './DepositDates'
import { OWE, OWN, RAVI } from './FamilyChecklist'
import { ACCOUNTS, RATE_COST, SAVED_LATER, TOTAL, TOTAL_LATER, TRANSFER_COST } from './NetWorthCurrencies'
import { DAILY_BY_20, FIXED_TOTAL, LEFT_FOR_MONTH, LEFT_ON_20, ODD_BY_20, PER_DAY, SALARY } from './SalaryKaHisab'
import { ACTUAL_TOTAL, CUSHION, CUSHION_LEFT, INCOME, PLAN_TOTAL } from './GharKaBudget'
import { INSTALMENTS } from './UdharWapas'
import { OWES, OWNS, VIKRAM } from './FamilyKoJankari'
import { HI_BUDGET } from '@/hi/content'
import { lentOwed } from '@/guides/examples'

describe('article tables on a phone', () => {
  it('every table sits in a box that scrolls sideways instead of widening the page', () => {
    for (const a of ARTICLES) {
      const html = renderToStaticMarkup(createElement(ArticlePage, { article: a }))
      const tables = html.match(/<table/g)?.length ?? 0
      const wrapped = html.match(/<div class="table-scroll"><table/g)?.length ?? 0
      expect(wrapped, a.slug).toBe(tables)
    }
    expect(ARTICLES.some((a) => /<table/.test(renderToStaticMarkup(createElement(ArticlePage, { article: a }))))).toBe(true)
  })
})

describe('articles', () => {
  it.each(ARTICLES)('$slug is ready to publish', (a) => {
    expect(a.slug).toMatch(/^[a-z0-9-]+$/)
    expect(a.title.length).toBeLessThanOrEqual(70)
    expect(a.description.length).toBeLessThanOrEqual(160)
    expect(existsSync(resolve(__dirname, `../../public/og/${a.slug}.png`))).toBe(true)
    expect(sitemapXml()).toContain(`<loc>${SITE}${articleHref(a.slug)}</loc>`)
    const blocks = [...articleHead(a).matchAll(/ld\+json">(.*?)<\/script>/gs)].map((m) => JSON.parse(m[1]))
    const data = blocks.find((b) => b['@type'] === 'Article')
    expect(data).toMatchObject({ '@type': 'Article', headline: a.heading, datePublished: a.published })
    // the closing button opens a real public page, and tells us which article brought the visitor
    const next = new URL(a.next.path, SITE)
    if (next.pathname !== '/') expect(resolvePublicPath(next.pathname).audience !== 'home' || isGuidePath(next.pathname), next.pathname).toBe(true)
    expect(sourceFrom(next.search)).toMatch(/^article-/)
    // no buttons: these pages have no script to answer them
    const html = renderToStaticMarkup(createElement(ArticlePage, { article: a }))
    expect(html).not.toContain('<button')
    const words = html.replace(/<[^>]*>/g, ' ').split(/\s+/).length
    expect(words).toBeGreaterThan(700)
    expect(words).toBeLessThan(1400)
  })
  it('marks the Hinglish articles as Hindi in Latin letters, on the page and in the head, with no language pairs', () => {
    const hinglish = ARTICLES.filter((a) => a.lang === 'hi-Latn')
    expect(hinglish.map((a) => a.slug)).toEqual(['salary-ka-hisab-kaise-rakhe', 'ghar-ka-budget-kaise-banaye', 'udhar-diya-paisa-wapas-kaise-mange', 'family-ko-paise-ki-jankari'])
    for (const a of hinglish) {
      expect(articles().find((p) => p.path === articleHref(a.slug))!.lang).toBe('hi-Latn')
      expect(articleHead(a)).toContain('"inLanguage":"hi-Latn"')
      expect(articleHead(a)).not.toContain('hreflang')
      expect(renderToStaticMarkup(createElement(ArticlePage, { article: a })).replace(/<[^>]*>/g, ' ')).toContain('App abhi English mein hai')
    }
  })
  it('lists every article', () => {
    const html = renderToStaticMarkup(createElement(ArticlesIndex))
    for (const a of ARTICLES) expect(html).toContain(`href="${articleHref(a.slug)}"`)
  })
  it('uses example figures that add up', () => {
    const total = (v: number[]) => v.reduce((x, y) => x + y, 0)
    expect(total(SENT.map((r) => r.cedis)) - total(SPENT.map((r) => r.cedis))).toBe(LEFT)
    expect([total(SENT.map((r) => r.pounds)), total(SENT.map((r) => r.cedis)), total(SPENT.map((r) => r.cedis))]).toEqual([4500, 87800, 78000]) // also on the preview picture
    // the family budget: the shares cover the plan, in the 6 to 4 proportion of their pay
    expect([total(HOME.map((r) => r.plan)), total(HOME.map((r) => r.spent)), total(SHARES.map((r) => r.share))]).toEqual([2800, 2820, 2800])
    for (const r of SHARES) expect(r.share / 2800).toBeCloseTo(r.pay / total(SHARES.map((x) => x.pay)))
    // four currencies: whole pounds everywhere, and the month's change is the saving less what the cedi cost
    expect([TOTAL, TOTAL_LATER, RATE_COST, TRANSFER_COST]).toEqual([13000, 12900, 500, 25]) // also on the preview picture
    expect(TOTAL_LATER - TOTAL).toBe(SAVED_LATER - RATE_COST)
    expect(ACCOUNTS.map((a) => a.cur)).toEqual(['GBP', 'USD', 'GHS', 'NGN'])
    // the checklist: what Ravi owns and owes, without the insurance cover
    expect([OWN, OWE]).toEqual([7700000, 2000000]) // also on the preview picture
    expect(RAVI.filter((r) => r.kind === 'owe').map((r) => r.what)).toEqual(['Home loan'])
    // the deposits: soonest first, and the total put in
    const dates = DEPOSITS.map((d) => d.matures)
    expect([...dates].sort()).toEqual(dates)
    expect(PUT_IN).toBe(1240000)
    // naira and dollars: richer in one, poorer in the other, with nothing saved or spent
    expect([NAIRA, NAIRA_LATER, DOLLARS, DOLLARS_LATER]).toEqual([10500000, 11700000, 7000, 6500])
    // the susu: one line per member, the pot is everyone's share, and Yaw's part payment explains the gap
    expect(MONTH.map((r) => r.who)).toEqual([...MEMBERS])
    expect([POT, COLLECTED, POT - COLLECTED]).toEqual([3000, 2800, 200])
    expect(MONTH.filter((r) => r.paid !== SHARE).map((r) => r.who)).toEqual(['Yaw'])
    // the family business: shop profit less the warehouse, and what the family took home
    expect([SHOP_PROFIT, WAREHOUSE_COST, BUSINESS_PROFIT, TAKEN_HOME, LEFT_IN_BUSINESS]).toEqual([18000, 6000, 12000, 8000, 4000]) // also on the preview picture
    // the salary: fixed costs first, what is left for 30 days, and what was left on the 20th
    expect([SALARY, FIXED_TOTAL, LEFT_FOR_MONTH, PER_DAY]).toEqual([62000, 36700, 25300, 843])
    expect(LEFT_FOR_MONTH - DAILY_BY_20 - ODD_BY_20).toBe(LEFT_ON_20)
    expect(LEFT_ON_20).toBe(1200)
    // the budget: the plan leaves a cushion, the month went over by less than it (same plan as /hi/ghar-ka-budget/)
    expect([INCOME, PLAN_TOTAL, CUSHION, ACTUAL_TOTAL, CUSHION_LEFT]).toEqual([85000, 75000, 10000, 77100, 7900])
    expect(HI_BUDGET.description).toContain('₹85,000')
    // money lent: the instalments cover exactly what is left (same loan as /india/money-lent-tracker/)
    expect(INSTALMENTS.reduce((t, x) => t + x, 0)).toBe(lentOwed())
    // the checklist: insurance cover is listed, not added
    expect([OWNS, OWES]).toEqual([2860000, 210000])
    expect(VIKRAM.filter((r) => r.kind === 'cover')).toHaveLength(1)
  })
})
