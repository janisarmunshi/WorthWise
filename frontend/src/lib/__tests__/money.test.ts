import { describe, expect, it } from 'vitest'
import { formatMoney } from '@/lib/money'

describe('formatMoney', () => {
  it('uses 2 decimals for INR and null currency', () => {
    expect(formatMoney('1234.5', 'INR', 2, 'en-US')).toBe('1,234.50')
    expect(formatMoney('0', null, 2, 'en-US')).toBe('0.00')
  })
  it('uses 0 decimals for JPY, rounding half up', () => {
    expect(formatMoney('1234.4', 'JPY', 0, 'en-US')).toBe('1,234')
    expect(formatMoney('1234.5', 'JPY', 0, 'en-US')).toBe('1,235')
  })
  it('handles negatives', () => {
    expect(formatMoney('-1234.567', 'INR', 2, 'en-US')).toBe('-1,234.57')
    expect(formatMoney('-0.001', 'INR', 2, 'en-US')).toBe('0.00')
  })
  it('does not lose precision on large values', () => {
    expect(formatMoney('123456789012.3456', 'INR', 2, 'en-US')).toBe('123,456,789,012.35')
    expect(formatMoney('9007199254740993.995', 'INR', 2, 'en-US')).toBe('9,007,199,254,740,994.00')
  })
  it('carries rounding across digits', () => {
    expect(formatMoney('0.995', 'INR', 2, 'en-US')).toBe('1.00')
  })
})
