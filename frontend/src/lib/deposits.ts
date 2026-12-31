import type { DepositCompounding, DepositIn, DepositInterestMode, DepositTermsUpdate, DepositUpcoming, HoldingKind } from './api'
import type { Upcoming } from './dashboard'
import { normalizeAmount, toUnits } from './txnForm'
import { formatMoney } from './money'

export const isDepositKind = (kind: HoldingKind): boolean => kind === 'fixed_deposit' || kind === 'recurring_deposit'

const TITLES: Record<string, string> = { instalment: 'RD instalment', interest: 'Interest to confirm', maturity: 'Maturity' }
/** What happened, once it has: a confirmed or skipped interest is just "Interest", a confirmed maturity "Matured". */
const DONE: Record<string, string> = { interest: 'Interest', maturity: 'Matured' }
/** An event's name; without a status (the dashboard's upcoming list) it is still waiting. */
export const eventTitle = (e: { kind: string; status?: string }): string => {
  if (e.status === 'confirmed' || (e.status === 'skipped' && e.kind === 'interest')) return DONE[e.kind] ?? TITLES[e.kind] ?? e.kind
  return TITLES[e.kind] ?? e.kind
}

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
    ...(i.kind === 'interest' || i.kind === 'maturity' ? { estimate: true, confirm: { holdingId: i.holding_id, eventId: i.event_id } } : {}),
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
  interestMode?: DepositInterestMode
  /** checked when given: the create form sends it */
  rate?: string
}

/** A deposit's yearly rate: above 0 and at most 50%, as the server takes it. */
export function rateProblem(rate: string): string | null {
  const r = normalizeAmount(rate)
  if (r === null || toUnits(r) <= 0n) return 'Enter the interest rate'
  if (toUnits(r) > toUnits('50')) return 'The rate can’t be more than 50% a year'
  return null
}

/** The first thing wrong with a new deposit, in plain words; null when it can be saved. */
export function validateDeposit(kind: HoldingKind, f: DepositForm): string | null {
  if (f.rate !== undefined && rateProblem(f.rate)) return rateProblem(f.rate)
  if (!f.maturity || !f.start || f.maturity <= f.start) return 'Choose the maturity date after the start date'
  if (kind === 'recurring_deposit' && toUnits(f.instalment) <= 0n) return 'Enter the monthly instalment'
  if (!f.payAccountId && (kind === 'recurring_deposit' || !f.running)) return 'Choose the account the money comes from'
  if (!f.payAccountId && f.interestMode && f.interestMode !== 'kept') return 'Choose the account the interest is paid to'
  return null
}

/** The label of the deposit's account field: optional only for a running FD that keeps its interest. */
export function payAccountLabel(kind: HoldingKind, running: boolean, interestMode: DepositInterestMode): string {
  if (kind === 'recurring_deposit') return 'Instalments are paid from'
  if (!running) return 'Paid from'
  return interestMode === 'kept' ? 'Account the maturity is paid into (optional)' : 'Account the interest and the maturity are paid into'
}

/** A new RD's instalments post on their own, so a recurring entry that already pays it would pay it twice. */
export const rdPaidTwiceNote = (kind: HoldingKind): string | null =>
  kind === 'recurring_deposit' ? 'If a recurring entry already pays this RD, stop it under Recurring, or it will be paid twice.' : null

/** What the bank's balance is compared with: the money paid in (cost), as the server does, not the units. */
export const recordedInDeposit = (h: { units: string; cost: string }): string => h.cost

/** On an RD, instalments paid but not yet recorded would otherwise be booked as interest. */
export const rdBalanceNote = (kind: HoldingKind): string | null =>
  kind === 'recurring_deposit' ? 'Record every instalment already paid as a Buy first: anything above what is recorded is booked as interest.' : null

/** A deposit's units only repeat its amount (one unit is one unit of currency), so they are not shown. */
export const showsUnits = (h: { deposit?: unknown | null }): boolean => !h.deposit

/** What a holding's value shows: a closed deposit says when it closed instead of an estimate of nothing. */
export function holdingValue(h: { market_value: string | null; estimated: boolean; deposit?: { closed_on: string | null } | null }): { amount: string | null; note: string | null } {
  if (h.deposit?.closed_on) return { amount: null, note: `Closed on ${h.deposit.closed_on}` }
  return { amount: h.market_value, note: h.market_value && h.estimated ? 'estimated' : null }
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

/** Terms for a deposit entered before deposits had them: its money is already in the holding. */
export interface LaterTerms {
  ref: string
  rate: string
  /** when it was opened, if known: lines up the RD's instalment days; empty means today */
  start: string
  maturity: string
  instalment: string
  compounding: DepositCompounding
  interestMode: DepositInterestMode
  payAccountId: string
  /** what the bank shows today, if it already added interest; empty to keep what is recorded */
  balance: string
}

export const emptyLaterTerms = (): LaterTerms => ({
  ref: '', rate: '', start: '', maturity: '', instalment: '', compounding: 'quarterly', interestMode: 'kept', payAccountId: '', balance: '',
})

/** The first thing wrong, in plain words; null when the details can be saved. */
export function laterTermsProblem(kind: HoldingKind, t: LaterTerms, today: string, held = '0'): string | null {
  const rd = kind === 'recurring_deposit'
  if (rateProblem(t.rate)) return rateProblem(t.rate)
  if (!t.maturity || t.maturity <= today) return 'Choose a maturity date after today'
  if (t.start && t.start > today) return 'The start date can’t be after today'
  if (rd && toUnits(t.instalment) <= 0n) return 'Enter the monthly instalment'
  if (!t.payAccountId && rd) return 'Choose the account the instalments are paid from'
  if (!t.payAccountId && t.interestMode !== 'kept') return 'Choose the account the interest is paid to'
  if (t.balance.trim() && normalizeAmount(t.balance) === null) return 'Enter the bank’s balance as an amount, or leave it empty'
  if (t.balance.trim() && toUnits(t.balance) < toUnits(held)) return `The bank’s balance can’t be less than the ${formatMoney(held, null)} recorded`
  return null
}

/** The interest the bank added before, recorded today when the details are saved; null when there is none. */
export function interestSoFar(t: LaterTerms, held: string): string | null {
  const extra = toUnits(t.balance) - toUnits(held)
  if (!t.balance.trim() || extra <= 0n) return null
  return (Number(extra) / 10000).toFixed(2)
}

export function toLaterTerms(kind: HoldingKind, t: LaterTerms): DepositTermsUpdate & { start_date?: string; balance_today?: string | null } {
  const rd = kind === 'recurring_deposit'
  return {
    deposit_ref: t.ref.trim() || null,
    rate: normalizeAmount(t.rate) ?? '0',
    maturity_date: t.maturity,
    ...(t.start ? { start_date: t.start } : {}),
    compounding: t.compounding,
    interest_mode: t.interestMode,
    ...(rd ? { instalment: normalizeAmount(t.instalment) } : {}),
    pay_account_id: t.payAccountId || null,
    ...(t.balance.trim() ? { balance_today: normalizeAmount(t.balance) } : {}),
  }
}

/** What the confirm-interest, confirm-maturity and close-early dialogs hold. */
export interface Payout {
  on: string
  today: string
  amount: string
  tds: string
  /** a maturity or an early close: the money leaves the deposit and may be renewed */
  maturity: boolean
  payId: string
  renew: string
  rate: string
  until: string
}

/** The first thing wrong with a payout, in plain words; null when it can be sent. */
export function payoutProblem(p: Payout): string | null {
  const amt = normalizeAmount(p.amount)
  const renewAmt = normalizeAmount(p.renew)
  const renewing = p.maturity && !!renewAmt && toUnits(renewAmt) > 0n
  if (!p.on) return 'Choose the date'
  if (p.on > p.today) return 'The date can’t be after today'
  if (tdsProblem(p.tds)) return tdsProblem(p.tds)
  if (amt === null) return 'Enter what the bank paid'
  if (p.maturity && !p.payId) return 'Choose the account the money goes into'
  if (renewing && toUnits(renewAmt!) > toUnits(amt)) return 'You can renew at most what the bank paid'
  if (renewing && rateProblem(p.rate)) return 'Enter a rate above 0 and up to 50% for the renewed deposit'
  if (renewing && (!p.until || p.until <= p.on)) return 'Choose the maturity date of the renewed deposit, after today'
  return null
}

/** The "Change the terms" form; the account rule is the server's: an RD, or interest paid out, needs one. */
export function termsProblem(rd: boolean, t: { rate: string; maturity: string; instalment: string; payId: string; mode: DepositInterestMode }, startDate: string | null): string | null {
  if (rateProblem(t.rate)) return rateProblem(t.rate)
  if (!t.maturity || (startDate && t.maturity <= startDate)) return 'Choose the maturity date after the start date'
  if (rd && toUnits(t.instalment) <= 0n) return 'Enter the monthly instalment'
  if (rd && !t.payId) return 'Choose the account the instalments are paid from'
  if (!t.payId && t.mode !== 'kept') return 'Choose the account the interest is paid to'
  return null
}

/** The deposit this one was renewed from, and any renewed out of it, by name; one the viewer can't see is left out. */
export function renewalLinks(id: string, renewedFromId: string | null, list: { id: string; name: string; deposit?: { renewed_from_id: string | null } | null }[]): { from: string | null; into: string[] } {
  return {
    from: renewedFromId ? list.find((x) => x.id === renewedFromId)?.name ?? null : null,
    into: list.filter((x) => x.deposit?.renewed_from_id === id).map((x) => x.name),
  }
}

/** Only the terms the owner changed: an unchanged save sends nothing, and a new reference or account doesn't re-plan. */
export function termsChanges(
  rd: boolean,
  dep: { deposit_ref: string | null; rate: string | null; maturity_date: string | null; compounding: string | null; interest_mode: string | null; instalment: string | null; pay_account_id: string | null },
  f: { ref: string; rate: string; maturity: string; compounding: DepositCompounding; mode: DepositInterestMode; instalment: string; payId: string },
): DepositTermsUpdate {
  const out: DepositTermsUpdate = {}
  const sameAmount = (a: string | null, b: string) => a !== null && toUnits(a) === toUnits(b)
  const ref = f.ref.trim() || null
  if (ref !== (dep.deposit_ref ?? null)) out.deposit_ref = ref
  const rate = normalizeAmount(f.rate)
  if (rate !== null && !sameAmount(dep.rate, rate)) out.rate = rate
  if (f.maturity && f.maturity !== dep.maturity_date) out.maturity_date = f.maturity
  if (f.compounding !== dep.compounding) out.compounding = f.compounding
  if (f.mode !== dep.interest_mode) out.interest_mode = f.mode
  const inst = normalizeAmount(f.instalment)
  if (rd && inst !== null && !sameAmount(dep.instalment, inst)) out.instalment = inst
  if ((f.payId || null) !== (dep.pay_account_id ?? null)) out.pay_account_id = f.payId || null
  return out
}
