import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { HINDI_PAGES, hindiHead } from '../pages'
import { SITE } from '@/components/landing/seo'

const html = (path: string) => renderToStaticMarkup(createElement(HINDI_PAGES.find((p) => p.path === path)!.Page))
const text = (h: string) => h.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ')

describe('the Hindi pages', () => {
  it('exist at /hi/, /hi/ghar-ka-budget/ and /hi/nominee/, in Hindi, with short titles and full descriptions', () => {
    expect(HINDI_PAGES.map((p) => p.path)).toEqual(['/hi', '/hi/ghar-ka-budget', '/hi/nominee', '/hi/ghar-kharch-ka-hisab', '/hi/udhar-ka-hisab', '/hi/loan-emi-ka-hisab'])
    for (const p of HINDI_PAGES) {
      expect(p.lang).toBe('hi-IN')
      expect(p.title.length, p.path).toBeLessThanOrEqual(62)
      expect(p.description.length, p.path).toBeGreaterThanOrEqual(110)
      expect(p.description.length, p.path).toBeLessThanOrEqual(160)
      expect(/[\u0900-\u097F]/.test(p.title) && /[\u0900-\u097F]/.test(p.heading)).toBe(true)
    }
  })
  it('each has one heading, says plainly that the app itself is in English, and answers 5 to 7 questions', () => {
    for (const p of HINDI_PAGES) {
      const h = html(p.path)
      expect(h.match(/<h1[ >]/g), p.path).toHaveLength(1)
      expect(text(h), p.path).toContain('ऐप अभी अंग्रेज़ी में है')
      const faq = /<section[^>]*id="faq"[^>]*>(.*?)<\/section>/s.exec(h)
      expect(faq, p.path).not.toBeNull()
      const n = (faq![1].match(/<h3[ >]/g) ?? []).length
      expect(n, p.path).toBeGreaterThanOrEqual(5)
      expect(n, p.path).toBeLessThanOrEqual(7)
      expect(h.match(/<h4[ >]/g), p.path).toBeNull()
    }
  })
  it('sends people to the English app with plain links that say where they came from, and offers the English page', () => {
    for (const p of HINDI_PAGES) {
      const h = html(p.path)
      expect(h, p.path).toContain('href="/india/?signup=1&amp;src=page-hi"')
      expect(h, p.path).toContain('href="/india/?signin=1"')
      expect(h, p.path).toMatch(/<a [^>]*hreflang="en[^"]*"[^>]*>English<\/a>/i)
      expect(h, p.path).not.toContain('<button')
    }
    expect(html('/hi')).toContain('href="/hi/ghar-ka-budget/"')
    expect(html('/hi')).toContain('href="/hi/nominee/"')
    expect(html('/hi/nominee')).toContain('href="/nominee/"')
  })
  it('claims nothing the app does not do', () => {
    for (const p of HINDI_PAGES) {
      const t = text(html(p.path))
      expect(t, p.path).not.toMatch(/100%|बैंक से अपने आप|UPI से अपने आप|WhatsApp पर याद|वसीयत की जगह/)
    }
    expect(text(html('/hi/nominee'))).toContain('वसीयत नहीं')
  })
  it('has a head with its own canonical, the Hindi language pairing, the Devanagari font and a FAQ description', () => {
    const home = hindiHead(HINDI_PAGES[0])
    expect(home).toContain(`<link rel="canonical" href="${SITE}/hi/" />`)
    expect(home).toContain(`<link rel="alternate" hreflang="hi-IN" href="${SITE}/hi/" />`)
    expect(home).toContain(`<link rel="alternate" hreflang="en-IN" href="${SITE}/india/" />`)
    expect(home).toContain(`<link rel="alternate" hreflang="x-default" href="${SITE}/" />`)
    expect(home).toContain('<link rel="stylesheet" href="/fonts/devanagari.css" />')
    expect(home).toContain('"inLanguage":"hi-IN"')
    expect(home).toContain('"priceCurrency":"INR"')
    expect(home).toContain('"@type":"FAQPage"')
    const nominee = hindiHead(HINDI_PAGES[2])
    expect(nominee).toContain(`<link rel="alternate" hreflang="en" href="${SITE}/nominee/" />`)
    expect(nominee).toContain(`<link rel="alternate" hreflang="x-default" href="${SITE}/nominee/" />`)
    const budget = hindiHead(HINDI_PAGES[1])
    expect(budget).not.toContain('hreflang')
    expect(budget).toContain('"@type":"BreadcrumbList"')
  })
})
