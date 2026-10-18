const GROUP = new Intl.NumberFormat('en-US')

/** Decimal places shown for a currency (0 for JPY, else 2). */
export function currencyDigits(currency: string | null): number {
  return currency === 'JPY' ? 0 : 2
}

/**
 * Formats a decimal string for display without going through floating point:
 * rounds half away from zero to the currency's digits and groups thousands.
 */
export function formatMoney(value: string, currency: string | null): string {
  const m = /^(-?)(\d+)(?:\.(\d+))?$/.exec(value.trim())
  if (!m) return value
  const d = currencyDigits(currency)
  const frac = m[3] ?? ''
  let scaled = BigInt(m[2] + frac.padEnd(d, '0').slice(0, d))
  if (frac.length > d && frac[d] >= '5') scaled += 1n
  const base = 10n ** BigInt(d)
  const intPart = GROUP.format(scaled / base)
  const out = d ? `${intPart}.${(scaled % base).toString().padStart(d, '0')}` : intPart
  return m[1] && scaled !== 0n ? `-${out}` : out
}
