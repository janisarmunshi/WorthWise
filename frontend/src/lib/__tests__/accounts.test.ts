import { describe, expect, it } from 'vitest'
import { accountLabel, editRules, enterAction, filterAccounts, postingAccounts, listPlacement } from '@/lib/accounts'
import type { Account } from '@/lib/api'

function acct(code: string, name: string, over: Partial<Account> = {}): Account {
  return {
    id: code, household_id: 'h', code, name, type: 'expense', subtype: null, parent_account_id: null,
    normal_balance: 'debit', currency: null, is_active: true, is_heading: false, system_locked: false,
    opening_balance: '0', current_balance: '0', balance_currency: null, balance_approx: false,
    balance_mixed: false, is_cash: false, ...over,
  }
}

const accounts = [
  acct('5200', "Maid's salary"),
  acct('5100', 'Groceries'),
  acct('5000', 'Household', { is_heading: true }),
  acct('5150', 'Old', { is_active: false }),
  acct('1100', 'Cash', { type: 'asset' }),
]

describe('postingAccounts', () => {
  it('drops headings and inactive accounts, sorted by code', () => {
    expect(postingAccounts(accounts).map((a) => a.code)).toEqual(['1100', '5100', '5200'])
  })
})

describe('filterAccounts', () => {
  it('matches code prefix', () => {
    expect(filterAccounts(postingAccounts(accounts), '51').map((a) => a.code)).toEqual(['5100'])
  })
  it('matches name substring case-insensitively', () => {
    expect(filterAccounts(postingAccounts(accounts), 'maid').map((a) => a.name)).toEqual(["Maid's salary"])
  })
  it('returns all for empty query', () => {
    expect(filterAccounts(accounts, '  ')).toHaveLength(accounts.length)
  })
})

describe('enterAction', () => {
  it('Enter on a filled picker with nothing typed keeps the value and moves on', () => {
    expect(enterAction('', true)).toBe('advance')
    expect(enterAction('  ', true)).toBe('advance')
  })
  it('picks the highlighted match only once the user has typed or used the arrows', () => {
    expect(enterAction('rent', true)).toBe('pick')
    expect(enterAction('', true, true)).toBe('pick')
  })
  it('never picks the first account of an untouched list', () => {
    expect(enterAction('', true)).toBe('advance')
  })
  it('typed text with no match moves on without changing the value', () => {
    expect(enterAction('zzz', false)).toBe('advance')
  })
})

describe('editRules', () => {
  it('lets an ordinary account be renamed, with the code shown but never editable', () => {
    const r = editRules(acct('5100', 'Groceries'))
    expect(r.canRename).toBe(true)
    expect(r.codeNote).toBe("The code can't be changed")
    expect(r.nameNote).toBeNull()
  })
  it('protects the name of a system account and says why', () => {
    const r = editRules(acct('3100', 'Opening Balance', { system_locked: true }))
    expect(r.canRename).toBe(false)
    expect(r.nameNote).toBe('System account: the name is protected')
    expect(r.codeNote).toBe("The code can't be changed")
  })
})

describe('listPlacement', () => {
  it('opens below at full height when there is room', () => {
    expect(listPlacement(100, 130, 900)).toEqual({ up: false, max: 384 })
  })
  it('shrinks to the space below', () => {
    expect(listPlacement(384, 416, 708)).toEqual({ up: false, max: 284 })
  })
  it('opens upward near the bottom of the window', () => {
    expect(listPlacement(600, 632, 708)).toEqual({ up: true, max: 384 })
  })
  it('never gets too small to use', () => {
    expect(listPlacement(50, 82, 150).max).toBe(120)
  })
})

describe('accountLabel', () => {
  it('puts the code before the name', () => {
    expect(accountLabel(acct('5100', 'Groceries'))).toBe('5100 — Groceries')
    expect(accountLabel(acct('5100', 'Groceries'), ' ')).toBe('5100 Groceries')
  })
  it('shows only the name when the code is hidden from this person', () => {
    expect(accountLabel(acct('', 'Groceries'))).toBe('Groceries')
    expect(accountLabel(acct('', 'Groceries'), ' ')).toBe('Groceries')
  })
})
