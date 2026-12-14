import type { Account, Budget, LoanSummary, RecurringEntry, ReportData } from './api'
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
