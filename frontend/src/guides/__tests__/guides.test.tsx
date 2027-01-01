import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { GUIDE_PAGES, guideHead } from '../pages'
import { GUIDE_META, isGuidePath } from '../registry'
import { LENT, LOAN, NRI, lentOwed, loanAfterYear, loanPrepaid, nriTotal } from '../examples'
import { HOUSEHOLD, householdTotal } from '@/hi/content'
import { SITE, sitemapXml } from '@/components/landing/seo'

const page = (path: string) => GUIDE_PAGES.find((p) => p.path === path)!
const html = (path: string) => renderToStaticMarkup(createElement(page(path).Page))
const text = (h: string) => h.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ')
const NEW = ['/india/nri-family-finance', '/india/loan-emi-tracker', '/india/money-lent-tracker', '/hi/ghar-kharch-ka-hisab', '/hi/udhar-ka-hisab', '/hi/loan-emi-ka-hisab']

describe('the guide pages', () => {
  it('include the six Phase 5 pages, each with its own title, description, language and preview picture', () => {
    for (const p of NEW) expect(GUIDE_META.map((g) => g.path), p).toContain(p)
    for (const g of GUIDE_META) {
      expect(g.title.length, g.path).toBeLessThanOrEqual(62)
      expect(g.description.length, g.path).toBeGreaterThanOrEqual(110)
      expect(g.description.length, g.path).toBeLessThanOrEqual(160)
      expect(g.lang, g.path).toBe(g.path.startsWith('/hi') ? 'hi-IN' : 'en-IN')
    }
    expect(new Set(GUIDE_META.map((g) => g.title)).size).toBe(GUIDE_META.length)
    expect(isGuidePath('/india/loan-emi-tracker')).toBe(true)
    expect(isGuidePath('/india')).toBe(false)
  })
  it('each new page has one heading, a visible trail, 5 to 7 questions, plain sign-up links and no buttons', () => {
    for (const p of NEW) {
      const h = html(p)
      expect(h.match(/<h1[ >]/g), p).toHaveLength(1)
      expect(h, p).toContain('aria-label="Breadcrumb"')
      const faq = /<section[^>]*id="faq"[^>]*>(.*?)<\/section>/s.exec(h)![1]
      const n = (faq.match(/<h3[ >]/g) ?? []).length
      expect(n, p).toBeGreaterThanOrEqual(5)
      expect(n, p).toBeLessThanOrEqual(7)
      expect(h, p).toMatch(/href="\/india\/\?signup=1&amp;src=page-[a-z-]+"/)
      expect(h, p).toContain('href="/india/?signin=1"')
      expect(h, p).not.toContain('<button')
    }
  })
  it('the Hindi pages say the app is in English; the English ones link to their Hindi twins', () => {
    for (const p of NEW.filter((x) => x.startsWith('/hi'))) expect(text(html(p)), p).toContain('ऐप अभी अंग्रेज़ी में है')
    expect(html('/india/loan-emi-tracker')).toMatch(/<a [^>]*href="\/hi\/loan-emi-ka-hisab\/"[^>]*>हिन्दी<\/a>/i)
    expect(html('/india/money-lent-tracker')).toMatch(/<a [^>]*href="\/hi\/udhar-ka-hisab\/"[^>]*>हिन्दी<\/a>/i)
    expect(html('/hi/udhar-ka-hisab')).toMatch(/<a [^>]*href="\/india\/money-lent-tracker\/"[^>]*>English<\/a>/i)
  })
  it('pairs true equivalents both ways in the head and the sitemap, and leaves the rest alone', () => {
    const loanEn = guideHead(page('/india/loan-emi-tracker'))
    expect(loanEn).toContain(`<link rel="alternate" hreflang="en-IN" href="${SITE}/india/loan-emi-tracker/" />`)
    expect(loanEn).toContain(`<link rel="alternate" hreflang="hi-IN" href="${SITE}/hi/loan-emi-ka-hisab/" />`)
    expect(loanEn).toContain(`<link rel="alternate" hreflang="x-default" href="${SITE}/india/loan-emi-tracker/" />`)
    const loanHi = guideHead(page('/hi/loan-emi-ka-hisab'))
    expect(loanHi).toContain(`<link rel="alternate" hreflang="en-IN" href="${SITE}/india/loan-emi-tracker/" />`)
    expect(loanHi).toContain('href="/fonts/devanagari.css"')
    expect(loanEn).not.toContain('devanagari')
    expect(guideHead(page('/india/nri-family-finance'))).not.toContain('hreflang')
    expect(guideHead(page('/hi/ghar-kharch-ka-hisab'))).not.toContain('hreflang')
    expect(loanEn).toContain('"priceCurrency":"INR"')
    expect(loanEn).toContain('"@type":"BreadcrumbList"')
    const xml = sitemapXml()
    for (const p of NEW) expect(xml).toContain(`<loc>${SITE}${p}/</loc>`)
  })
  it('uses example figures that add up, the same on the English and Hindi pages', () => {
    // a ₹30 lakh loan at 8.5% for 20 years, worked the way the app works it: monthly rate, rounded to paise
    expect(LOAN.emi).toBe(26034.7)
    expect(LOAN.firstInterest).toBe(21250)
    expect(Math.round(LOAN.firstPrincipal)).toBe(4785)
    expect(Math.round(loanAfterYear().owed)).toBe(2940293)
    const pre = loanPrepaid()
    expect([pre.monthsBefore, pre.monthsAfter, pre.monthsSooner]).toEqual([228, 194, 34])
    expect(Math.round(pre.newEmi)).toBe(24264)
    expect(Math.round(pre.interestSaved / 1000)).toBe(688)
    for (const p of ['/india/loan-emi-tracker', '/hi/loan-emi-ka-hisab']) {
      for (const shown of ['₹26,035', '₹21,250', '₹4,785', '₹29,40,293', '₹24,264']) expect(text(html(p)), `${p} ${shown}`).toContain(shown)
    }
    // money lent: ₹40,000, two part payments
    expect(lentOwed()).toBe(25000)
    expect(LENT.paid.map((x) => x.amount)).toEqual([10000, 5000])
    for (const p of ['/india/money-lent-tracker', '/hi/udhar-ka-hisab']) expect(text(html(p)), p).toContain('₹25,000')
    // an NRI family at example rates: one total in rupees
    expect(nriTotal()).toBe(237000)
    expect(NRI.rates).toEqual({ AED: 23, USD: 84 })
    expect(text(html('/india/nri-family-finance'))).toContain('₹2,37,000')
    // a month of household spending
    expect(householdTotal()).toBe(35000)
    expect(HOUSEHOLD.length).toBeLessThanOrEqual(10)
    expect(text(html('/hi/ghar-kharch-ka-hisab'))).toContain('₹35,000')
  })
  it('claims nothing the app does not do', () => {
    for (const p of NEW) {
      const t = text(html(p))
      expect(t, p).not.toMatch(/100%|bank-level|automatically from your bank|UPI से अपने आप|WhatsApp पर याद दिला|reminders on WhatsApp/i)
    }
    expect(text(html('/india/money-lent-tracker'))).toContain('WhatsApp reminders are not available yet')
    expect(text(html('/hi/udhar-ka-hisab'))).toContain('WhatsApp से याद दिलाना अभी उपलब्ध नहीं है')
  })
})
