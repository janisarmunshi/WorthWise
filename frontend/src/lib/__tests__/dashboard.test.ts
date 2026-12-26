import { describe, expect, it } from 'vitest'
import { budgetFlags, cashAccounts, cell, comingUp, loanUpcoming, upcoming, draftsToEnter } from '@/lib/dashboard'
import type { Upcoming } from '@/lib/dashboard'
import type { Account, Budget, RecurringEntry, ReportData } from '@/lib/api'

const acct = (over: Partial<Account>): Account => ({
  id: 'x', household_id: 'h', code: '1', name: 'n', type: 'asset', subtype: null, parent_account_id: null,
  normal_balance: 'debit', currency: null, is_active: true, is_heading: false, system_locked: false,
  opening_balance: '0', current_balance: '0', balance_currency: 'INR', balance_approx: false, balance_mixed: false,
  is_cash: false, ...over,
})

describe('cell', () => {
  const report = {
    columns: [{ key: 'total:start' }, { key: 'total:end' }], rows: [{ key: 'net_worth', values: ['1', '250.00'] }],
  } as unknown as ReportData
  it('reads a figure by row and column key', () => {
    expect(cell(report, 'net_worth', 'total:end')).toBe('250.00')
  })
  it('is null for anything missing', () => {
    expect(cell(report, 'nope', 'total:end')).toBeNull()
    expect(cell(report, 'net_worth', 'x')).toBeNull()
    expect(cell(undefined, 'net_worth', 'total:end')).toBeNull()
  })
})

describe('cashAccounts', () => {
  const accounts = [
    acct({ id: 'cb', code: '1100', is_cash: true, is_heading: true }),
    acct({ id: 'bank', code: '1120', parent_account_id: 'cb', is_heading: true }),
    acct({ id: 'mash', code: '1121', parent_account_id: 'bank' }),
    acct({ id: 'cashbox', code: '1110', parent_account_id: 'cb' }),
    acct({ id: 'old', code: '1130', parent_account_id: 'bank', is_active: false }),
    acct({ id: 'inv', code: '1200' }),
    acct({ id: 'cards', code: '2100', type: 'liability', is_cash: true, is_heading: true }),
    acct({ id: 'visa', code: '2101', type: 'liability', parent_account_id: 'cards' }),
  ]
  it('lists postable, active accounts under cash and bank, by code; cards are not cash', () => {
    expect(cashAccounts(accounts).map((a) => a.id)).toEqual(['cashbox', 'mash'])
  })
})

const entry = (over: Partial<RecurringEntry>): RecurringEntry => ({
  id: 'r', name: 'Rent', project_id: 'p', currency: 'AED', lines: [
    { account_id: 'a', direction: 'debit', amount: '3000' }, { account_id: 'b', direction: 'credit', amount: '3000' },
  ], mode: 'post', frequency: 'monthly', interval: 1, start_date: '2026-01-05', end_date: null, max_count: null,
  active: true, next_due: '2026-12-05', last_due: null, generated_count: 0, last_run_at: null, last_error: null,
  upcoming: ['2026-12-05', '2027-01-05', '2027-02-05'], status: 'active', ...over,
}) as RecurringEntry

describe('upcoming', () => {
  it('lists dates inside the window, earliest first, with the fixed amount', () => {
    const got = upcoming([entry({}), entry({ id: 'e', name: 'Electricity', upcoming: ['2026-12-20'], lines: [
      { account_id: 'a', direction: 'debit', amount: null }, { account_id: 'b', direction: 'credit', amount: null }] })], '2026-12-06', 30)
    expect(got.map((u) => [u.name, u.date, u.amount])).toEqual([
      ['Rent', '2026-12-05', '3000.0000'], ['Electricity', '2026-12-20', null], ['Rent', '2027-01-05', '3000.0000'],
    ])
    expect(got[0].overdue).toBe(true)
  })
  it('leaves out paused and finished entries and dates beyond the window or the end date', () => {
    expect(upcoming([entry({ active: false })], '2026-12-06')).toEqual([])
    expect(upcoming([entry({ next_due: null })], '2026-12-06')).toEqual([])
    expect(upcoming([entry({ end_date: '2026-12-31' })], '2026-12-06', 90).map((u) => u.date)).toEqual(['2026-12-05'])
  })
})

describe('budgetFlags', () => {
  const b = (over: Partial<Budget>): Budget => ({
    id: 'b', household_id: 'h', project_id: null, name: 'Groceries', kind: 'x', currency: 'INR', period: '2026-12',
    limit_amount: '1000', notes: null, carry_forward: false, spent: '500', is_over_budget: false, missing_rates: [], ...over,
  })
  it('flags budgets that are over or close, worst first', () => {
    const got = budgetFlags([b({ id: '1', spent: '900' }), b({ id: '2', spent: '1200', is_over_budget: true }), b({ id: '3', spent: '100' })], '2026-12')
    expect(got.map((f) => [f.id, f.percent, f.over])).toEqual([['2', 120, true], ['1', 90, false]])
  })
  it('ignores other periods and budgets with no figure', () => {
    expect(budgetFlags([b({ period: '2026-11', spent: '999' }), b({ spent: null })], '2026-12')).toEqual([])
  })
})

describe('loanUpcoming', () => {
  const loan = (over: object) => ({ id: 'l', name: 'Car loan', currency: 'INR', emi: '1066.19', next_due: '2026-12-28', active: true, ...over }) as never
  it('lists installments due within the window, with the EMI as the amount', () => {
    expect(loanUpcoming([loan({})], '2026-12-06').map((u) => [u.name, u.date, u.amount, u.overdue])).toEqual([['Car loan EMI', '2026-12-28', '1066.19', false]])
    expect(loanUpcoming([loan({ next_due: '2027-03-01' })], '2026-12-06')).toEqual([])
    expect(loanUpcoming([loan({ active: false }), loan({ next_due: null })], '2026-12-06')).toEqual([])
    expect(loanUpcoming([loan({ next_due: '2026-12-01' })], '2026-12-06')[0].overdue).toBe(true)
  })
})

describe('draftsToEnter', () => {
  const u = (over: Partial<Upcoming>): Upcoming => ({ id: 'x', name: 'n', date: '2026-12-31', amount: null, currency: 'INR', mode: 'post', overdue: false, ...over })
  it('counts drafts you enter an amount for, not deposit estimates', () => {
    expect(draftsToEnter([u({ mode: 'draft' }), u({ mode: 'draft', estimate: true }), u({ mode: 'post' })])).toBe(1)
  })
})

describe('comingUp', () => {
  const u = (over: Partial<Upcoming>): Upcoming => ({ id: 'x', name: 'n', date: '2026-12-31', amount: null, currency: 'INR', mode: 'post', overdue: false, ...over })
  it('puts overdue items first, then the rest by date and name, and keeps the first few', () => {
    const items = [
      u({ id: 'rent', name: 'Rent', date: '2026-12-21' }),
      u({ id: 'fd', name: 'FD: Interest to confirm', date: '2026-12-01', overdue: true }),
      u({ id: 'emi', name: 'Car EMI', date: '2026-12-21' }),
      u({ id: 'rd', name: 'RD: RD instalment', date: '2026-12-15', overdue: true }),
      u({ id: 'bill', name: 'Bill', date: '2026-12-25' }),
    ]
    expect(comingUp(items).map((x) => x.id)).toEqual(['fd', 'rd', 'emi', 'rent', 'bill'])
    expect(comingUp(items, 2).map((x) => x.id)).toEqual(['fd', 'rd'])
  })
})
