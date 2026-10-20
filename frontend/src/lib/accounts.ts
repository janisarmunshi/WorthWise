import type { Account } from './api'

/** Accounts a transaction line may post to: active, non-heading, ordered by code. */
export function postingAccounts(accounts: Account[]): Account[] {
  return accounts
    .filter((a) => a.is_active && !a.is_heading)
    .sort((a, b) => a.code.localeCompare(b.code, undefined, { numeric: true }))
}

/** Matches a code prefix or a case-insensitive name substring. Empty query matches all. */
export function filterAccounts(accounts: Account[], query: string): Account[] {
  const q = query.trim().toLowerCase()
  if (!q) return accounts
  return accounts.filter((a) => a.code.toLowerCase().startsWith(q) || a.name.toLowerCase().includes(q))
}

/**
 * What Enter does in the account picker. Focusing opens the full list, so an untouched list must
 * never pick its first entry over the current value: pick only after typing or arrow keys.
 */
export function enterAction(query: string, hasMatch: boolean, navigated = false): 'pick' | 'advance' {
  return hasMatch && (query.trim() !== '' || navigated) ? 'pick' : 'advance'
}

/** What the edit form allows. The code is never editable; system accounts also keep their name. */
export function editRules(account: Account) {
  return {
    canRename: !account.system_locked,
    codeNote: "The code can't be changed",
    nameNote: account.system_locked ? 'System account: the name is protected' : null,
  }
}

