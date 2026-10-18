import { describe, expect, it } from 'vitest'
import { localToday, rangeLabel } from '@/lib/dates'

describe('localToday', () => {
  it('uses the local calendar date, not the UTC one', () => {
    // just after local midnight and just before it: toISOString() would shift these by a day
    // in any timezone east (or west) of UTC
    expect(localToday(new Date(2026, 0, 1, 0, 30))).toBe('2026-01-01')
    expect(localToday(new Date(2026, 0, 1, 23, 30))).toBe('2026-01-01')
  })
  it('pads month and day', () => {
    expect(localToday(new Date(2026, 8, 5, 12))).toBe('2026-09-05')
  })
})

describe('rangeLabel', () => {
  it('an empty end date means unbounded, never "today" (R8)', () => {
    expect(rangeLabel('', '')).toBe('All dates')
    expect(rangeLabel('2026-01-01', '')).toBe('2026-01-01 to latest')
    expect(rangeLabel('', '2026-03-31')).toBe('beginning to 2026-03-31')
    expect(rangeLabel('2026-01-01', '2026-03-31')).toBe('2026-01-01 to 2026-03-31')
  })
})
