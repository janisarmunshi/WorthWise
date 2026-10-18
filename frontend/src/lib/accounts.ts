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
