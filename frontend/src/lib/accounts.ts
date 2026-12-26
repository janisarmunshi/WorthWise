import type { Account } from './api'

/**
 * An account as people read it: code then name. Codes are hidden ("") from people who can't open
 * every project, and then only the name shows.
 */
export function accountLabel(a: { code: string; name: string }, sep = ' — '): string {
  return a.code ? `${a.code}${sep}${a.name}` : a.name
}

/** Accounts only the app posts to: Currency exchange and the two advance accounts. */
const APP_ONLY = new Set(['currency_exchange', 'advance_received', 'advance_paid'])

/** Accounts a transaction line may post to: active, non-heading, not app-only; by code. */
export function postingAccounts(accounts: Account[]): Account[] {
  return accounts
    .filter((a) => a.is_active && !a.is_heading && !APP_ONLY.has(a.system_key ?? ''))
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

/**
 * Where a dropdown goes, from its input's top and bottom in a window ``height`` tall: below when
 * there is room, else on the roomier side, never taller than the space there.
 */
export function listPlacement(top: number, bottom: number, height: number): { up: boolean; max: number } {
  const full = 384
  const below = height - bottom - 8
  const above = top - 8
  const up = below < 240 && above > below
  return { up, max: Math.max(120, Math.min(full, up ? above : below)) }
}

/** Accounts flagged cash-or-bank, and everything under them (mirrors the server's rule). */
export function cashAccountIds(accounts: Pick<Account, 'id' | 'parent_account_id' | 'is_cash'>[]): Set<string> {
  const children = new Map<string, string[]>()
  for (const a of accounts) {
    if (a.parent_account_id) children.set(a.parent_account_id, [...(children.get(a.parent_account_id) ?? []), a.id])
  }
  const out = new Set<string>()
  const stack = accounts.filter((a) => a.is_cash).map((a) => a.id)
  while (stack.length) {
    const id = stack.pop()!
    if (!out.has(id)) { out.add(id); stack.push(...(children.get(id) ?? [])) }
  }
  return out
}
