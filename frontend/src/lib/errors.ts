/**
 * What to tell the person when a request failed: the API's plain-text detail, or the messages of a
 * field-validation list (without pydantic's "Value error, " prefix), else the fallback.
 */
export function errorText(e: unknown, fallback: string): string {
  const d = (e as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
  if (typeof d === 'string') return d
  if (!Array.isArray(d)) return fallback
  const msgs = d
    .map((item) => (item as { msg?: unknown })?.msg)
    .filter((m): m is string => typeof m === 'string')
    .map((m) => m.replace(/^Value error, /, ''))
  return msgs.length ? msgs.join('; ') : JSON.stringify(d)
}
