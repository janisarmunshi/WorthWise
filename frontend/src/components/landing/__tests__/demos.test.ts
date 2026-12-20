import { describe, expect, it } from 'vitest'
import { budgetState, holdingGain, monthsToRepay } from '../demos'

describe('tile demos', () => {
  it('repays with no interest in principal / emi months', () => expect(monthsToRepay(1200, 0, 100)).toBe(12))
  it('prepaying shortens the loan', () =>
    expect(monthsToRepay(2150000, 8.5, 25000)).toBeLessThan(monthsToRepay(2350000, 8.5, 25000)))
  it('an EMI below the interest never repays', () => expect(monthsToRepay(2350000, 8.5, 10000)).toBe(Infinity))
  it('budget turns near at 90% and over above 100%', () => {
    expect([budgetState(17000, 20000), budgetState(18000, 20000), budgetState(20001, 20000)]).toEqual(['under', 'near', 'over'])
  })
  it('gain and percent', () => expect(holdingGain(100, 100, 130)).toEqual({ amount: 3000, pct: 30 }))
})
