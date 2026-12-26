import { describe, expect, it } from 'vitest'
import { GROUP_LABELS, hitToOpenRequest, isSearchShortcut } from '@/lib/search'
import type { SearchHit } from '@/lib/api'

const hit = (over: Partial<SearchHit>): SearchHit => ({
  kind: 'transactions', id: 'i1', title: 'Paid Kofi', subtitle: '', project_name: null, date: null,
  amount: null, currency: null, status: null, folder_id: null, ...over,
})

describe('global search helpers', () => {
  it('names every group in plain words', () => {
    expect(GROUP_LABELS).toEqual({
      transactions: 'Entries', loans: 'Loans', lendings: 'Money lent', recurring: 'Recurring',
      holdings: 'Deposits and investments', accounts: 'Accounts', payees: 'Payees', todos: 'To-dos',
    })
  })

  it('opens each kind of result on its own screen', () => {
    expect(hitToOpenRequest(hit({ kind: 'transactions' }))).toEqual({ kind: 'transaction', id: 'i1' })
    expect(hitToOpenRequest(hit({ kind: 'loans' }))).toEqual({ kind: 'loan', id: 'i1' })
    expect(hitToOpenRequest(hit({ kind: 'lendings' }))).toEqual({ kind: 'lending', id: 'i1' })
    expect(hitToOpenRequest(hit({ kind: 'recurring' }))).toEqual({ kind: 'recurring', id: 'i1' })
    expect(hitToOpenRequest(hit({ kind: 'holdings' }))).toEqual({ kind: 'holding', id: 'i1' })
    expect(hitToOpenRequest(hit({ kind: 'todos', folder_id: 'f1' }))).toEqual({ kind: 'todo', id: 'i1', folderId: 'f1' })
    expect(hitToOpenRequest(hit({ kind: 'accounts' }))).toEqual({ kind: 'transactions-filter', accountId: 'i1' })
    expect(hitToOpenRequest(hit({ kind: 'payees', title: 'Kofi' }))).toEqual({ kind: 'transactions-filter', q: 'Kofi' })
  })

  it('opens on Ctrl+K anywhere and on / only when not typing', () => {
    expect(isSearchShortcut({ key: 'k', ctrlKey: true, metaKey: false }, true)).toBe(true)
    expect(isSearchShortcut({ key: 'K', ctrlKey: false, metaKey: true }, false)).toBe(true)
    expect(isSearchShortcut({ key: '/', ctrlKey: false, metaKey: false }, false)).toBe(true)
    expect(isSearchShortcut({ key: '/', ctrlKey: false, metaKey: false }, true)).toBe(false)
    expect(isSearchShortcut({ key: 'k', ctrlKey: false, metaKey: false }, false)).toBe(false)
  })
})
