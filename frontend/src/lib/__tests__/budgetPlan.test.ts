import { describe, expect, it } from 'vitest'
import { isEditable, limitLeft, overPlan, shiftPeriod, standing } from '@/lib/budgetPlan'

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

describe('standing: a row against its plan in words', () => {
  it('income still expected this month is to come', () => {
    expect(standing('income', '-10000', false)).toEqual({ amount: '10000', word: 'to come' })
  })
  it('income missing from a month that has ended is short', () => {
    expect(standing('income', '-10000', true)).toEqual({ amount: '10000', word: 'short' })
  })
  it('income above the plan is extra', () => {
    expect(standing('income', '6786.67', false)).toEqual({ amount: '6786.67', word: 'extra' })
  })
  it('spending below the plan is left', () => {
    expect(standing('expense', '150', false)).toEqual({ amount: '150', word: 'left' })
  })
  it('spending above the plan is over', () => {
    expect(standing('expense', '-425', false)).toEqual({ amount: '425', word: 'over' })
  })
  it('exactly on plan, or with nothing to compare, says so', () => {
    expect(standing('expense', '0', false)).toEqual({ amount: '0', word: 'on plan' })
    expect(standing('income', null, false)).toBeNull()
  })
})

describe('limitLeft', () => {
  it('is what remains of the limit, or how far over it', () => {
    expect(limitLeft('7000', '3635')).toEqual({ amount: '3365.00', word: 'left' })
    expect(limitLeft('3000', '3635')).toEqual({ amount: '635.00', word: 'over' })
    expect(limitLeft('7000', null)).toBeNull()
  })
})

