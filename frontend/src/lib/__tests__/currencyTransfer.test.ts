import { describe, expect, it } from 'vitest'
import {
  changesCurrency, currencyTransferBody, currencyTransferProblem, fromHalves, newCurrencyTransfer, rateSummary, totalLeaving, withAccount,
  type CurrencyTransferState,
} from '@/lib/currencyTransfer'
import { postingAccounts } from '@/lib/accounts'
import type { Account, Transaction } from '@/lib/api'

const acct = (over: Partial<Account>): Account => ({
  id: 'x', household_id: 'h', code: '1', name: 'n', type: 'asset', subtype: null, parent_account_id: null,
  normal_balance: 'debit', currency: null, is_active: true, is_heading: false, system_locked: false,
  opening_balance: '0', current_balance: '0', balance_currency: 'GBP', balance_approx: false, balance_mixed: false,
  is_cash: false, ...over,
})
const accounts = [
  acct({ id: 'barclays', name: 'Barclays', currency: 'GBP' }), acct({ id: 'accra', name: 'House account', currency: 'GHS' }),
  acct({ id: 'cash', name: 'Cash' }), acct({ id: 'ex', name: 'Currency exchange', type: 'equity', system_key: 'currency_exchange', system_locked: true }),
  acct({ id: 'fee', name: 'Exchange loss and gain', type: 'expense', system_key: 'exchange_gain_loss' }),
]
const ok: CurrencyTransferState = {
  date: '2026-03-05', description: '', notes: '', reference_no: '', payee_id: '', fee: '4',
  sent: { project_id: 'p1', account_id: 'barclays', currency: 'GBP', amount: '2,000' },
  arrived: { project_id: 'p2', account_id: 'accra', currency: 'GHS', amount: '39,000' },
}

describe('currency transfer form', () => {
  it('knows when two accounts need it', () => {
    expect(changesCurrency(accounts, 'barclays', 'accra')).toBe(true)
    expect(changesCurrency(accounts, 'barclays', 'cash')).toBe(false)
    expect(changesCurrency(accounts, '', 'accra')).toBe(false)
  })
  it('starts from what was already chosen', () => {
    const s = newCurrencyTransfer(accounts, { project_id: 'p1', date: '2026-03-05', currency: 'USD', fromId: 'barclays', toId: 'accra', amount: '2000', description: 'roof' })
    expect(s.sent).toEqual({ project_id: 'p1', account_id: 'barclays', currency: 'GBP', amount: '2000' })
    expect(s.arrived).toEqual({ project_id: 'p1', account_id: 'accra', currency: 'GHS', amount: '' })
    expect(s.description).toBe('roof')
    expect(withAccount(s.arrived, 'cash', accounts).currency).toBe('GHS') // an account with any currency keeps the choice
  })
  it('says what is missing, in form order', () => {
    expect(currencyTransferProblem(ok)).toBeNull()
    expect(currencyTransferProblem({ ...ok, fee: '' })).toBeNull()
    expect(currencyTransferProblem({ ...ok, date: '' })).toMatch(/date/)
    expect(currencyTransferProblem({ ...ok, sent: { ...ok.sent, account_id: '' } })).toMatch(/leaves/)
    expect(currencyTransferProblem({ ...ok, sent: { ...ok.sent, amount: '0' } })).toMatch(/amount sent/)
    expect(currencyTransferProblem({ ...ok, sent: { ...ok.sent, amount: '1.00001' } })).toMatch(/amount sent/)
    expect(currencyTransferProblem({ ...ok, fee: 'four' })).toMatch(/fee/)
    expect(currencyTransferProblem({ ...ok, arrived: { ...ok.arrived, account_id: 'barclays' } })).toMatch(/differ/)
    expect(currencyTransferProblem({ ...ok, arrived: { ...ok.arrived, currency: 'GBP' } })).toMatch(/ordinary transfer/)
    expect(currencyTransferProblem({ ...ok, arrived: { ...ok.arrived, amount: '' } })).toMatch(/arrived/)
  })
  it('sends plain amounts, and adds the fee to what leaves', () => {
    const b = currencyTransferBody(ok)
    expect([b.sent.amount, b.arrived.amount, b.fee, b.description]).toEqual(['2000', '39000', '4', null])
    expect(currencyTransferBody({ ...ok, fee: '' }).fee).toBe('0')
    expect(totalLeaving(ok)).toBe('2004.0000')
  })
  it('compares with the day rate', () => {
    expect(rateSummary(ok, 19.6)).toBe('You got GHS 19.50 for each GBP. The saved rate for that day is 19.60, so the exchange cost you about GHS 200.00.')
    expect(rateSummary(ok, 19.4)).toMatch(/about GHS 200\.00 better/)
    expect(rateSummary(ok, 19.5)).toMatch(/about the same/)
    expect(rateSummary(ok, null)).toMatch(/no saved rate/)
    expect(rateSummary({ ...ok, fee: '', sent: { ...ok.arrived, amount: '39000' }, arrived: { ...ok.sent, amount: '2000' } }, 1 / 19.4)).toMatch(/^You paid GHS 19\.50 for each GBP\. The saved rate for that day is 19\.40/)
    expect(rateSummary({ ...ok, arrived: { ...ok.arrived, amount: '' } }, 19.6)).toBeNull()
  })
  it('fills itself from the saved halves, whichever comes first', () => {
    const line = (account_id: string, direction: 'debit' | 'credit', primary_amount: string) => ({ account_id, direction, primary_amount })
    const sent = { id: 's', project_id: 'p1', date: '2026-03-05', currency: 'GBP', description: 'Currency transfer sent', notes: 'app', lines: [line('ex', 'debit', '2000.0000'), line('fee', 'debit', '4.0000'), line('barclays', 'credit', '2004.0000')] } as unknown as Transaction
    const arrived = { id: 'a', project_id: 'p2', date: '2026-03-05', currency: 'GHS', description: 'Currency transfer received', lines: [line('accra', 'debit', '39000.0000'), line('ex', 'credit', '39000.0000')] } as unknown as Transaction
    for (const [x, y] of [[sent, arrived], [arrived, sent]]) {
      const s = fromHalves(x, y, accounts, 'correct')!
      expect(s.sent).toEqual({ project_id: 'p1', account_id: 'barclays', currency: 'GBP', amount: '2000.0000' })
      expect(s.arrived).toEqual({ project_id: 'p2', account_id: 'accra', currency: 'GHS', amount: '39000.0000' })
      expect([s.fee, s.description, s.notes, s.date]).toEqual(['4.0000', '', 'app', '2026-03-05'])
    }
    expect(fromHalves(arrived, arrived, accounts, 'correct')).toBeNull()
  })
  it('never offers the exchange account for ordinary entries', () => {
    expect(postingAccounts(accounts).map((a) => a.id)).not.toContain('ex')
    expect(postingAccounts(accounts).map((a) => a.id)).toContain('fee')
  })
})
