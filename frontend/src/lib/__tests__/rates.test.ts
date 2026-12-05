import { describe, expect, it } from 'vitest'
import { plainRate, rateProblem, replacedRate } from '@/lib/rates'
import type { ExchangeRate } from '@/lib/api'

const ok = { base: 'AED', quote: 'INR', rate: '23.1', day: '2026-12-01' }
const row = (over: Partial<ExchangeRate> = {}): ExchangeRate => ({
  id: 'r1', base_currency: 'GHS', quote_currency: 'INR', rate: '7.7500000000', as_of_date: '2026-11-01',
  is_global: false, ...over,
} as ExchangeRate)

describe('rateProblem', () => {
  it('is null when the rate can be saved', () => {
    expect(rateProblem(ok)).toBeNull()
    expect(rateProblem({ ...ok, rate: '.5' })).toBeNull()
    expect(rateProblem({ ...ok, rate: ' 83 ' })).toBeNull()
  })
  it('says what is missing, one thing at a time, in form order', () => {
    expect(rateProblem({ ...ok, base: '', quote: '', rate: '' })).toMatch(/converting from/i)
    expect(rateProblem({ ...ok, quote: '' })).toMatch(/converting to/i)
    expect(rateProblem({ ...ok, quote: 'AED' })).toMatch(/must differ/i)
    expect(rateProblem({ ...ok, rate: '' })).toMatch(/enter the rate/i)
    expect(rateProblem({ ...ok, day: '' })).toMatch(/valid from/i)
  })
  it('explains a rate that is not a plain number', () => {
    for (const rate of ['23,1', '1,000.5', 'abc', '1e3', '-2', '2.3.4']) {
      expect(rateProblem({ ...ok, rate })).toMatch(/number/i)
    }
  })
  it('refuses zero', () => {
    expect(rateProblem({ ...ok, rate: '0' })).toMatch(/more than zero/i)
    expect(rateProblem({ ...ok, rate: '0.000' })).toMatch(/more than zero/i)
  })
})

describe('replacedRate', () => {
  const list = [row(), row({ id: 'r2', as_of_date: '2026-12-01', rate: '8' }), row({ id: 'r3', as_of_date: '2026-12-01', is_global: true })]
  it('finds the household rate with the same pair and date', () => {
    expect(replacedRate(list, 'GHS', 'INR', '2026-12-01')?.id).toBe('r2')
  })
  it('ignores other dates, other pairs and shared rates', () => {
    expect(replacedRate(list, 'GHS', 'INR', '2026-12-02')).toBeUndefined()
    expect(replacedRate(list, 'AED', 'INR', '2026-12-01')).toBeUndefined()
    expect(replacedRate([row({ is_global: true })], 'GHS', 'INR', '2026-11-01')).toBeUndefined()
  })
})

describe('plainRate', () => {
  it('drops trailing zeros but keeps whole numbers', () => {
    expect(plainRate('7.7500000000')).toBe('7.75')
    expect(plainRate('83.0000000000')).toBe('83')
    expect(plainRate('100')).toBe('100')
    expect(plainRate('0.0435000000')).toBe('0.0435')
  })
})
