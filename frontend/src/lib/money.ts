/** Decimals per currency, filled from the server's currency catalog. */
const catalog = new Map<string, number>()

export function setCurrencyDecimals(currencies: { code: string; decimals: number }[]): void {
  for (const c of currencies) catalog.set(c.code, c.decimals)
}

/** Decimal places shown for a currency (2 until the catalog is loaded, or with no currency). */
export function currencyDigits(currency: string | null): number {
  return (currency ? catalog.get(currency) : undefined) ?? 2
}

/**
 * Formats a decimal string for display without going through floating point: rounds half away
 * from zero to the currency's digits, then groups and punctuates for the reader's locale.
 */
export function formatMoney(
  value: string,
  currency: string | null,
  decimals?: number,
  locale?: string,
): string {
  const m = /^(-?)(\d+)(?:\.(\d+))?$/.exec(value.trim())
  if (!m) return value
  const d = decimals ?? currencyDigits(currency)
  const frac = m[3] ?? ''
  let scaled = BigInt(m[2] + frac.padEnd(d, '0').slice(0, d))
  if (frac.length > d && frac[d] >= '5') scaled += 1n
  const base = 10n ** BigInt(d)
  const group = new Intl.NumberFormat(locale)
  const separator = new Intl.NumberFormat(locale).formatToParts(1.5).find((p) => p.type === 'decimal')?.value ?? '.'
  const intPart = group.format(scaled / base)
  const out = d ? `${intPart}${separator}${(scaled % base).toString().padStart(d, '0')}` : intPart
  return m[1] && scaled !== 0n ? `-${out}` : out
}

/**
 * Server decimals can carry many places (or exponent notation); this gives the plain string
 * `formatMoney` expects.
 */
export function plainDecimal(value: string): string {
  return /e/i.test(value) ? Number(value).toFixed(10) : value
}
