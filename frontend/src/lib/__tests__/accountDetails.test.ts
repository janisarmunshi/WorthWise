import { describe, expect, it } from 'vitest'
import { BLANK_DETAILS, cardDues, detailsPayload, detailsProblem, minimumDue, nextDayOfMonth } from '@/lib/accountDetails'
import type { Account } from '@/lib/api'

describe('details form', () => {
  it('sends only what is filled in, and nothing at all when blank', () => {
    expect(detailsPayload(BLANK_DETAILS)).toBeNull()
    expect(detailsPayload({ ...BLANK_DETAILS, kind: 'card', dueDay: '25', ifsc: ' hdfc0001234 ', minPercent: '5' })).toEqual({ kind: 'card', due_day: 25, ifsc: 'HDFC0001234', min_due_percent: '5' })
  })
  it('refuses a full number, a bad IFSC and a bad day', () => {
    expect(detailsProblem({ ...BLANK_DETAILS, masked: '1234567890' })).toMatch(/last 4 digits/i)
    expect(detailsProblem({ ...BLANK_DETAILS, masked: 'XXXX1234' })).toBeNull()
    expect(detailsProblem({ ...BLANK_DETAILS, ifsc: 'ABC' })).toMatch(/IFSC/)
    expect(detailsProblem({ ...BLANK_DETAILS, dueDay: '32' })).toMatch(/1 to 31/)
    expect(detailsProblem({ ...BLANK_DETAILS, minPercent: '120' })).toMatch(/0 and 100/)
  })
})

describe('card dates and minimum due', () => {
  it('finds the next due date, using the last day of a short month', () => {
    expect(nextDayOfMonth(25, '2026-12-06')).toBe('2026-12-25')
    expect(nextDayOfMonth(5, '2026-12-06')).toBe('2027-01-05')
    expect(nextDayOfMonth(6, '2026-12-06')).toBe('2026-12-06')
    expect(nextDayOfMonth(31, '2027-02-10')).toBe('2027-02-28')
    expect(nextDayOfMonth(15, '2026-12-31')).toBe('2027-01-15')
  })
  it('estimates the minimum due from the percentage, in whole cents', () => {
    expect(minimumDue('12345.67', 5)).toBe('617.2800')
    expect(minimumDue('1000', '5')).toBe('50.0000')
    expect(minimumDue('1000', null)).toBeNull()
  })
  it('lists cards that owe something, soonest first', () => {
    const card = (over: Partial<Account>): Account => ({ id: 'c', name: 'Visa', is_active: true, is_heading: false, normal_balance: 'credit', current_balance: '2000', balance_currency: 'INR', details: { kind: 'card', due_day: 25, min_due_percent: '5' }, ...over }) as Account
    const got = cardDues([card({}), card({ id: 'd', name: 'Amex', details: { kind: 'card', due_day: 10 } }), card({ id: 'z', current_balance: '0' }), card({ id: 'n', details: null })], '2026-12-06')
    expect(got.map((c) => [c.name, c.date, c.minimum])).toEqual([['Amex', '2026-12-10', null], ['Visa', '2026-12-25', '100.0000']])
  })
  it('picks cards the way the morning email does: a credit card under liabilities', () => {
    const card = (over: Partial<Account>): Account => ({ id: 'c', name: 'Visa', is_active: true, is_heading: false, normal_balance: 'credit', current_balance: '2000', balance_currency: 'INR', details: { kind: 'card', due_day: 25 }, ...over }) as Account
    const got = cardDues([
      card({}),
      card({ id: 'b', name: 'Savings', details: { kind: 'bank', due_day: 10 } }),
      card({ id: 'u', name: 'No kind', details: { due_day: 10 } }),
      card({ id: 'a', name: 'Under assets', normal_balance: 'debit' }),
    ], '2026-12-06')
    expect(got.map((c) => c.name)).toEqual(['Visa'])
  })
})
