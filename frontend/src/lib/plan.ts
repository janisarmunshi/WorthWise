import type { Account, Goal, LoanDetail, RecurringEntry } from './api'
import { occurrence } from './recurring'
import { toUnits } from './txnForm'
import { unitsText } from './bills'

export interface CashItem {
  date: string
  /** Signed, in 1/10000 units: money in is positive, money out negative. */
  amount: bigint
  label: string
  currency: string
}

/** What a recurring entry does to cash each time: debits on cash accounts in, credits out; null when an amount is not fixed. */
export function cashEffect(e: Pick<RecurringEntry, 'lines'>, cashIds: Set<string>): bigint | null {
  let net = 0n
  for (const l of e.lines) {
    if (!cashIds.has(l.account_id)) continue
    if (!l.amount || toUnits(l.amount) === 0n) return null
    net += (l.direction === 'debit' ? 1n : -1n) * toUnits(l.amount)
  }
  return net
}

/** The cash movements of the active recurring entries from `from` to `to` (inclusive). */
export function recurringCash(entries: RecurringEntry[], cashIds: Set<string>, from: string, to: string): { items: CashItem[]; unknown: string[] } {
  const items: CashItem[] = []
  const unknown: string[] = []
  for (const e of entries) {
    if (!e.active || e.next_due === null) continue
    const effect = cashEffect(e, cashIds)
    if (effect === null) { unknown.push(e.name); continue }
    if (effect === 0n) continue
    let left = e.max_count === null ? Infinity : e.max_count - e.generated_count
    for (let i = e.next_index; left > 0 && i < e.next_index + 1500; i++, left--) {
      const d = occurrence(e.start_date, e.frequency, e.interval, i)
      if (d > to || (e.end_date && d > e.end_date)) break
      if (d >= from) items.push({ date: d, amount: effect, label: e.name, currency: e.currency })
    }
  }
  return { items, unknown }
}

/** Loan installments still to come, as cash going out when they are paid from a cash account. */
export function loanCash(loans: LoanDetail[], cashIds: Set<string>, from: string, to: string): CashItem[] {
  return loans.flatMap((l) =>
    !cashIds.has(l.pay_account_id)
      ? []
      : l.installments.filter((i) => i.status === 'scheduled' && i.due_date >= from && i.due_date <= to).map((i) => ({ date: i.due_date, amount: -toUnits(i.total), label: `${l.name} EMI`, currency: l.currency })),
  )
}

export interface ForecastMonth {
  month: string
  opening: bigint
  inflow: bigint
  outflow: bigint
  closing: bigint
}

export interface ForecastCurrency {
  currency: string
  months: ForecastMonth[]
}

const pad = (n: number) => String(n).padStart(2, '0')

/** Month keys (YYYY-MM) from the month of `today`, `count` of them. */
export function monthKeys(today: string, count: number): string[] {
  const [y, m] = today.split('-').map(Number)
  return Array.from({ length: count }, (_, i) => {
    const t = new Date(Date.UTC(y, m - 1 + i, 1))
    return `${t.getUTCFullYear()}-${pad(t.getUTCMonth() + 1)}`
  })
}

/** The last day of the month `count - 1` months after today's. */
export function horizonEnd(today: string, count: number): string {
  const [y, m] = today.split('-').map(Number)
  const t = new Date(Date.UTC(y, m - 1 + count, 0))
  return `${t.getUTCFullYear()}-${pad(t.getUTCMonth() + 1)}-${pad(t.getUTCDate())}`
}

/** Expected cash at the end of each month, per currency, from what you hold now and what is scheduled. */
export function forecast(opening: Map<string, bigint>, items: CashItem[], today: string, count: number): ForecastCurrency[] {
  const keys = monthKeys(today, count)
  const currencies = new Set([...opening.keys(), ...items.map((i) => i.currency)])
  return [...currencies].sort().map((currency) => {
    let balance = opening.get(currency) ?? 0n
    const months = keys.map((month) => {
      const mine = items.filter((i) => i.currency === currency && i.date.slice(0, 7) === month)
      const inflow = mine.filter((i) => i.amount > 0n).reduce((s, i) => s + i.amount, 0n)
      const outflow = mine.filter((i) => i.amount < 0n).reduce((s, i) => s - i.amount, 0n)
      const row = { month, opening: balance, inflow, outflow, closing: balance + inflow - outflow }
      balance = row.closing
      return row
    })
    return { currency, months }
  })
}

/** What the cash accounts hold now, by currency. Accounts with no single figure are left out. */
export function openingCash(accounts: Account[], cashIds: Set<string>): Map<string, bigint> {
  const out = new Map<string, bigint>()
  for (const a of accounts) {
    if (!cashIds.has(a.id) || a.current_balance === null || !a.balance_currency) continue
    const neg = a.current_balance.startsWith('-')
    const v = toUnits(a.current_balance.replace('-', '')) * (neg ? -1n : 1n)
    out.set(a.balance_currency, (out.get(a.balance_currency) ?? 0n) + v)
  }
  return out
}

export interface GoalProgress {
  saved: string | null
  percent: number
  remaining: string
  monthsLeft: number | null
  perMonth: string | null
  reached: boolean
  /** The linked account holds another currency than the goal. */
  mismatch: boolean
}

/** How far a goal has come, and what to put aside each month to reach it on time. */
export function goalProgress(goal: Goal, accounts: Account[], today: string): GoalProgress {
  const acct = goal.account_id ? accounts.find((a) => a.id === goal.account_id) : undefined
  const mismatch = !!acct && !!acct.balance_currency && acct.balance_currency !== goal.currency
  const target = toUnits(goal.target_amount)
  const raw = acct && acct.current_balance !== null && !mismatch ? acct.current_balance : null
  const saved = raw === null ? 0n : (raw.startsWith('-') ? -1n : 1n) * toUnits(raw.replace('-', ''))
  const remaining = target > saved ? target - saved : 0n
  let monthsLeft: number | null = null
  if (goal.target_date) {
    const [y, m, d] = today.split('-').map(Number)
    const [ty, tm, td] = goal.target_date.split('-').map(Number)
    monthsLeft = Math.max(0, (ty - y) * 12 + (tm - m) - (td < d ? 1 : 0))
  }
  return {
    saved: raw === null ? null : unitsText(saved),
    percent: target > 0n ? Math.max(0, Math.min(100, Number((saved * 100n) / target))) : 0,
    remaining: unitsText(remaining),
    monthsLeft,
    perMonth: monthsLeft && monthsLeft > 0 && remaining > 0n ? unitsText((remaining + BigInt(monthsLeft) - 1n) / BigInt(monthsLeft)) : null,
    reached: remaining === 0n && raw !== null,
    mismatch,
  }
}
