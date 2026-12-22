import { toUnits } from './txnForm'

export const HOLDING_KINDS: { value: string; label: string }[] = [
  { value: 'stock', label: 'Shares' },
  { value: 'mutual_fund', label: 'Mutual fund' },
  { value: 'bond', label: 'Bond' },
  { value: 'fixed_deposit', label: 'Fixed deposit' },
  { value: 'recurring_deposit', label: 'Recurring deposit' },
  { value: 'retirement', label: 'PPF / EPF / NPS' },
  { value: 'gold', label: 'Gold' },
  { value: 'crypto', label: 'Crypto' },
  { value: 'property', label: 'Property' },
  { value: 'vehicle', label: 'Vehicle' },
  { value: 'other', label: 'Other asset' },
]

export const kindLabel = (kind: string): string => HOLDING_KINDS.find((k) => k.value === kind)?.label ?? kind

export const TRADE_LABELS: Record<string, string> = { buy: 'Bought', sell: 'Sold', dividend: 'Dividend / interest', bonus: 'Bonus or split' }

export interface TradeForm {
  kind: 'buy' | 'sell' | 'dividend' | 'bonus'
  on: string
  units: string
  amount: string
  payAccountId: string
}

/** Why the trade cannot be saved yet; null when it can. */
export function tradeProblem(t: TradeForm): string | null {
  if (!t.on) return 'Choose the date.'
  const units = toUnits(t.units)
  const amount = toUnits(t.amount)
  if (t.kind === 'buy' || t.kind === 'sell') {
    if (units <= 0n) return `Enter how many units you ${t.kind === 'buy' ? 'bought' : 'sold'}.`
    if (amount <= 0n) return `Enter the total ${t.kind === 'buy' ? 'cost' : 'proceeds'}.`
  }
  if (t.kind === 'dividend' && amount <= 0n) return 'Enter the amount received.'
  if (t.kind === 'bonus' && units <= 0n) return 'Enter the extra units.'
  if (t.kind !== 'bonus' && !t.payAccountId) return t.kind === 'buy' ? 'Choose the account you paid from.' : 'Choose the account the money went into.'
  return null
}

/** A yearly return as "12.3%"; a dash when there is none. */
export const percentText = (rate: number | null | undefined): string => (rate === null || rate === undefined ? '—' : `${(rate * 100).toFixed(1)}%`)

/** Positive amounts green, negative red, zero plain. */
export const gainClass = (v: string | null): string => (v === null ? '' : Number(v) > 0 ? 'text-gain' : Number(v) < 0 ? 'text-rose-600' : '')

/** Unrealised gain as a share of cost, signed ("+12.5%"); null when there is nothing to divide by. */
export const gainPercent = (unrealised: string | null, cost: string): string | null => {
  const c = Number(cost)
  if (unrealised === null || !c) return null
  const p = (Number(unrealised) / Math.abs(c)) * 100
  return `${p > 0 ? '+' : ''}${p.toFixed(1)}%`
}

/** The financial year (April to March) a date falls in, as its two bounds, for the gains filter. */
export function financialYear(today: string, startMonth: number): { from: string; to: string } {
  const [y, m] = today.split('-').map(Number)
  const startYear = m >= startMonth ? y : y - 1
  const pad = (n: number) => String(n).padStart(2, '0')
  const end = new Date(Date.UTC(startYear + 1, startMonth - 1, 0))
  return { from: `${startYear}-${pad(startMonth)}-01`, to: `${end.getUTCFullYear()}-${pad(end.getUTCMonth() + 1)}-${pad(end.getUTCDate())}` }
}
