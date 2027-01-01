import { describe, expect, it } from 'vitest'
import { renderToStaticMarkup } from 'react-dom/server'
import { ARTICLE_META } from '@/articles/meta'
import { ARTICLES } from '@/articles'
import { HomeArticles, pickArticles } from '../HomeArticles'

describe('pickArticles', () => {
  it("puts the country's own articles first, then the newest others", () => {
    const ghana = pickArticles('/ghana')
    expect(ghana).toHaveLength(3)
    expect(ghana.map((a) => a.slug).slice(0, 2)).toEqual([
      'susu-and-ajo-records-everyone-trusts',
      'sending-money-home-to-build-a-house-in-ghana',
    ])
    expect(ghana[2].slug).toBe('separate-books-for-a-family-business')
    // India: its English article, then the newest Hinglish ones; Hinglish never shows on another country's page
    expect(pickArticles('/india').map((a) => a.slug)).toEqual([
      'fd-and-rd-maturity-dates', 'salary-ka-hisab-kaise-rakhe', 'ghar-ka-budget-kaise-banaye'])
    for (const c of ['/ghana', '/nigeria']) expect(pickArticles(c, 20).some((a) => a.lang === 'hi-Latn'), c).toBe(false)
    expect(pickArticles('/nigeria').map((a) => a.slug)).toEqual([
      'naira-and-dollar-accounts-one-total', 'separate-books-for-a-family-business', 'what-your-family-should-know-about-your-money'])
  })
})

describe('HomeArticles', () => {
  it('links each article and the full list', () => {
    const html = renderToStaticMarkup(<HomeArticles countryPath="/ghana" />)
    const links = [...html.matchAll(/href="([^"]+)"/g)].map((m) => m[1])
    expect(links).toContain('/articles/susu-and-ajo-records-everyone-trusts/')
    expect(links).toContain('/articles/')
  })
})

it('every article has its text', () => {
  expect(ARTICLES.every((a) => typeof a.Body === 'function')).toBe(true)
  expect(ARTICLES).toHaveLength(ARTICLE_META.length)
})
