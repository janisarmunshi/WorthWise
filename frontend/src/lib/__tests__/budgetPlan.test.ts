import { describe, expect, it } from 'vitest'
import { isEditable, overPlan, shiftPeriod } from '@/lib/budgetPlan'

describe('budgetPlan', () => {
  it('moves months across year ends', () => {
    expect(shiftPeriod('2026-12', 1)).toBe('2027-01')
    expect(shiftPeriod('2027-01', -1)).toBe('2026-12')
    expect(shiftPeriod('2026-06', -18)).toBe('2024-12')
    expect(shiftPeriod('2026-06', 0)).toBe('2026-06')
  })
  it('lets you change the current and future months only', () => {
    expect(isEditable('2026-11', '2026-12-26')).toBe(false)
    expect(isEditable('2026-12', '2026-12-26')).toBe(true)
    expect(isEditable('2027-03', '2026-12-26')).toBe(true)
  })
  it('flags spending above plan and income below plan', () => {
    expect(overPlan({ kind: 'expense', projected: '100', actual: '120' })).toBe(true)
    expect(overPlan({ kind: 'expense', projected: '100', actual: '100' })).toBe(false)
    expect(overPlan({ kind: 'income', projected: '100', actual: '80' })).toBe(true)
    expect(overPlan({ kind: 'income', projected: '100', actual: '130' })).toBe(false)
    expect(overPlan({ kind: 'expense', projected: null, actual: '50' })).toBe(false)
  })
})
