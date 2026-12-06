import { describe, expect, it } from 'vitest'
import { cashEffect, forecast, goalProgress, horizonEnd, loanCash, monthKeys, openingCash, recurringCash } from '@/lib/plan'
import type { Account, Goal, LoanDetail, RecurringEntry } from '@/lib/api'

const cash = new Set(['bank'])
const entry = (over: Partial<RecurringEntry>): RecurringEntry => ({
  id: 'r', name: 'Salary', project_id: 'p', currency: 'INR', kind: 'salary', mode: 'post', frequency: 'monthly', interval: 1,
  start_date: '2026-12-01', end_date: null, max_count: null, next_index: 1, generated_count: 1, active: true, next_due: '2027-01-01',
  last_due: '2026-12-01', last_run_at: null, last_error: null, upcoming: [], status: 'active',
  lines: [{ account_id: 'bank', direction: 'debit', amount: '100000' }, { account_id: 'inc', direction: 'credit', amount: '100000' }], ...over,
}) as RecurringEntry

describe('cash effect', () => {
  it('counts money into cash as positive and out as negative', () => {
    expect(cashEffect(entry({}), cash)).toBe(1000000000n)
    expect(cashEffect(entry({ lines: [{ account_id: 'rent', direction: 'debit', amount: '30000' }, { account_id: 'bank', direction: 'credit', amount: '30000' }] }), cash)).toBe(-300000000n)
    expect(cashEffect(entry({ lines: [{ account_id: 'a', direction: 'debit', amount: '5' }, { account_id: 'b', direction: 'credit', amount: '5' }] }), cash)).toBe(0n)
  })
  it('gives up on an amount that is not fixed', () => {
    expect(cashEffect(entry({ lines: [{ account_id: 'bank', direction: 'credit', amount: null }, { account_id: 'x', direction: 'debit', amount: null }] }), cash)).toBeNull()
  })
})

describe('forecast', () => {
  it('lists the recurring cash from the next due date and names the entries it cannot count', () => {
    const rent = entry({ id: '2', name: 'Rent', lines: [{ account_id: 'rent', direction: 'debit', amount: '30000' }, { account_id: 'bank', direction: 'credit', amount: '30000' }] })
    const bill = entry({ id: '3', name: 'Electricity', lines: [{ account_id: 'bank', direction: 'credit', amount: null }, { account_id: 'e', direction: 'debit', amount: null }] })
    const got = recurringCash([entry({}), rent, bill], cash, '2026-12-06', '2027-02-28')
    expect(got.unknown).toEqual(['Electricity'])
    expect(got.items.filter((i) => i.label === 'Salary').map((i) => i.date)).toEqual(['2027-01-01', '2027-02-01'])
  })
  it('stops at the end date and the count', () => {
    expect(recurringCash([entry({ end_date: '2027-01-15' })], cash, '2026-12-06', '2027-06-30').items).toHaveLength(1)
    expect(recurringCash([entry({ max_count: 3 })], cash, '2026-12-06', '2027-06-30').items).toHaveLength(2)
  })
  it('rolls the balance forward month by month, per currency', () => {
    const items = [
      { date: '2027-01-01', amount: 1000000000n, label: 'Salary', currency: 'INR' },
      { date: '2027-01-05', amount: -300000000n, label: 'Rent', currency: 'INR' },
      { date: '2027-02-01', amount: -100000000n, label: 'Loan', currency: 'INR' },
      { date: '2027-01-10', amount: -10000n, label: 'Fee', currency: 'AED' },
    ]
    const out = forecast(new Map([['INR', 500000000n]]), items, '2026-12-06', 3)
    const inr = out.find((c) => c.currency === 'INR')!
    expect(inr.months.map((m) => m.month)).toEqual(['2026-12', '2027-01', '2027-02'])
    expect(inr.months.map((m) => m.closing)).toEqual([500000000n, 1200000000n, 1100000000n])
    expect(out.find((c) => c.currency === 'AED')!.months[1]).toMatchObject({ opening: 0n, outflow: 10000n, closing: -10000n })
  })
  it('knows its month keys and horizon', () => {
    expect(monthKeys('2026-11-20', 3)).toEqual(['2026-11', '2026-12', '2027-01'])
    expect(horizonEnd('2026-12-06', 3)).toBe('2027-02-28')
  })
  it('reads loan installments paid from cash, and the cash held now', () => {
    const loan = { name: 'Car', currency: 'INR', pay_account_id: 'bank', installments: [{ status: 'scheduled', due_date: '2027-01-05', total: '1066.19' }, { status: 'posted', due_date: '2026-12-05', total: '1066.19' }] } as unknown as LoanDetail
    expect(loanCash([loan], cash, '2026-12-06', '2027-03-01').map((i) => [i.date, i.amount])).toEqual([['2027-01-05', -10661900n]])
    expect(loanCash([{ ...loan, pay_account_id: 'other' }], cash, '2026-12-06', '2027-03-01')).toEqual([])
    const accounts = [{ id: 'bank', current_balance: '2500.50', balance_currency: 'INR' }, { id: 'x', current_balance: '9', balance_currency: 'INR' }, { id: 'y', current_balance: null, balance_currency: null }] as Account[]
    expect(openingCash(accounts, new Set(['bank', 'y']))).toEqual(new Map([['INR', 25005000n]]))
  })
})

describe('goalProgress', () => {
  const goal = { id: 'g', name: 'Car', target_amount: '120000', currency: 'INR', target_date: '2027-12-06', account_id: 'sav', notes: null } as Goal
  const acct = (bal: string, cur = 'INR') => [{ id: 'sav', current_balance: bal, balance_currency: cur }] as Account[]
  it('shows progress and what to set aside each month', () => {
    const p = goalProgress(goal, acct('30000'), '2026-12-06')
    expect(p).toMatchObject({ saved: '30000.0000', percent: 25, remaining: '90000.0000', monthsLeft: 12, perMonth: '7500.0000', reached: false, mismatch: false })
  })
  it('notices a goal that is reached, has no date, or a different currency', () => {
    expect(goalProgress(goal, acct('150000'), '2026-12-06')).toMatchObject({ reached: true, percent: 100, perMonth: null })
    expect(goalProgress({ ...goal, target_date: null }, acct('1'), '2026-12-06')).toMatchObject({ monthsLeft: null, perMonth: null })
    expect(goalProgress(goal, acct('30000', 'AED'), '2026-12-06')).toMatchObject({ mismatch: true, saved: null })
  })
})
