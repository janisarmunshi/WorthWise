/**
 * Where a visitor came from (the ?src= or utm_source of the link they first opened), kept in this
 * browser until they sign up, then sent to WorthWise once. First-party only: no ad network sees it.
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
