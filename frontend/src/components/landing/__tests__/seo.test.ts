import { existsSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { AUDIENCES, publicHref, resolvePublicPath, type Audience } from '../audiences'
import { SITE, articleHead, bootGuard, headTags, robotsTxt, sitemapXml } from '../seo'
import { ARTICLES } from '@/articles'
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
  it('names each country page and the general page as alternatives of each other', () => {
    for (const a of ['home', 'ghana', 'nigeria', 'india'] as Audience[]) {
      for (const lang of ['x-default', 'en-GH', 'en-NG', 'en-IN']) expect(headTags(a)).toContain(`hreflang="${lang}"`)
    }
    expect(headTags('nominee')).not.toContain('hreflang')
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
    const json = /<script type="application\/ld\+json">(.*?)<\/script>/s.exec(articleHead(ARTICLES[0]))![1]
    const data = JSON.parse(json)
    expect(data.author.name).toBe('Fusion Corporation')
    expect(data.publisher.name).toBe('Fusion Corporation')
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
