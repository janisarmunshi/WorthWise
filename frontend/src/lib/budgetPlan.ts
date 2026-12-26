/** Small rules the Budget screen uses: month arithmetic, which months can change, and which rows are off plan. */

export function shiftPeriod(period: string, by: number): string {
  const [y, m] = period.split('-').map(Number)
  const total = y * 12 + (m - 1) + by
  return `${Math.floor(total / 12)}-${String((total % 12) + 1).padStart(2, '0')}`
}

/** Months that have ended are read only; the current month and later ones can change. */
export function isEditable(period: string, today: string): boolean {
  return period >= today.slice(0, 7)
}

/** Spending above its projection, or income below it. A row with no projection is never off plan. */
export function overPlan(row: { kind: 'income' | 'expense'; projected: string | null; actual: string }): boolean {
  if (row.projected == null) return false
  const projected = Number(row.projected)
  const actual = Number(row.actual)
  return row.kind === 'expense' ? actual > projected : actual < projected
}

export type Standing = { amount: string; word: 'left' | 'over' | 'to come' | 'short' | 'extra' | 'on plan' }

/** Where a row stands against its plan, in words. `difference` is positive when things went better than planned. */
export function standing(kind: 'income' | 'expense', difference: string | null, ended: boolean): Standing | null {
  if (difference == null) return null
  const n = Number(difference)
  const amount = difference.replace(/^-/, '')
  if (n === 0) return { amount: '0', word: 'on plan' }
  if (kind === 'expense') return { amount, word: n > 0 ? 'left' : 'over' }
  if (n > 0) return { amount, word: 'extra' }
  return { amount, word: ended ? 'short' : 'to come' }
}

/** What remains of a spending limit, or how far over it the month has gone. */
export function limitLeft(limit: string, spent: string | null): Standing | null {
  if (spent == null) return null
  const rest = Number(limit) - Number(spent)
  return { amount: Math.abs(rest).toFixed(2), word: rest >= 0 ? 'left' : 'over' }
}
