import { describe, expect, it } from 'vitest'
import { financialYear, gainClass, kindLabel, percentText, tradeProblem, type TradeForm } from '@/lib/investments'

const ok: TradeForm = { kind: 'buy', on: '2026-12-01', units: '10', amount: '1000', payAccountId: 'bank' }

describe('tradeProblem', () => {
  it('is null for a complete trade of each kind', () => {
    expect(tradeProblem(ok)).toBeNull()
    expect(tradeProblem({ ...ok, kind: 'sell' })).toBeNull()
    expect(tradeProblem({ ...ok, kind: 'dividend', units: '' })).toBeNull()
    expect(tradeProblem({ ...ok, kind: 'bonus', amount: '', payAccountId: '' })).toBeNull()
  })
  it('says what is missing', () => {
    expect(tradeProblem({ ...ok, on: '' })).toMatch(/date/i)
    expect(tradeProblem({ ...ok, units: '' })).toMatch(/units you bought/i)
    expect(tradeProblem({ ...ok, kind: 'sell', amount: '0' })).toMatch(/proceeds/i)
    expect(tradeProblem({ ...ok, kind: 'dividend', amount: '' })).toMatch(/received/i)
    expect(tradeProblem({ ...ok, kind: 'bonus', units: '' })).toMatch(/extra units/i)
    expect(tradeProblem({ ...ok, payAccountId: '' })).toMatch(/paid from/i)
    expect(tradeProblem({ ...ok, kind: 'sell', payAccountId: '' })).toMatch(/went into/i)
  })
})

describe('display helpers', () => {
  it('labels kinds and formats returns', () => {
    expect(kindLabel('retirement')).toBe('PPF / EPF / NPS')
    expect(kindLabel('mystery')).toBe('mystery')
    expect(percentText(0.1234)).toBe('12.3%')
    expect(percentText(null)).toBe('—')
    expect(gainClass('5')).toMatch(/emerald/)
    expect(gainClass('-5')).toMatch(/rose/)
    expect(gainClass('0')).toBe('')
  })
  it('finds the financial year of a date', () => {
    expect(financialYear('2026-12-06', 4)).toEqual({ from: '2026-04-01', to: '2027-03-31' })
    expect(financialYear('2027-02-10', 4)).toEqual({ from: '2026-04-01', to: '2027-03-31' })
    expect(financialYear('2026-12-06', 1)).toEqual({ from: '2026-01-01', to: '2026-12-31' })
  })
})
