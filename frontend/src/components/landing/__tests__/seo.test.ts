import { existsSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { AUDIENCES, publicHref, resolvePublicPath, type Audience } from '../audiences'
import { SITE, articleHead, articlesHead, bootGuard, headTags, pageLang, robotsTxt, sitemapXml } from '../seo'
import { LEGAL_UPDATED } from '@/legal/paths'
import { ARTICLES, articleHref as publicArticle } from '@/articles'
import { CONTACT_EMAIL, OPERATOR } from '@/legal/paths'
import { isNomineeAddress } from '@/lib/nominee'
import { startsReady } from '@/lib/boot'

const pages = Object.keys(AUDIENCES) as Audience[]

describe('public page addresses', () => {
  it('end in a slash, the address the server gives them, and still find their page', () => {
    expect(publicHref('/')).toBe('/')
    expect(publicHref('/ghana')).toBe('/ghana/')
    for (const a of pages) expect(resolvePublicPath(publicHref(AUDIENCES[a].path)).audience).toBe(a)
  })
  it('keeps an emailed nominee link working with or without the slash', () => {
    expect(isNomineeAddress('/nominee')).toBe(true)
    expect(isNomineeAddress('/nominee/')).toBe(true)
    expect(isNomineeAddress('/')).toBe(false)
    expect(isNomineeAddress('/nominees')).toBe(false)
  })
})

describe('search and sharing tags', () => {
  it('gives every page its own title, address and preview picture', () => {
    for (const a of pages) {
      const head = headTags(a)
      const url = SITE + publicHref(AUDIENCES[a].path)
      expect(head).toContain(`<link rel="canonical" href="${url}" />`)
      expect(head).toContain(`<meta property="og:url" content="${url}" />`)
      expect(head).toContain(`<meta property="og:image" content="${SITE}/og/${a}.png" />`)
      expect(head.match(/<title>/g)).toHaveLength(1)
      expect(existsSync(resolve(__dirname, `../../../../public/og/${a}.png`)), a).toBe(true)
    }
  })
  it('keeps descriptions short enough to show whole in search results', () => {
    for (const a of pages) {
      expect(AUDIENCES[a].title.length, a).toBeLessThanOrEqual(70)
      expect(AUDIENCES[a].description.length, a).toBeLessThanOrEqual(160)
      expect(AUDIENCES[a].description.length, a).toBeGreaterThan(70)
    }
  })
  it('names each country page, the general page and the Hindi page as alternatives of each other', () => {
    for (const a of ['home', 'ghana', 'nigeria', 'india'] as Audience[]) {
      for (const lang of ['x-default', 'en-GH', 'en-NG', 'en-IN', 'hi-IN']) expect(headTags(a)).toContain(`hreflang="${lang}"`)
    }
    expect(headTags('india')).toContain(`<link rel="alternate" hreflang="hi-IN" href="${SITE}/hi/" />`)
    expect(headTags('family-business')).not.toContain('hreflang')
  })
  it('pairs the nominee page with its Hindi twin, both ways', () => {
    const head = headTags('nominee')
    expect(head).toContain(`<link rel="alternate" hreflang="en" href="${SITE}/nominee/" />`)
    expect(head).toContain(`<link rel="alternate" hreflang="hi-IN" href="${SITE}/hi/nominee/" />`)
    expect(head).toContain(`<link rel="alternate" hreflang="x-default" href="${SITE}/nominee/" />`)
    expect(head.match(/hreflang=/g)).toHaveLength(3)
  })
  it('gives the India page its visible questions as a FAQ description too', () => {
    const blocks = [...headTags('india').matchAll(/ld\+json">(.*?)<\/script>/gs)].map((m) => JSON.parse(m[1]))
    const faq = blocks.find((b) => b['@type'] === 'FAQPage')!
    expect(faq.mainEntity).toHaveLength(7)
    expect(faq.mainEntity[0].acceptedAnswer.text.length).toBeGreaterThan(20)
    expect(blocks.find((b) => b['@type'] === 'BreadcrumbList')).toBeUndefined()
  })
  it('describes the app in valid structured data, and claims no ratings', () => {
    const json = /<script type="application\/ld\+json">(.*?)<\/script>/s.exec(headTags('home'))![1]
    const data = JSON.parse(json)
    expect(data['@graph'].map((n: { '@type': string }) => n['@type'])).toEqual(['Organization', 'WebSite', 'WebApplication'])
    expect(json).not.toMatch(/aggregateRating|review/i)
  })
  it('names Fusion Corporation as the organisation, with the same details as the legal pages', () => {
    const json = /<script type="application\/ld\+json">(.*?)<\/script>/s.exec(headTags('home'))![1]
    const [org, site, app] = JSON.parse(json)['@graph']
    expect(org).toMatchObject({ name: 'Fusion Corporation', url: `${SITE}/`, email: CONTACT_EMAIL })
    expect(org.address).toMatchObject({ '@type': 'PostalAddress', addressLocality: 'Vadodara', addressRegion: 'Gujarat', addressCountry: 'IN' })
    expect(OPERATOR).toBe(`${org.name}, ${org.address.addressLocality}`)
    expect(org.brand.map((b: { name: string }) => b.name)).toEqual(['CountPanda', 'MarketYantra'])
    expect(site.publisher).toEqual({ '@id': org['@id'] })
    expect(app.publisher).toEqual({ '@id': org['@id'] })
    expect(json).not.toContain('www.')
  })
  it('credits articles to Fusion Corporation', () => {
    const blocks = [...articleHead(ARTICLES[0]).matchAll(/ld\+json">(.*?)<\/script>/gs)].map((m) => JSON.parse(m[1]))
    const data = blocks.find((b) => b['@type'] === 'Article')!
    expect(data.author.name).toBe('Fusion Corporation')
    expect(data.publisher.name).toBe('Fusion Corporation')
  })
  it('gives each country page its own language code', () => {
    expect(pageLang('india')).toBe('en-IN')
    expect(pageLang('ghana')).toBe('en-GH')
    expect(pageLang('nigeria')).toBe('en-NG')
    expect(pageLang('home')).toBe('en')
    expect(pageLang('nominee')).toBe('en')
  })
  it('describes the maker and the app on every public page, in that page\'s language and currency', () => {
    const graph = (head: string) => JSON.parse(/<script type="application\/ld\+json">(.*?)<\/script>/s.exec(head)![1])['@graph']
    for (const a of pages) {
      const g = graph(headTags(a))
      expect(g.map((n: { '@type': string }) => n['@type'])).toEqual(['Organization', 'WebSite', 'WebApplication'])
      expect(g[2].inLanguage).toBe(pageLang(a))
      expect(g[2].offers.priceCurrency).toBe(a === 'india' ? 'INR' : 'USD')
    }
    expect(graph(articlesHead())[0]['@type']).toBe('Organization')
    expect(graph(articleHead(ARTICLES[0]))[0]['@type']).toBe('Organization')
  })
  it('gives an article a breadcrumb trail: home, articles, the article', () => {
    const head = articleHead(ARTICLES[0])
    const scripts = [...head.matchAll(/<script type="application\/ld\+json">(.*?)<\/script>/gs)].map((m) => JSON.parse(m[1]))
    const crumbs = scripts.find((d) => d['@type'] === 'BreadcrumbList')!
    expect(crumbs.itemListElement.map((i: { position: number; name: string; item: string }) => [i.position, i.name, i.item])).toEqual([
      [1, 'CountPanda', `${SITE}/`], [2, 'Articles', `${SITE}/articles/`], [3, ARTICLES[0].heading, SITE + publicArticle(ARTICLES[0].slug)],
    ])
  })
  it('tells search engines in the sitemap which pages are the same in another language, and when articles and legal pages changed', () => {
    const xml = sitemapXml()
    expect(xml).toContain('xmlns:xhtml="http://www.w3.org/1999/xhtml"')
    const entry = (u: string) => new RegExp(`<url><loc>${u.replace(/[.]/g, '\\.')}</loc>(.*?)</url>`, 's').exec(xml)![1]
    for (const u of [`${SITE}/`, `${SITE}/india/`]) {
      expect(entry(u)).toContain(`<xhtml:link rel="alternate" hreflang="en-IN" href="${SITE}/india/"/>`)
      expect(entry(u)).toContain(`<xhtml:link rel="alternate" hreflang="x-default" href="${SITE}/"/>`)
    }
    expect(entry(`${SITE}/nominee/`)).toContain(`<xhtml:link rel="alternate" hreflang="hi-IN" href="${SITE}/hi/nominee/"/>`)
    expect(entry(`${SITE}/hi/`)).toContain(`<xhtml:link rel="alternate" hreflang="en-IN" href="${SITE}/india/"/>`)
    expect(entry(`${SITE}/hi/ghar-ka-budget/`)).not.toContain('hreflang')
    expect(entry(`${SITE}/features/`)).not.toContain('hreflang')
    expect(entry(`${SITE}/family-business/`)).not.toContain('hreflang')
    expect(entry(`${SITE}/nominee/`)).not.toContain('lastmod')
    expect(entry(SITE + publicArticle(ARTICLES[0].slug))).toContain(`<lastmod>${ARTICLES[0].updated ?? ARTICLES[0].published}</lastmod>`)
    expect(entry(`${SITE}/privacy/`)).toContain(`<lastmod>${LEGAL_UPDATED}</lastmod>`)
  })
  it('lists every public page in the sitemap, and points robots.txt at it', () => {
    for (const a of pages) expect(sitemapXml()).toContain(`<loc>${SITE}${publicHref(AUDIENCES[a].path)}</loc>`)
    expect(robotsTxt()).toContain(`Sitemap: ${SITE}/sitemap.xml`)
    expect(robotsTxt()).toContain('Disallow: /api/')
  })
})

describe('the ready-made page', () => {
  const run = (path: string, search = '', session: unknown = null, nominee = false) => {
    const classes: string[] = []
    const store = (v: string | null) => ({ getItem: () => v })
    new Function('location', 'localStorage', 'sessionStorage', 'document', bootGuard('/ghana'))(
      { pathname: path, search }, store(session ? JSON.stringify(session) : null), store(nominee ? 'token' : null),
      { documentElement: { classList: { add: (c: string) => classes.push(c) } } },
    )
    return classes.length === 0 // shown
  }
  it('shows at its own address to a visitor who is signed out', () => {
    expect(run('/ghana/')).toBe(true)
    expect(run('/ghana', '?src=insta')).toBe(true)
    expect(run('/ghana/', '', { state: { claims: null } })).toBe(true)
  })
  it('stays hidden for signed-in people, app addresses and links that go straight to sign-in', () => {
    expect(run('/ghana/', '', { state: { claims: { sub: 'x' } } })).toBe(false)
    expect(run('/investments')).toBe(false)
    expect(run('/ghana/', '?signin=1')).toBe(false)
    expect(run('/ghana/', '?token=abcdefghijkl')).toBe(false)
    expect(run('/ghana/', '', null, true)).toBe(false)
  })
})

describe('starting the app', () => {
  it('goes straight to the page when there is nothing to sign in', () => {
    expect(startsReady('/ghana/', '', false, false)).toBe(true)
    expect(startsReady('/', '', true, true)).toBe(true)
  })
  it('waits while a sign-in finishes or a session is renewed', () => {
    expect(startsReady('/callback', '?code=1', false, false)).toBe(false)
    expect(startsReady('/', '?signin=1', false, false)).toBe(false)
    expect(startsReady('/', '', true, false)).toBe(false)
  })
})
