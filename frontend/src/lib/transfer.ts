import type { Account } from './api'
import { changesCurrency } from './currencyTransfer'
import { toUnits } from './txnForm'

/** Accounts money can move between: postable asset and liability accounts (bank, cash, cards, loans, investments). */
export function transferAccounts(accounts: Account[]): Account[] {
  return accounts
    .filter((a) => a.is_active && !a.is_heading && (a.type === 'asset' || a.type === 'liability'))
    .sort((x, y) => x.code.localeCompare(y.code))
}

export interface TransferInput {
  fromId: string
  toId: string
  amount: string
}

/** The currency a transfer must be in when either account holds only one; null when neither does. */
export function transferCurrency(accounts: Account[], fromId: string, toId: string): string | null {
  const fixed = [fromId, toId].map((id) => accounts.find((a) => a.id === id)?.currency ?? null).filter(Boolean) as string[]
  return fixed[0] ?? null
}

/** Why the transfer cannot be saved yet, in the order the form is filled; null when it can. */
export function transferProblem(t: TransferInput, accounts: Account[]): string | null {
  if (!t.fromId) return 'Choose the account the money leaves.'
  if (!t.toId) return 'Choose the account the money goes to.'
  if (t.fromId === t.toId) return 'The two accounts must differ.'
  if (changesCurrency(accounts, t.fromId, t.toId)) return 'These accounts hold different currencies. Use a transfer between currencies.'
  if (toUnits(t.amount) <= 0n) return 'Enter the amount to move.'
  return null
}

/** The description used when none is typed. */
export function transferDescription(fromName: string, toName: string): string {
  return `Transfer from ${fromName} to ${toName}`
}
