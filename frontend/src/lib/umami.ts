/**
 * The Umami visit counter for every page's <head>, added at build time (vite.config.ts) when
 * VITE_UMAMI_WEBSITE_ID is set. Umami runs on CountPanda's own server: the script and the visit reports
 * go through countpanda.com/u/ (nginx passes only those two addresses on), so no other host is contacted.
 * Nothing after ? or # is sent, because our links can carry private tokens there (the borrower stop
 * link, sign-in), and a browser asking not to be tracked is not counted.
 *
 * Zakat pages are never counted, and a visit that came from one does not name it (the hook below runs on
 * every report before it leaves the browser; the privacy notice promises this).
 */
const WEBSITE_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

const BEFORE_SEND =
  'window.cpUmamiBeforeSend=function(type,payload){' +
  'var z=/^\\/zakat(\\/|$|\\?)/;' +
  'if(!payload)return payload;' +
  "if(typeof payload.url==='string'&&z.test(payload.url))return false;" +
  "if(typeof payload.referrer==='string'&&z.test(payload.referrer))payload.referrer='';" +
  'return payload};'

export function umamiTag(websiteId: string | undefined): string {
  const id = (websiteId ?? '').trim()
  if (!id) return ''
  if (!WEBSITE_ID.test(id)) throw new Error(`VITE_UMAMI_WEBSITE_ID must be an Umami website id, not "${id}"`)
  return (
    `<script>${BEFORE_SEND}</script>` +
    `<script defer src="/u/script.js" data-website-id="${id}" data-host-url="https://countpanda.com/u"` +
    ' data-exclude-search="true" data-exclude-hash="true" data-do-not-track="true"' +
    ' data-before-send="cpUmamiBeforeSend"></script>'
  )
}
