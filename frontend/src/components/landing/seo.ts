/** What search engines and link previews read: written into each public page when the site is built. */
import { AUDIENCES, countryFor, publicHref, type Audience } from './audiences'

export const SITE = 'https://worthwise.marketmantra.tech'

const PAGES = Object.keys(AUDIENCES) as Audience[]
const LANGUAGES: [string, Audience][] = [['x-default', 'home'], ['en-GH', 'ghana'], ['en-NG', 'nigeria'], ['en-IN', 'india']]
const urlOf = (a: Audience) => SITE + publicHref(AUDIENCES[a].path)
const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;')

const structuredData = () => ({
  '@context': 'https://schema.org',
  '@graph': [
    { '@type': 'Organization', '@id': `${SITE}/#maker`, name: 'MarketYantra', brand: { '@type': 'Brand', name: 'WorthWise' } },
    { '@type': 'WebSite', '@id': `${SITE}/#site`, name: 'WorthWise', url: `${SITE}/`, inLanguage: 'en', publisher: { '@id': `${SITE}/#maker` } },
    {
      '@type': 'WebApplication', name: 'WorthWise', url: `${SITE}/`, description: AUDIENCES.home.description,
      applicationCategory: 'FinanceApplication', operatingSystem: 'Any', browserRequirements: 'Requires JavaScript',
      isAccessibleForFree: true, offers: { '@type': 'Offer', price: '0', priceCurrency: 'USD' }, publisher: { '@id': `${SITE}/#maker` },
    },
  ],
})

/** The tags of one page's <head>, its title included. */
export function headTags(a: Audience): string {
  const page = AUDIENCES[a]
  const url = urlOf(a)
  const title = esc(page.title)
  const description = esc(page.description)
  const tags = [
    `<title>${title}</title>`,
    `<meta name="description" content="${description}" />`,
    `<link rel="canonical" href="${url}" />`,
    '<meta property="og:type" content="website" />',
    '<meta property="og:site_name" content="WorthWise" />',
    `<meta property="og:title" content="${title}" />`,
    `<meta property="og:description" content="${description}" />`,
    `<meta property="og:url" content="${url}" />`,
    `<meta property="og:image" content="${SITE}/og/${a}.png" />`,
    '<meta property="og:image:width" content="1200" />',
    '<meta property="og:image:height" content="630" />',
    `<meta property="og:image:alt" content="${title}" />`,
    '<meta name="twitter:card" content="summary_large_image" />',
  ]
  if (a === 'home' || countryFor(a)) {
    for (const [lang, target] of LANGUAGES) tags.push(`<link rel="alternate" hreflang="${lang}" href="${urlOf(target)}" />`)
  }
  if (a === 'home') tags.push(`<script type="application/ld+json">${JSON.stringify(structuredData()).replace(/</g, '\\u003c')}</script>`)
  return tags.join('\n    ')
}

/** Runs before the first paint. The ready-made page is for signed-out visitors at its own address; everyone
 * else (signed in, an app address, a sign-in or nominee link) sees nothing until the app has started. */
export function bootGuard(path: string): string {
  return `(function(){var q=new URLSearchParams(location.search),h=(location.pathname.replace(/\\/+$/,'')||'/')!==${JSON.stringify(path)}||q.has('token')||q.get('signin')==='1';`
    + `try{h=h||!!((JSON.parse(localStorage.getItem('worthwise-session')||'{}').state||{}).claims)||!!sessionStorage.getItem('ww-nominee-token')}catch(e){}`
    + `if(h)document.documentElement.classList.add('ww-app')})()`
}

export const sitemapXml = (): string =>
  `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${PAGES.map((a) => `  <url><loc>${urlOf(a)}</loc></url>`).join('\n')}\n</urlset>\n`

export const robotsTxt = (): string => `User-agent: *\nDisallow: /api/\nDisallow: /callback\n\nSitemap: ${SITE}/sitemap.xml\n`
