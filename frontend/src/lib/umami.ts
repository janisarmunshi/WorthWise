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

// The tracker sends the page as a full address (https://countpanda.com/zakat) and a same-site referrer as a path
// (/zakat), so both are compared on their path.
const BEFORE_SEND =
  'window.cpUmamiBeforeSend=function(type,payload){' +
  'var z=function(x){if(typeof x!==\'string\'||!x)return false;' +
  "var p=x;try{p=new URL(x,'https://countpanda.com').pathname}catch(e){}" +
  'return /^\\/zakat(\\/|$|\\?)/.test(p)};' +
  'if(!payload)return payload;' +
  'if(z(payload.url))return false;' +
  "if(z(payload.referrer))payload.referrer='';" +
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
