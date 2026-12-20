import type { DepositCompounding, DepositIn, DepositInterestMode, DepositUpcoming, HoldingKind } from './api'
import type { Upcoming } from './dashboard'
import { normalizeAmount, toUnits } from './txnForm'

export const isDepositKind = (kind: HoldingKind): boolean => kind === 'fixed_deposit' || kind === 'recurring_deposit'

const TITLES: Record<string, string> = { instalment: 'RD instalment', interest: 'Interest to confirm', maturity: 'Maturity' }
export const eventTitle = (e: { kind: string }): string => TITLES[e.kind] ?? e.kind

/** Deposit events due soon, as items for the dashboard's "Coming up" list. */
export function depositUpcoming(items: DepositUpcoming[]): Upcoming[] {
  return items.map((i) => ({
    id: i.event_id,
    name: `${i.holding_name}: ${eventTitle(i)}`,
    date: i.due_date,
    amount: i.expected,
    currency: i.currency,
    mode: i.kind === 'instalment' ? 'post' as const : 'draft' as const,
    overdue: i.overdue,
    ...(i.kind === 'interest' || i.kind === 'maturity' ? { estimate: true } : {}),
    ...(i.last_error ? { error: i.kind === 'instalment' ? `RD instalment failed: ${i.last_error}` : i.last_error } : {}),
  }))
}

export interface DepositForm {
  start: string
  maturity: string
  amount: string
  instalment: string
  payAccountId: string
  running: boolean
}

/** The first thing wrong with a new deposit, in plain words; null when it can be saved. */
export function validateDeposit(kind: HoldingKind, f: DepositForm): string | null {
  if (!f.maturity || !f.start || f.maturity <= f.start) return 'Choose the maturity date after the start date'
  if (kind === 'recurring_deposit' && toUnits(f.instalment) <= 0n) return 'Enter the monthly instalment'
  if (!f.payAccountId && (kind === 'recurring_deposit' || !f.running)) return 'Choose the account the money comes from'
  return null
}

/** Everything the deposit fields collect for a new deposit. */
export interface DepositDraft extends DepositForm {
  ref: string
  rate: string
  compounding: DepositCompounding
  interestMode: DepositInterestMode
}

export const emptyDeposit = (today: string): DepositDraft => ({
  start: today, maturity: '', amount: '', instalment: '', payAccountId: '', running: false,
  ref: '', rate: '', compounding: 'quarterly', interestMode: 'kept',
})

/** The terms to send with a new deposit holding. For a new RD the first instalment is the amount. */
export function toDepositIn(kind: HoldingKind, f: DepositDraft): DepositIn {
  const rd = kind === 'recurring_deposit'
  return {
    deposit_ref: f.ref.trim() || null,
    start_date: f.start,
    maturity_date: f.maturity,
    rate: normalizeAmount(f.rate) ?? '0',
    compounding: f.compounding,
    interest_mode: f.interestMode,
    amount: (rd && !f.running ? normalizeAmount(f.instalment) : normalizeAmount(f.amount)) ?? '0',
    instalment: rd ? normalizeAmount(f.instalment) : null,
    pay_account_id: f.payAccountId || null,
    running: f.running,
  }
}

/** Only a waiting interest or maturity is an estimate; an instalment is a fixed amount. */
export const showsEstimate = (e: { kind: string; status: string }): boolean => e.status === 'waiting' && e.kind !== 'instalment'

/** TDS may be left empty (nothing deducted); anything typed must be an amount. */
export const tdsProblem = (text: string): string | null =>
  text.trim() === '' || normalizeAmount(text) !== null ? null : 'Enter TDS as an amount, or leave it empty'
