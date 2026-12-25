/**
 * What to tell the person when a request failed: the API's plain-text detail, or the messages of a
 * field-validation list (without pydantic's "Value error, " prefix), else the fallback.
 */
/** The server's "locked entries" refusal, spelled out. It must not say why (that would show hidden
 * amounts exist), only that it is not the books' lock date. */
export const LOCKED_ENTRY =
  "This entry is locked for you: only people the owner allows can change it. This is not the books' lock date."

export function errorText(e: unknown, fallback: string): string {
  const d = (e as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
  if (d === 'locked entries') return LOCKED_ENTRY
  if (typeof d === 'string') return d
  if (!Array.isArray(d)) return fallback
  const msgs = d
    .map((item) => (item as { msg?: unknown })?.msg)
    .filter((m): m is string => typeof m === 'string')
    .map((m) => m.replace(/^Value error, /, ''))
  return msgs.length ? msgs.join('; ') : JSON.stringify(d)
}
