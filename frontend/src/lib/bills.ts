import type { Account, LoanDetail, RecurringEntry, RecurringKind } from './api'
import { cardDues } from './accountDetails'
import { occurrence } from './recurring'
import { toUnits } from './txnForm'

export const KINDS: { value: RecurringKind; label: string }[] = [
  { value: 'general', label: 'Other' },
  { value: 'subscription', label: 'Subscription' },
  { value: 'bill', label: 'Bill' },
  { value: 'salary', label: 'Salary' },
  { value: 'rent', label: 'Rent' },
]

const PER_YEAR: Record<string, number> = { daily: 365, weekly: 52, monthly: 12, yearly: 1 }

/** How many times a year the entry repeats. */
export const timesPerYear = (e: Pick<RecurringEntry, 'frequency' | 'interval'>): number => PER_YEAR[e.frequency] / e.interval

/** What one occurrence moves: the debit side when every amount is fixed, otherwise null. */
export function fixedAmount(e: Pick<RecurringEntry, 'lines'>): bigint | null {
  const debits = e.lines.filter((l) => l.direction === 'debit')
  if (!debits.length || debits.some((l) => !l.amount || toUnits(l.amount) === 0n)) return null
  return debits.reduce((s, l) => s + toUnits(l.amount ?? '0'), 0n)
}

export const unitsText = (u: bigint): string => {
  const t = u.toString().padStart(5, '0')
  return `${t.slice(0, -4)}.${t.slice(-4)}`
}

export interface SubscriptionCost {
  currency: string
  /** Yearly cost in the entry's currency, in 1/10000 units. */
  yearly: bigint
  monthly: bigint
  count: number
}

/** The yearly and monthly cost of the active subscriptions, one line per currency. */
export function subscriptionCosts(entries: RecurringEntry[]): SubscriptionCost[] {
  const byCurrency = new Map<string, bigint>()
  const counts = new Map<string, number>()
  for (const e of entries) {
    if (e.kind !== 'subscription' || !e.active || e.next_due === null) continue
    const amount = fixedAmount(e)
    if (amount === null) continue
    const yearly = (amount * BigInt(Math.round(timesPerYear(e) * 1000))) / 1000n
    byCurrency.set(e.currency, (byCurrency.get(e.currency) ?? 0n) + yearly)
    counts.set(e.currency, (counts.get(e.currency) ?? 0) + 1)
  }
  return [...byCurrency].map(([currency, yearly]) => ({ currency, yearly, monthly: yearly / 12n, count: counts.get(currency) ?? 0 })).sort((a, b) => a.currency.localeCompare(b.currency))
}

export interface CalendarEvent {
  date: string
  title: string
  amount: string | null
  currency: string | null
  kind: 'recurring' | 'card' | 'loan'
}

const pad = (n: number) => String(n).padStart(2, '0')
export const monthKey = (y: number, m: number) => `${y}-${pad(m)}`

/** Every due date of the active recurring entries that falls in the month (year, 1-12). */
export function recurringEvents(entries: RecurringEntry[], year: number, month: number): CalendarEvent[] {
  const prefix = monthKey(year, month)
  const out: CalendarEvent[] = []
  for (const e of entries) {
    if (!e.active || e.next_due === null) continue
    const amount = fixedAmount(e)
    let remaining = e.max_count === null ? Infinity : e.max_count - e.generated_count
    for (let i = e.next_index; remaining > 0 && i < e.next_index + 800; i++, remaining--) {
      const d = occurrence(e.start_date, e.frequency, e.interval, i)
      if (e.end_date && d > e.end_date) break
      if (d.slice(0, 7) > prefix) break
      if (d.slice(0, 7) === prefix) out.push({ date: d, title: e.name, amount: amount === null ? null : unitsText(amount), currency: e.currency, kind: 'recurring' })
    }
  }
  return out
}

export function loanEvents(loans: LoanDetail[], year: number, month: number): CalendarEvent[] {
  const prefix = monthKey(year, month)
  return loans.flatMap((l) =>
    l.installments
      .filter((i) => i.status === 'scheduled' && i.due_date.slice(0, 7) === prefix)
      .map((i) => ({ date: i.due_date, title: `${l.name} EMI ${i.number}`, amount: i.total, currency: l.currency, kind: 'loan' as const })),
  )
}

export function cardEvents(accounts: Account[], year: number, month: number): CalendarEvent[] {
  const prefix = monthKey(year, month)
  // a card falls due once a month; start the search at the 1st so this month's date is found
  return cardDues(accounts, `${prefix}-01`)
    .filter((c) => c.date.slice(0, 7) === prefix)
    .map((c) => ({ date: c.date, title: `${c.name} card payment`, amount: c.owed, currency: c.currency, kind: 'card' as const }))
}

export interface CalendarCell {
  date: string | null
  events: CalendarEvent[]
}

/** The weeks of a month (Monday first) with each day's events; days outside the month are empty. */
export function buildCalendar(year: number, month: number, events: CalendarEvent[]): CalendarCell[][] {
  const first = new Date(Date.UTC(year, month - 1, 1))
  const lead = (first.getUTCDay() + 6) % 7
  const days = new Date(Date.UTC(year, month, 0)).getUTCDate()
  const cells: CalendarCell[] = []
  for (let i = 0; i < lead; i++) cells.push({ date: null, events: [] })
  for (let d = 1; d <= days; d++) {
    const date = `${monthKey(year, month)}-${pad(d)}`
    cells.push({ date, events: events.filter((e) => e.date === date) })
  }
  while (cells.length % 7 !== 0) cells.push({ date: null, events: [] })
  const weeks: CalendarCell[][] = []
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7))
  return weeks
}
