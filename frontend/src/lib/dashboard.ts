import type { Account, Budget, Goal, LoanSummary, RecurringEntry, ReportData } from './api'
import type { GoalProgress } from './plan'
import { toUnits } from './txnForm'

/** One figure of a report: a row by key, a column by key. */
export function cell(report: ReportData | undefined, rowKey: string, columnKey: string): string | null {
  if (!report) return null
  const col = report.columns.findIndex((c) => c.key === columnKey)
  const row = report.rows.find((r) => r.key === rowKey)
  return col < 0 || !row ? null : row.values[col] ?? null
}

/** Cash, bank and wallet accounts: postable accounts under anything flagged as cash. */
export function cashAccounts(accounts: Account[]): Account[] {
  const byId = new Map(accounts.map((a) => [a.id, a]))
  const underCash = (a: Account): boolean => {
    for (let cur: Account | undefined = a; cur; cur = cur.parent_account_id ? byId.get(cur.parent_account_id) : undefined) {
      if (cur.is_cash) return true
    }
    return false
  }
  return accounts
    // a flagged liability is a card or overdraft: a payment account, but not cash
    .filter((a) => a.is_active && !a.is_heading && a.type === 'asset' && underCash(a))
    .sort((x, y) => x.code.localeCompare(y.code))
}

export interface Upcoming {
  id: string
  name: string
  date: string
  /** The amount the entry moves, when it is fixed and visible; null otherwise. */
  amount: string | null
  currency: string
  mode: 'post' | 'draft'
  overdue: boolean
  /** Why the last attempt to post it failed, when it did. */
  error?: string
  /** The amount is an estimate, shown with ≈. */
  estimate?: boolean
  /** A deposit's interest or maturity: confirmed from the list once it is due. */
  confirm?: { holdingId: string; eventId: string }
}

const addDays = (day: string, n: number): string => {
  const [y, m, d] = day.split('-').map(Number)
  const t = new Date(Date.UTC(y, m - 1, d + n))
  return `${t.getUTCFullYear()}-${String(t.getUTCMonth() + 1).padStart(2, '0')}-${String(t.getUTCDate()).padStart(2, '0')}`
}

function fixedAmount(e: RecurringEntry): string | null {
  const debits = e.lines.filter((l) => l.direction === 'debit')
  if (!debits.length || debits.some((l) => !l.amount || toUnits(l.amount) === 0n)) return null
  const total = debits.reduce((s, l) => s + toUnits(l.amount ?? '0'), 0n)
  const text = total.toString().padStart(5, '0')
  return `${text.slice(0, -4)}.${text.slice(-4)}`
}

/** Dates coming up in the next `days` days (and anything overdue), earliest first. */
export function upcoming(entries: RecurringEntry[], today: string, days = 30, limit = 8): Upcoming[] {
  const until = addDays(today, days)
  const out: Upcoming[] = []
  for (const e of entries) {
    if (!e.active || !e.next_due) continue
    const amount = fixedAmount(e)
    for (const date of e.upcoming) {
      if (date > until) break
      if (e.end_date && date > e.end_date) break
      out.push({ id: e.id, name: e.name, date, amount, currency: e.currency, mode: e.mode, overdue: date < today })
    }
  }
  return out.sort((a, b) => a.date.localeCompare(b.date) || a.name.localeCompare(b.name)).slice(0, limit)
}

/** Loan installments falling due in the next `days` days, as upcoming items. */
export function loanUpcoming(loans: LoanSummary[], today: string, days = 30): Upcoming[] {
  const until = addDays(today, days)
  return loans
    .filter((l) => l.active && l.next_due && l.next_due <= until)
    .map((l) => ({ id: l.id, name: `${l.name} EMI`, date: l.next_due as string, amount: l.emi, currency: l.currency, mode: 'post' as const, overdue: (l.next_due as string) < today }))
}

export interface BudgetFlag {
  id: string
  name: string
  spent: string
  limit: string
  currency: string
  /** Share of the limit used, 0 to many hundred. */
  percent: number
  over: boolean
}

/** Budgets for a period that are over, or close to, their limit; the worst first. */
export function budgetFlags(budgets: Budget[], period: string, nearAt = 80): BudgetFlag[] {
  return budgets
    .filter((b) => b.period === period && b.spent !== null && toUnits(b.limit_amount) > 0n)
    .map((b) => {
      const limit = toUnits(b.limit_amount)
      const spent = toUnits(b.spent ?? '0')
      return { id: b.id, name: b.name, spent: b.spent ?? '0', limit: b.limit_amount, currency: b.currency, percent: Number((spent * 100n) / limit), over: b.is_over_budget }
    })
    .filter((f) => f.over || f.percent >= nearAt)
    .sort((a, b) => b.percent - a.percent)
}

// ---- the "on track" dashboard -------------------------------------------------------------

export type Range = '1M' | '3M' | '1Y' | '5Y'
export type Point = { date: string; assets: string; liabilities: string; net_worth: string }

/** Signed money in 1/10000 units, and back to a plain decimal string without trailing zeros. */
const units = (v: string | null | undefined): bigint => {
  const t = (v ?? '').trim()
  return t.startsWith('-') ? -toUnits(t.slice(1)) : toUnits(t)
}
const text = (u: bigint): string => {
  const neg = u < 0n
  const s = (neg ? -u : u).toString().padStart(5, '0')
  const frac = s.slice(-4).replace(/0+$/, '')
  return `${neg ? '-' : ''}${s.slice(0, -4)}${frac ? `.${frac}` : ''}`
}
const pad = (n: number) => String(n).padStart(2, '0')

/** The first day of a chart range ending today: whole months back, clamped to the month's end. */
export function rangeStart(today: string, range: Range): string {
  const months = { '1M': 1, '3M': 3, '1Y': 12, '5Y': 60 }[range]
  const [y, m, d] = today.split('-').map(Number)
  const total = y * 12 + (m - 1) - months
  const ty = Math.floor(total / 12), tm = (total % 12) + 1
  const last = new Date(Date.UTC(ty, tm, 0)).getUTCDate()
  return `${ty}-${pad(tm)}-${pad(Math.min(d, last))}`
}

/** How net worth moved from the first to the last point of a series. */
export function seriesChange(points: Point[]): { start: string; end: string; change: string; percent: number | null } {
  if (!points.length) return { start: '0', end: '0', change: '0', percent: null }
  const a = units(points[0].net_worth), b = units(points[points.length - 1].net_worth)
  const percent = points.length < 2 || a <= 0n ? null : Number(((b - a) * 1000n) / a) / 10
  return { start: text(a), end: text(b), change: text(b - a), percent }
}

/** What is owed now, and how much less than when the month began (negative: more debt). */
export function debtChange(points: Point[], monthStart: string): { owed: string; paidDown: string } {
  if (!points.length) return { owed: '0', paidDown: '0' }
  const before = points.filter((p) => p.date < monthStart)
  const from = units((before.length ? before[before.length - 1] : points[0]).liabilities)
  const now = units(points[points.length - 1].liabilities)
  return { owed: text(now), paidDown: text(from - now) }
}

/** Money in, out and kept per month, from a profit-and-loss report split by month. */
export function monthFlows(report: ReportData | undefined): { month: string; income: string; spent: string; saved: string }[] {
  if (!report) return []
  const get = (key: string, i: number) => report.rows.find((r) => r.key === key)?.values[i] ?? '0'
  return report.columns.flatMap((c, i) =>
    c.key !== 'total' && c.date_from && c.date_to && c.date_from.slice(0, 7) === c.date_to.slice(0, 7)
      ? [{ month: c.date_from.slice(0, 7), income: text(units(get('total:income', i))), spent: text(units(get('total:expense', i))), saved: text(units(get('net', i))) }]
      : [])
}

/** The share of income kept, in whole percent; unknown without income. */
export function savingsRate(income: string, saved: string): number | null {
  const i = units(income)
  return i <= 0n ? null : Number((units(saved) * 100n) / i)
}

/** This month's budgets in the main currency as one ring, with a daily allowance for the rest of the month. */
export interface PlannedSpending { project_id: string; currency: string; planned_spending: string; spent: string }

/** This month's spending limits as one ring. A project with no limit this month counts its planned spending
    (from the organization plan) as its limit, so the ring follows the plan even before any limit is set. */
export function budgetRing(budgets: Budget[], plans: PlannedSpending[], period: string, currency: string, today: string) {
  const limited = new Set(budgets.filter((b) => b.period === period).map((b) => b.project_id))
  const fromPlan = plans
    .filter((p) => p.currency === currency && !limited.has(p.project_id) && units(p.planned_spending) > 0n)
    .map((p) => ({ limit: units(p.planned_spending), spent: units(p.spent) }))
  const mine = [
    ...budgets
      .filter((b) => b.period === period && b.spent !== null && b.currency === currency)
      .map((b) => ({ limit: units(b.limit_amount), spent: units(b.spent) })),
    ...fromPlan,
  ]
  const limit = mine.reduce((s, b) => s + b.limit, 0n)
  const spent = mine.reduce((s, b) => s + b.spent, 0n)
  const left = limit - spent
  const [y, m, d] = today.split('-').map(Number)
  const daysLeft = new Date(Date.UTC(y, m, 0)).getUTCDate() - d + 1
  const pct = (b: { limit: bigint; spent: bigint }) => (b.limit > 0n ? Number((b.spent * 100n) / b.limit) : 0)
  const over = mine.filter((b) => b.spent > b.limit).length
  const near = mine.filter((b) => b.spent <= b.limit && pct(b) >= 80).length
  return {
    limit: text(limit), spent: text(spent), left: text(left),
    perDay: left > 0n ? text(left / BigInt(daysLeft)) : null,
    over, near, onTrack: mine.length - over - near,
    others: budgets.filter((b) => b.period === period && b.currency !== currency),
  }
}

/** Open goals nearest their date first (undated after), reached goals last. */
export function goalOrder<T extends { goal: Goal; progress: GoalProgress }>(items: T[], n = 3): T[] {
  const rank = (x: T) => `${x.progress.reached ? 1 : 0}${x.goal.target_date ?? '9999-99-99'}`
  return [...items].sort((a, b) => rank(a).localeCompare(rank(b))).slice(0, n)
}

/** The latest net worth of each project in a net-worth report split by project, largest first. */
export function projectValues(report: ReportData | undefined): { key: string; label: string; value: string }[] {
  return (report?.series ?? [])
    .filter((s) => s.key !== 'total' && s.points.length > 0)
    .map((s) => ({ key: s.key, label: s.label, value: text(units(s.points[s.points.length - 1].net_worth)) }))
    .sort((a, b) => (units(b.value) > units(a.value) ? 1 : units(b.value) < units(a.value) ? -1 : 0))
}

/** Items that wait as drafts for you to enter the amount; deposit estimates are confirmed on the deposit instead. */
/** The dashboard's "Coming up": anything overdue first, then the rest by date and name; the first `limit`. */
export function comingUp(items: Upcoming[], limit = 8): Upcoming[] {
  return [...items]
    .sort((a, b) => Number(b.overdue) - Number(a.overdue) || a.date.localeCompare(b.date) || a.name.localeCompare(b.name))
    .slice(0, limit)
}

export const draftsToEnter = (items: Upcoming[]): number => items.filter((u) => u.mode === 'draft' && !u.estimate).length
