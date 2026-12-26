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
