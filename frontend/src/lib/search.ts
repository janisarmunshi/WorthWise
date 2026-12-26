/** Global search: group names, where each result opens, and the keyboard shortcut. */
import type { SearchHit } from '@/lib/api'
import type { OpenRequest } from '@/lib/openRecord'

export const GROUP_LABELS: Record<string, string> = {
  transactions: 'Entries',
  loans: 'Loans',
  lendings: 'Money lent',
  recurring: 'Recurring',
  holdings: 'Deposits and investments',
  accounts: 'Accounts',
  payees: 'Payees',
  todos: 'To-dos',
}

export const SEARCH_COVERS = 'entries, loans, money lent, recurring entries, deposits, accounts, payees and to-dos'
export const SEARCH_EXAMPLE = 'Try a name and an amount, like Kofi 500'

/** Records open on their own screen; an account or payee opens Transactions filtered to it. */
export function hitToOpenRequest(hit: SearchHit): OpenRequest {
  switch (hit.kind) {
    case 'loans': return { kind: 'loan', id: hit.id }
    case 'lendings': return { kind: 'lending', id: hit.id }
    case 'recurring': return { kind: 'recurring', id: hit.id }
    case 'holdings': return { kind: 'holding', id: hit.id }
    case 'todos': return { kind: 'todo', id: hit.id, folderId: hit.folder_id ?? '' }
    case 'accounts': return { kind: 'transactions-filter', accountId: hit.id }
    case 'payees': return { kind: 'transactions-filter', q: hit.title }
    default: return { kind: 'transaction', id: hit.id }
  }
}

/** Ctrl+K (or ⌘K) anywhere; "/" only when the person is not typing in a field. */
export function isSearchShortcut(e: { key: string; ctrlKey: boolean; metaKey: boolean }, typing: boolean): boolean {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') return true
  return e.key === '/' && !typing && !e.ctrlKey && !e.metaKey
}
