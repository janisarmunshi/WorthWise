/** What search engines and link previews read: written into each public page when the site is built. */
import { ARTICLES, articleHref } from '@/articles'
import { CITY, COMPANY, CONTACT_EMAIL, LEGAL_PATHS, LEGAL_UPDATED } from '@/legal/paths'
import type { Article } from '@/articles/types'
import { AUDIENCES, countryFor, publicHref, type Audience } from './audiences'

export const SITE = 'https://countpanda.com'

const PAGES = Object.keys(AUDIENCES) as Audience[]
const LANGUAGES: [string, Audience][] = [['x-default', 'home'], ['en-GH', 'ghana'], ['en-NG', 'nigeria'], ['en-IN', 'india']]

/** The language code of a public page: a country page carries its country, the rest are plain English. */
export const pageLang = (a: Audience): string => LANGUAGES.find(([code, target]) => target === a && code !== 'x-default')?.[0] ?? 'en'

/** The price is 0 everywhere; India reads it in rupees, everyone else in dollars. */
const priceCurrency = (lang: string) => (lang === 'en-IN' || lang.startsWith('hi') ? 'INR' : 'USD')
const urlOf = (a: Audience) => SITE + publicHref(AUDIENCES[a].path)
const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;')

/** Who makes CountPanda: the same details the privacy and terms pages give (OPERATOR, CONTACT_EMAIL). */
const MAKER = {
  '@type': 'Organization', name: COMPANY, url: `${SITE}/`, email: CONTACT_EMAIL,
  address: { '@type': 'PostalAddress', addressLocality: CITY, addressRegion: 'Gujarat', addressCountry: 'IN' },
}

/** The maker, the site and the app, on every public page; the language and price currency follow the page. */
const structuredData = (lang: string) => ({
  '@context': 'https://schema.org',
  '@graph': [
    { ...MAKER, '@id': `${SITE}/#maker`, brand: [{ '@type': 'Brand', name: 'CountPanda' }, { '@type': 'Brand', name: 'MarketYantra' }] },
    { '@type': 'WebSite', '@id': `${SITE}/#site`, name: 'CountPanda', url: `${SITE}/`, inLanguage: 'en', publisher: { '@id': `${SITE}/#maker` } },
    {
      '@type': 'WebApplication', '@id': `${SITE}/#app`, name: 'CountPanda', url: `${SITE}/`, description: AUDIENCES.home.description,
      applicationCategory: 'FinanceApplication', operatingSystem: 'Any', browserRequirements: 'Requires JavaScript', inLanguage: lang,
      isAccessibleForFree: true, offers: { '@type': 'Offer', price: '0', priceCurrency: priceCurrency(lang) }, publisher: { '@id': `${SITE}/#maker` },
    },
  ],
})

/** The trail to an inner page, for search engines; the page shows the same trail (Breadcrumb in ArticlePages). */
export const breadcrumbLd = (trail: [string, string][]) => ld({
  '@context': 'https://schema.org', '@type': 'BreadcrumbList',
  itemListElement: trail.map(([name, item], i) => ({ '@type': 'ListItem', position: i + 1, name, item })),
})

const ld = (data: object) => `<script type="application/ld+json">${JSON.stringify(data).replace(/</g, '\\u003c')}</script>`

export function basicTags(page: { title: string; description: string; url: string; image: string; type: 'website' | 'article'; lang?: string }): string[] {
  const { url, lang = 'en' } = page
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
    ld(structuredData(lang)),
  ]
}

/** The tags of one public page's <head>, its title included. */
export function headTags(a: Audience): string {
  const tags = basicTags({ ...AUDIENCES[a], url: urlOf(a), image: a, type: 'website', lang: pageLang(a) })
  if (a === 'home' || countryFor(a)) {
    for (const [lang, target] of LANGUAGES) tags.push(`<link rel="alternate" hreflang="${lang}" href="${urlOf(target)}" />`)
  }
  return tags.join('\n    ')
}

/** Home, the articles list, the article: shown on the page and given to search engines. */
export const articleTrail = (a: Article): [string, string][] => [['CountPanda', `${SITE}/`], ['Articles', `${SITE}/articles/`], [a.heading, SITE + articleHref(a.slug)]]

export function articleHead(a: Article): string {
  const url = SITE + articleHref(a.slug)
  const maker = { '@type': 'Organization', name: MAKER.name, url: MAKER.url }
  return [
    ...basicTags({ ...a, url, image: a.slug, type: 'article' }),
    `<meta property="article:published_time" content="${a.published}" />`,
    ld({
      '@context': 'https://schema.org', '@type': 'Article', headline: a.heading, description: a.description, datePublished: a.published,
      image: `${SITE}/og/${a.slug}.png`, mainEntityOfPage: url, author: maker, publisher: maker, inLanguage: 'en',
      ...(a.updated ? { dateModified: a.updated } : {}),
    }),
    breadcrumbLd(articleTrail(a)),
  ].join('\n    ')
}

/** The page shown for an address that does not exist: never indexed. */
export const notFoundHead = (): string => [
  '<title>Page not found | CountPanda</title>',
  '<meta name="robots" content="noindex" />',
  '<meta name="description" content="This address does not exist on CountPanda." />',
].join('\n    ')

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

/** Each page once; the pages that exist in several languages list their alternatives; dated pages say when they changed. */
export const sitemapXml = (): string => {
  const alternates = LANGUAGES.map(([lang, target]) => `<xhtml:link rel="alternate" hreflang="${lang}" href="${urlOf(target)}"/>`).join('')
  const entry = (loc: string, extra = '') => `  <url><loc>${loc}</loc>${extra}</url>`
  const dated = (loc: string, day: string) => entry(loc, `<lastmod>${day}</lastmod>`)
  const rows = [
    ...PAGES.map((a) => entry(urlOf(a), a === 'home' || countryFor(a) ? alternates : '')),
    entry(`${SITE}/articles/`),
    ...ARTICLES.map((a) => dated(SITE + articleHref(a.slug), a.updated ?? a.published)),
    ...LEGAL_PATHS.map((p) => dated(`${SITE}${p}/`, LEGAL_UPDATED)),
  ]
  return `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n${rows.join('\n')}\n</urlset>\n`
}

export const robotsTxt = (): string => `User-agent: *\nDisallow: /api/\nDisallow: /callback\n\nSitemap: ${SITE}/sitemap.xml\n`
