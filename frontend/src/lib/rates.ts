import type { ExchangeRate } from './api'

export interface RateForm {
  base: string
  quote: string
  rate: string
  day: string
}

/** A plain decimal number: digits with an optional dot, no commas, signs or exponents. */
const PLAIN_NUMBER = /^(\d+\.?\d*|\.\d+)$/

/** Why the rate cannot be saved yet, in the order the form is filled; null when it can. */
export function rateProblem(f: RateForm): string | null {
  if (!f.base) return 'Choose the currency you are converting from.'
  if (!f.quote) return 'Choose the currency you are converting to.'
  if (f.base === f.quote) return 'The two currencies must differ.'
  const rate = f.rate.trim()
  if (!rate) return 'Enter the rate, for example 23.1.'
  if (!PLAIN_NUMBER.test(rate)) return 'Enter the rate as a number such as 23.1: a dot for decimals, no commas.'
  if (/^[0.]*$/.test(rate)) return 'The rate must be more than zero.'
  if (!f.day) return 'Choose the date the rate is valid from.'
  return null
}

/** The organisation's own rate that saving would replace (same pair and valid-from date). */
export function replacedRate(rates: ExchangeRate[], base: string, quote: string, day: string): ExchangeRate | undefined {
  return rates.find((r) => !r.is_global && r.base_currency === base && r.quote_currency === quote && r.as_of_date === day)
}

/** A stored rate as shown: trailing zeros dropped, whole numbers kept. */
export const plainRate = (rate: string): string => (rate.includes('.') ? rate.replace(/\.?0+$/, '') : rate)
