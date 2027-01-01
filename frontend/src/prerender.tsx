/** Used only while building: turns the public pages into ready-made HTML (see scripts/prerender.mjs). */
import { renderToString } from 'react-dom/server'
import { Landing } from '@/components/landing/Landing'
import { AUDIENCES, type Audience } from '@/components/landing/audiences'
import { ARTICLES, articleHref } from '@/articles'
import { ArticlePage, ArticlesIndex, NotFoundPage } from '@/articles/ArticlePages'
import { LEGAL_PAGES, legalHead } from '@/legal/pages'
import { GUIDE_PAGES, guideHead } from '@/guides/pages'
import { articleHead, articlesHead, bootGuard, headTags, notFoundHead, pageLang, robotsTxt, sitemapXml } from '@/components/landing/seo'

export const pages = () => (Object.keys(AUDIENCES) as Audience[]).map((audience) => ({
  picture: audience as string,
  app: true,
  lang: pageLang(audience),
  path: AUDIENCES[audience].path,
  head: `${headTags(audience)}\n    <script>${bootGuard(AUDIENCES[audience].path)}</script>\n    <style>.ww-app #ww-ready{display:none}</style>`,
  // Ghana is the default audience, whatever computer the site is built on
  body: `<div id="ww-ready">${renderToString(<Landing audience={audience} country="gh" />)}</div>`,
}))

/** The articles: plain pages, with none of the app's script. */
export const articles = () => [
  { picture: 'home', app: false, lang: 'en', path: '/articles', head: articlesHead(), body: renderToString(<ArticlesIndex />) },
  ...ARTICLES.map((a) => ({ picture: a.slug, app: false, lang: a.lang ?? 'en', path: articleHref(a.slug), head: articleHead(a), body: renderToString(<ArticlePage article={a} />) })),
  ...LEGAL_PAGES.map((p) => ({ picture: 'home', app: false, lang: 'en', path: p.path, head: legalHead(p), body: renderToString(<p.Page />) })),
  ...GUIDE_PAGES.map((p) => ({ picture: p.picture, app: false, lang: p.lang, path: p.path, head: guideHead(p), body: renderToString(<p.Page />) })),
  // written as dist/404.html, which the server shows for an address that does not exist
  { picture: 'home', app: false, lang: 'en', path: '/404', head: notFoundHead(), body: renderToString(<NotFoundPage />) },
]

export { robotsTxt, sitemapXml }
