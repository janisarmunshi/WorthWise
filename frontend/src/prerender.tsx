/** Used only while building: turns the public pages into ready-made HTML (see scripts/prerender.mjs). */
import { renderToString } from 'react-dom/server'
import { Landing } from '@/components/landing/Landing'
import { AUDIENCES, type Audience } from '@/components/landing/audiences'
import { bootGuard, headTags, robotsTxt, sitemapXml } from '@/components/landing/seo'

export const pages = () => (Object.keys(AUDIENCES) as Audience[]).map((audience) => ({
  audience,
  path: AUDIENCES[audience].path,
  head: `${headTags(audience)}\n    <script>${bootGuard(AUDIENCES[audience].path)}</script>\n    <style>.ww-app #ww-ready{display:none}</style>`,
  // Ghana is the default audience, whatever computer the site is built on
  body: `<div id="ww-ready">${renderToString(<Landing audience={audience} country="gh" />)}</div>`,
}))

export { robotsTxt, sitemapXml }
