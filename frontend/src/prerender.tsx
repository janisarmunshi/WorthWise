/** Used only while building: turns the public pages into ready-made HTML (see scripts/prerender.mjs). */
import { renderToString } from 'react-dom/server'
import { Landing } from '@/components/landing/Landing'
import { AUDIENCES, type Audience } from '@/components/landing/audiences'
import { ARTICLES, articleHref } from '@/articles'
import { ArticlePage, ArticlesIndex } from '@/articles/ArticlePages'
import { LEGAL_PAGES, legalHead } from '@/legal/pages'
import { articleHead, articlesHead, bootGuard, headTags, robotsTxt, sitemapXml } from '@/components/landing/seo'

export const pages = () => (Object.keys(AUDIENCES) as Audience[]).map((audience) => ({
  picture: audience as string,
  app: true,
  path: AUDIENCES[audience].path,
  head: `${headTags(audience)}\n    <script>${bootGuard(AUDIENCES[audience].path)}</script>\n    <style>.ww-app #ww-ready{display:none}</style>`,
  // Ghana is the default audience, whatever computer the site is built on
  body: `<div id="ww-ready">${renderToString(<Landing audience={audience} country="gh" />)}</div>`,
}))

/** The articles: plain pages, with none of the app's script. */
export const articles = () => [
  { picture: 'home', app: false, path: '/articles', head: articlesHead(), body: renderToString(<ArticlesIndex />) },
  ...ARTICLES.map((a) => ({ picture: a.slug, app: false, path: articleHref(a.slug), head: articleHead(a), body: renderToString(<ArticlePage article={a} />) })),
  ...LEGAL_PAGES.map((p) => ({ picture: 'home', app: false, path: p.path, head: legalHead(p), body: renderToString(<p.Page />) })),
]

export { robotsTxt, sitemapXml }
