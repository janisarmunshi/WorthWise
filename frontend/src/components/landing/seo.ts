/** What search engines and link previews read: written into each public page when the site is built. */
import { ARTICLES, articleHref } from '@/articles'
import { CITY, COMPANY, CONTACT_EMAIL, LEGAL_PATHS } from '@/legal/paths'
import type { Article } from '@/articles/types'
import { AUDIENCES, countryFor, publicHref, type Audience } from './audiences'

export const SITE = 'https://countpanda.com'

const PAGES = Object.keys(AUDIENCES) as Audience[]
const LANGUAGES: [string, Audience][] = [['x-default', 'home'], ['en-GH', 'ghana'], ['en-NG', 'nigeria'], ['en-IN', 'india']]
const urlOf = (a: Audience) => SITE + publicHref(AUDIENCES[a].path)
const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;')

/** Who makes CountPanda: the same details the privacy and terms pages give (OPERATOR, CONTACT_EMAIL). */
const MAKER = {
  '@type': 'Organization', name: COMPANY, url: `${SITE}/`, email: CONTACT_EMAIL,
  address: { '@type': 'PostalAddress', addressLocality: CITY, addressRegion: 'Gujarat', addressCountry: 'IN' },
}

const structuredData = () => ({
  '@context': 'https://schema.org',
  '@graph': [
    { ...MAKER, '@id': `${SITE}/#maker`, brand: [{ '@type': 'Brand', name: 'CountPanda' }, { '@type': 'Brand', name: 'MarketYantra' }] },
    { '@type': 'WebSite', '@id': `${SITE}/#site`, name: 'CountPanda', url: `${SITE}/`, inLanguage: 'en', publisher: { '@id': `${SITE}/#maker` } },
    {
      '@type': 'WebApplication', name: 'CountPanda', url: `${SITE}/`, description: AUDIENCES.home.description,
      applicationCategory: 'FinanceApplication', operatingSystem: 'Any', browserRequirements: 'Requires JavaScript',
      isAccessibleForFree: true, offers: { '@type': 'Offer', price: '0', priceCurrency: 'USD' }, publisher: { '@id': `${SITE}/#maker` },
    },
  ],
})

const ld = (data: object) => `<script type="application/ld+json">${JSON.stringify(data).replace(/</g, '\\u003c')}</script>`

export function basicTags(page: { title: string; description: string; url: string; image: string; type: 'website' | 'article' }): string[] {
  const { url } = page
  const title = esc(page.title)
  const description = esc(page.description)
  return [
    `<title>${title}</title>`,
    `<meta name="description" content="${description}" />`,
    `<link rel="canonical" href="${url}" />`,
    `<meta property="og:type" content="${page.type}" />`,
    '<meta property="og:site_name" content="CountPanda" />',
    `<meta property="og:title" content="${title}" />`,
    `<meta property="og:description" content="${description}" />`,
    `<meta property="og:url" content="${url}" />`,
    `<meta property="og:image" content="${SITE}/og/${page.image}.png" />`,
    '<meta property="og:image:width" content="1200" />',
    '<meta property="og:image:height" content="630" />',
    `<meta property="og:image:alt" content="${title}" />`,
    '<meta name="twitter:card" content="summary_large_image" />',
  ]
}

/** The tags of one public page's <head>, its title included. */
export function headTags(a: Audience): string {
  const tags = basicTags({ ...AUDIENCES[a], url: urlOf(a), image: a, type: 'website' })
  if (a === 'home' || countryFor(a)) {
    for (const [lang, target] of LANGUAGES) tags.push(`<link rel="alternate" hreflang="${lang}" href="${urlOf(target)}" />`)
  }
  if (a === 'home') tags.push(ld(structuredData()))
  return tags.join('\n    ')
}

export function articleHead(a: Article): string {
  const url = SITE + articleHref(a.slug)
  const maker = { '@type': 'Organization', name: MAKER.name, url: MAKER.url }
  return [
    ...basicTags({ ...a, url, image: a.slug, type: 'article' }),
    `<meta property="article:published_time" content="${a.published}" />`,
    ld({
      '@context': 'https://schema.org', '@type': 'Article', headline: a.heading, description: a.description, datePublished: a.published,
      image: `${SITE}/og/${a.slug}.png`, mainEntityOfPage: url, author: maker, publisher: maker, inLanguage: 'en',
    }),
  ].join('\n    ')
}

export const articlesHead = (): string => basicTags({
  title: 'Articles on family money across countries | CountPanda',
  description: 'Practical articles for families who earn in one country and build in another: sending money home, keeping records together, and sharing without arguments.',
  url: `${SITE}/articles/`, image: 'home', type: 'website',
}).join('\n    ')

/** Runs before the first paint. The ready-made page is for signed-out visitors at its own address; everyone
 * else (signed in, an app address, a sign-in or nominee link) sees nothing until the app has started. */
export function bootGuard(path: string): string {
  return `(function(){var q=new URLSearchParams(location.search),h=(location.pathname.replace(/\\/+$/,'')||'/')!==${JSON.stringify(path)}||q.has('token')||q.get('signin')==='1';`
    + `try{h=h||!!((JSON.parse(localStorage.getItem('worthwise-session')||'{}').state||{}).claims)||!!sessionStorage.getItem('ww-nominee-token')}catch(e){}`
    + `if(h)document.documentElement.classList.add('ww-app')})()`
}

export const sitemapXml = (): string =>
  `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${[...PAGES.map(urlOf), `${SITE}/articles/`, ...ARTICLES.map((a) => SITE + articleHref(a.slug)), ...LEGAL_PATHS.map((p) => `${SITE}${p}/`)].map((u) => `  <url><loc>${u}</loc></url>`).join('\n')}\n</urlset>\n`

export const robotsTxt = (): string => `User-agent: *\nDisallow: /api/\nDisallow: /callback\n\nSitemap: ${SITE}/sitemap.xml\n`
