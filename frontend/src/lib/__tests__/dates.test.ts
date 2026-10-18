import { describe, expect, it } from 'vitest'
import { localToday } from '@/lib/dates'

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
