/**
 * The Umami visit counter for every page's <head>, added at build time (vite.config.ts) when
 * VITE_UMAMI_WEBSITE_ID is set. Umami runs on CountPanda's own server: the script and the visit reports
 * go through countpanda.com/u/ (nginx passes only those two addresses on), so no other host is contacted.
 * Nothing after ? or # is sent, because our links can carry private tokens there (the borrower stop
 * link, sign-in), and a browser asking not to be tracked is not counted.
 */
const WEBSITE_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

export function umamiTag(websiteId: string | undefined): string {
  const id = (websiteId ?? '').trim()
  if (!id) return ''
  if (!WEBSITE_ID.test(id)) throw new Error(`VITE_UMAMI_WEBSITE_ID must be an Umami website id, not "${id}"`)
  return (
    `<script defer src="/u/script.js" data-website-id="${id}" data-host-url="https://countpanda.com/u"` +
    ' data-exclude-search="true" data-exclude-hash="true" data-do-not-track="true"></script>'
  )
}
