import { describe, expect, it } from 'vitest'
import { canSeeTab, projectAccess, vaultAccess } from '@/lib/permissions'

describe('tab permissions', () => {
  it('hides Vaults without vault.read and Members without member.manage', () => {
    expect(canSeeTab('vaults', ['report.view'])).toBe(false)
    expect(canSeeTab('vaults', ['vault.read'])).toBe(true)
    expect(canSeeTab('members', ['vault.read'])).toBe(false)
    expect(canSeeTab('members', ['member.manage'])).toBe(true)
    expect(canSeeTab('transactions', [])).toBe(true)
  })

  it('vault form needs vault.manage', () => {
    expect(vaultAccess(['vault.read'])).toEqual({ canRead: true, canManage: false })
    expect(vaultAccess(['vault.read', 'vault.manage'])).toEqual({ canRead: true, canManage: true })
  })

  it('Projects tab and project setup need project.manage', () => {
    expect(canSeeTab('projects', ['transaction.create'])).toBe(false)
    expect(canSeeTab('projects', ['project.manage'])).toBe(true)
    expect(projectAccess(['report.view'])).toEqual({ canManage: false })
    expect(projectAccess(['project.manage'])).toEqual({ canManage: true })
  })

  it('hides entry-only screens from people who cannot enter entries', () => {
    const readOnly = ['report.view', 'vault.read', 'transaction.view_shadow']
    for (const tab of ['import', 'rules', 'reconcile', 'recurring']) {
      expect(canSeeTab(tab, readOnly)).toBe(false)
      expect(canSeeTab(tab, ['transaction.create'])).toBe(true)
    }
    for (const tab of ['dashboard', 'transactions', 'reports', 'accounts', 'loans', 'investments', 'plan', 'budgets', 'envelope']) {
      expect(canSeeTab(tab, readOnly)).toBe(true)
    }
  })

  it('hides the envelope budget from a nominee limited to some projects', () => {
    const nominee = ['report.view', 'vault.read', 'transaction.view_shadow']
    expect(canSeeTab('envelope', nominee, { limitedNominee: true })).toBe(false)
    expect(canSeeTab('envelope', nominee, { limitedNominee: false })).toBe(true)
    expect(canSeeTab('reports', nominee, { limitedNominee: true })).toBe(true)
  })
})

import { accountAccess, entryAccess } from '@/lib/permissions'
import { cashAccountIds } from '@/lib/accounts'
import type { Account } from '@/lib/api'

describe('role rights in the screens', () => {
  it('editors create accounts, members and auditors do not', () => {
    expect(accountAccess(['transaction.create', 'account.manage']).canManage).toBe(true)
    expect(accountAccess(['transaction.create']).canManage).toBe(false)
  })
  it('auditors enter journal entries only', () => {
    expect(entryAccess(['transaction.create'])).toEqual({ canEnter: true, journalOnly: false })
    expect(entryAccess(['transaction.journal'])).toEqual({ canEnter: true, journalOnly: true })
    expect(entryAccess(['report.view'])).toEqual({ canEnter: false, journalOnly: false })
  })
  it('cash accounts are the flagged ones and everything under them', () => {
    const a = (id: string, parent: string | null, is_cash = false) => ({ id, parent_account_id: parent, is_cash }) as Account
    const ids = cashAccountIds([a('cash', null, true), a('bank', 'cash'), a('hdfc', 'bank'), a('food', null)])
    expect([...ids].sort()).toEqual(['bank', 'cash', 'hdfc'])
  })
})
