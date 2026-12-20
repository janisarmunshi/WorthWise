import { describe, expect, it } from 'vitest'
import { periodRange } from '@/lib/periods'

const today = new Date(2026, 10, 29) // 29 November 2026
const range = (preset: Parameters<typeof periodRange>[0], start = 1) => periodRange(preset, today, start)

describe('periodRange', () => {
  it('months', () => {
    expect(range('this-month')).toEqual({ from: '2026-11-01', to: '2026-11-29' })
    expect(range('last-month')).toEqual({ from: '2026-10-01', to: '2026-10-31' })
  })
  it('quarters follow the financial year', () => {
    expect(range('this-quarter')).toEqual({ from: '2026-10-01', to: '2026-11-29' })
    expect(range('last-quarter')).toEqual({ from: '2026-07-01', to: '2026-09-30' })
    expect(range('this-quarter', 3)).toEqual({ from: '2026-09-01', to: '2026-11-29' })
    expect(range('last-quarter', 3)).toEqual({ from: '2026-06-01', to: '2026-08-31' })
  })
  it('financial years', () => {
    expect(range('this-fy')).toEqual({ from: '2026-01-01', to: '2026-11-29' })
    expect(range('this-fy', 4)).toEqual({ from: '2026-04-01', to: '2026-11-29' })
    expect(range('last-fy', 4)).toEqual({ from: '2025-04-01', to: '2026-03-31' })
    expect(range('this-fy', 12)).toEqual({ from: '2025-12-01', to: '2026-11-29' })
  })
  it('calendar year, last 12 months and all time', () => {
    expect(range('this-year', 4)).toEqual({ from: '2026-01-01', to: '2026-11-29' })
    expect(range('last-12')).toEqual({ from: '2025-11-30', to: '2026-11-29' })
    expect(range('all')).toEqual({ from: null, to: '2026-11-29' })
  })
  it('crosses a year boundary', () => {
    const january = new Date(2026, 0, 5)
    expect(periodRange('last-month', january, 1)).toEqual({ from: '2025-12-01', to: '2025-12-31' })
    expect(periodRange('last-quarter', january, 1)).toEqual({ from: '2025-10-01', to: '2025-12-31' })
  })
})

describe('quick periods', () => {
  it('last 3 and last 6 months end today', () => {
    expect(range('last-3')).toEqual({ from: '2026-08-30', to: '2026-11-29' })
    expect(range('last-6')).toEqual({ from: '2026-05-30', to: '2026-11-29' })
    expect(periodRange('last-3', new Date(2026, 0, 5), 1)).toEqual({ from: '2025-10-06', to: '2026-01-05' })
  })
})
