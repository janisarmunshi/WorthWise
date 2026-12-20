import { localToday } from './dates'

export const PRESETS = [
  ['this-month', 'This month'],
  ['last-month', 'Last month'],
  ['last-3', 'Last 3 months'],
  ['last-6', 'Last 6 months'],
  ['this-quarter', 'This quarter'],
  ['last-quarter', 'Last quarter'],
  ['this-fy', 'This financial year'],
  ['last-fy', 'Last financial year'],
  ['this-year', 'This calendar year'],
  ['last-12', 'Last 12 months'],
  ['all', 'All time'],
  ['custom', 'Custom dates'],
] as const

export type Preset = (typeof PRESETS)[number][0]

export interface Range {
  /** `null` = from the first entry. */
  from: string | null
  to: string
}

const first = (year: number, month: number) => new Date(year, month, 1)
/** Day 0 of the next month is this month's last day. */
const last = (year: number, month: number) => new Date(year, month + 1, 0)

/**
 * The dates a preset stands for. "This …" periods run up to today. Quarters and financial years
 * start in `fiscalStartMonth` (1-12).
 */
export function periodRange(preset: Preset, today: Date, fiscalStartMonth: number): Range {
  const y = today.getFullYear()
  const m = today.getMonth()
  const span = (from: Date, to: Date) => ({ from: localToday(from), to: localToday(to) })

  // months since the current financial year began
  const intoYear = (m - (fiscalStartMonth - 1) + 12) % 12
  const yearStart = m - intoYear
  const quarterStart = m - (intoYear % 3)

  switch (preset) {
    case 'this-month':
      return span(first(y, m), today)
    case 'last-month':
      return span(first(y, m - 1), last(y, m - 1))
    case 'this-quarter':
      return span(first(y, quarterStart), today)
    case 'last-quarter':
      return span(first(y, quarterStart - 3), last(y, quarterStart - 1))
    case 'this-fy':
      return span(first(y, yearStart), today)
    case 'last-fy':
      return span(first(y, yearStart - 12), last(y, yearStart - 1))
    case 'this-year':
      return span(first(y, 0), today)
    case 'last-3':
      return span(new Date(y, m - 3, today.getDate() + 1), today)
    case 'last-6':
      return span(new Date(y, m - 6, today.getDate() + 1), today)
    case 'last-12':
      return span(new Date(y - 1, m, today.getDate() + 1), today)
    default:
      return { from: null, to: localToday(today) }
  }
}
