import { describe, expect, it } from 'vitest'
import { transferAccounts, transferCurrency, transferDescription, transferProblem } from '@/lib/transfer'
import type { Account } from '@/lib/api'

const acct = (over: Partial<Account>): Account => ({
  id: 'x', household_id: 'h', code: '1', name: 'n', type: 'asset', subtype: null, parent_account_id: null,
  normal_balance: 'debit', currency: null, is_active: true, is_heading: false, system_locked: false,
  opening_balance: '0', current_balance: '0', balance_currency: 'INR', balance_approx: false, balance_mixed: false,
  is_cash: false, ...over,
})
const accounts = [
  acct({ id: 'bank', code: '1121', name: 'Mashreq', currency: 'AED' }),
  acct({ id: 'cash', code: '1110', name: 'Cash on Hand' }),
  acct({ id: 'card', code: '2110', name: 'Visa', type: 'liability', normal_balance: 'credit' }),
  acct({ id: 'inr', code: '1122', name: 'HDFC', currency: 'INR' }),
  acct({ id: 'food', code: '5300', name: 'Food', type: 'expense' }),
  acct({ id: 'head', code: '1100', name: 'Cash & Bank', is_heading: true }),
  acct({ id: 'old', code: '1130', name: 'Closed', is_active: false }),
]

describe('transferAccounts', () => {
  it('offers postable, active asset and liability accounts only', () => {
    expect(transferAccounts(accounts).map((a) => a.id)).toEqual(['cash', 'bank', 'inr', 'card'])
  })
})

describe('transferProblem', () => {
  const ok = { fromId: 'bank', toId: 'cash', amount: '500' }
  it('is null for a valid transfer, including a card payment', () => {
    expect(transferProblem(ok, accounts)).toBeNull()
    expect(transferProblem({ fromId: 'bank', toId: 'card', amount: '1,200.50' }, accounts)).toBeNull()
  })
  it('says what is missing, in form order', () => {
    expect(transferProblem({ ...ok, fromId: '' }, accounts)).toMatch(/leaves/i)
    expect(transferProblem({ ...ok, toId: '' }, accounts)).toMatch(/goes to/i)
    expect(transferProblem({ ...ok, toId: 'bank' }, accounts)).toMatch(/differ/i)
    expect(transferProblem({ ...ok, amount: '' }, accounts)).toMatch(/amount/i)
    expect(transferProblem({ ...ok, amount: '0' }, accounts)).toMatch(/amount/i)
  })
  it('points two currencies to the other form', () => {
    expect(transferProblem({ fromId: 'bank', toId: 'inr', amount: '10' }, accounts)).toMatch(/between currencies/i)
  })
})

describe('transferCurrency', () => {
  it('follows whichever account holds a single currency', () => {
    expect(transferCurrency(accounts, 'cash', 'bank')).toBe('AED')
    expect(transferCurrency(accounts, 'bank', 'cash')).toBe('AED')
    expect(transferCurrency(accounts, 'cash', 'card')).toBeNull()
  })
  it('describes the move', () => {
    expect(transferDescription('Mashreq', 'Cash on Hand')).toBe('Transfer from Mashreq to Cash on Hand')
  })
})
