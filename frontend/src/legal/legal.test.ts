import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { SITE, sitemapXml } from '@/components/landing/seo'
import { ArticlesIndex } from '@/articles/ArticlePages'
import { LEGAL_PAGES, legalHead } from './pages'

const text = (html: string) => html.replace(/<[^>]*>/g, ' ').replace(/&#x27;|&apos;/g, "'").replace(/\s+/g, ' ')

describe('privacy notice and terms', () => {
  it.each(LEGAL_PAGES)('$path is ready to publish', (p) => {
    const html = renderToStaticMarkup(createElement(p.Page))
    expect(html.match(/<h1[ >]/g)).toHaveLength(1)
    expect(html).not.toContain('<button')  // plain pages: no script to answer one
    const words = text(html)
    for (const must of ['Fusion Corporation', 'Vadodara', 'contribute@marketyantra.com', 'Last updated']) expect(words).toContain(must)
    expect(sitemapXml()).toContain(`<loc>${SITE}${p.path}/</loc>`)
    const head = legalHead(p)
    expect(head.match(/<title>/g)).toHaveLength(1)
    expect(head).toContain(`<link rel="canonical" href="${SITE}${p.path}/" />`)
  })

  it('the terms carry the disclaimer, Indian law and Vadodara courts', () => {
    const terms = text(renderToStaticMarkup(createElement(LEGAL_PAGES.find((p) => p.path === '/terms')!.Page)))
    for (const must of ['may have bugs', 'cyberattack', 'impersonation', 'phishing', 'not a bank', 'laws of India', 'courts in Vadodara']) {
      expect(terms).toContain(must)
    }
  })

  it('the privacy notice says what is collected and who can see it, as the app works today', () => {
    const privacy = text(renderToStaticMarkup(createElement(LEGAL_PAGES.find((p) => p.path === '/privacy')!.Page)))
    for (const must of ['last 4 digits', 'no cookies', 'administrator', 'encrypted', 'not separately encrypted', 'mail.marketyantra.com', '18', 'Digital Personal Data Protection Act']) {
      expect(privacy).toContain(must)
    }
    expect(privacy).not.toMatch(/nightly|daily backup/i)  // no regular backups run yet
  })

  it('every public page footer links to both', () => {
    const footer = renderToStaticMarkup(createElement(ArticlesIndex))
    expect(footer).toContain('href="/privacy/"')
    expect(footer).toContain('href="/terms/"')
    expect(text(footer)).toContain('may have bugs')
  })
})

describe('in the app', () => {
  it('Profile links to both pages', async () => {
    const { AppLegalLinks } = await import('./LegalLinks')
    const html = renderToStaticMarkup(createElement(AppLegalLinks))
    expect(html).toContain('href="/terms/"')
    expect(html).toContain('href="/privacy/"')
  })
})
