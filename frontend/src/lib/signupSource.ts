/**
 * Where a visitor came from (the ?src= or utm_source of the link they first opened), kept in this
 * browser until they sign up, then sent to CountPanda once. First-party only: no ad network sees it.
 */
const KEY = 'ww-signup-source'
const VALID = /^[A-Za-z0-9_.-]{1,60}$/

export function sourceFrom(search: string): string | null {
  const q = new URLSearchParams(search)
  const raw = q.get('src') ?? q.get('utm_source')
  return raw && VALID.test(raw) ? raw.toLowerCase() : null
}

/** Keeps the first source seen; later links do not replace it. */
export function captureSource(search: string, store: Pick<Storage, 'getItem' | 'setItem'> = localStorage): void {
  try {
    const s = sourceFrom(search)
    if (s && !store.getItem(KEY)) store.setItem(KEY, s)
  } catch { /* storage may be unavailable */ }
}

/** The kept source, removed so it is only sent once. */
export function takeSource(store: Pick<Storage, 'getItem' | 'removeItem'> = localStorage): string | null {
  try {
    const s = store.getItem(KEY)
    if (s) store.removeItem(KEY)
    return s
  } catch { return null }
}

const REF_KEY = 'ww-referrer'
const REF_VALID = /^[A-Za-z0-9]{4,16}$/

/** The ?ref= code of a personal invite link, kept until sign-up (first one wins). */
export function captureReferrer(search: string, store: Pick<Storage, 'getItem' | 'setItem'> = localStorage): void {
  try {
    const raw = new URLSearchParams(search).get('ref')
    if (raw && REF_VALID.test(raw) && !store.getItem(REF_KEY)) store.setItem(REF_KEY, raw.toLowerCase())
  } catch { /* storage may be unavailable */ }
}

export function takeReferrer(store: Pick<Storage, 'getItem' | 'removeItem'> = localStorage): string | null {
  try {
    const s = store.getItem(REF_KEY)
    if (s) store.removeItem(REF_KEY)
    return s
  } catch { return null }
}

const PAGE_KEY = 'ww-signup-page'

/** The public page a visitor first landed on, kept apart from campaign links (first page wins). */
export function capturePageSource(page: string, store: Pick<Storage, 'getItem' | 'setItem'> = localStorage): void {
  try {
    if (VALID.test(page) && !store.getItem(PAGE_KEY)) store.setItem(PAGE_KEY, page.toLowerCase())
  } catch { /* storage may be unavailable */ }
}

export function takePageSource(store: Pick<Storage, 'getItem' | 'removeItem'> = localStorage): string | null {
  try {
    const s = store.getItem(PAGE_KEY)
    if (s) store.removeItem(PAGE_KEY)
    return s
  } catch { return null }
}

interface CreditApi { recordReferrer: (code: string) => Promise<unknown>; recordSignupSource: (source: string) => Promise<unknown> }

/** The server keeps the first source it hears, so the order decides the credit: a campaign link, then a
 * referral (recorded as "referral"), then the page they landed on. The referrer is always credited. */
export async function sendSignupCredit(
  { referrer, source, page }: { referrer: string | null; source: string | null; page: string | null },
  api: CreditApi,
): Promise<void> {
  const quiet = (p: Promise<unknown>) => p.catch(() => undefined)
  if (source) await quiet(api.recordSignupSource(source))
  if (referrer) await quiet(api.recordReferrer(referrer))
  if (!source && page) await quiet(api.recordSignupSource(page))
}
