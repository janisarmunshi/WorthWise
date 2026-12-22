import type { Account, CurrencyTransferBody, Transaction } from './api'
import { localToday } from './dates'
import { formatMoney } from './money'
import { normalizeAmount, plainAmount, toUnits, unitsToString } from './txnForm'

export interface TransferSideState {
  project_id: string
  account_id: string
  currency: string
  amount: string
}

export interface CurrencyTransferState {
  date: string
  description: string
  notes: string
  reference_no: string
  payee_id: string
  sent: TransferSideState
  arrived: TransferSideState
  /** On top of the amount sent, in the sending currency. */
  fee: string
}

/** What the server writes when no description is typed; a correction shows these as blank. */
const NEUTRAL = new Set(['Currency transfer sent', 'Currency transfer received'])

/** The currency an account is fixed to, if any. */
const fixedCurrency = (accounts: Account[], id: string) => accounts.find((a) => a.id === id)?.currency ?? null

/** Whether money going between these two accounts must change currency. */
export function changesCurrency(accounts: Account[], fromId: string, toId: string): boolean {
  const from = fixedCurrency(accounts, fromId)
  const to = fixedCurrency(accounts, toId)
  return from !== null && to !== null && from !== to
}

/** Choosing an account sets the currency when the account holds only one. */
export function withAccount(side: TransferSideState, id: string, accounts: Account[]): TransferSideState {
  return { ...side, account_id: id, currency: fixedCurrency(accounts, id) ?? side.currency }
}

export function newCurrencyTransfer(
  accounts: Account[],
  start: { project_id: string; date?: string; description?: string; notes?: string; reference_no?: string; payee_id?: string; currency: string; fromId: string; toId: string; amount: string },
): CurrencyTransferState {
  const side = (id: string, currency: string, amount: string) =>
    withAccount({ project_id: start.project_id, account_id: '', currency, amount }, id, accounts)
  return {
    date: start.date || localToday(),
    description: start.description ?? '', notes: start.notes ?? '', reference_no: start.reference_no ?? '', payee_id: start.payee_id ?? '',
    sent: side(start.fromId, start.currency, start.amount),
    arrived: side(start.toId, '', ''),
    fee: '',
  }
}

/** Why the transfer cannot be saved yet, in the order the form is filled; null when it can. */
export function currencyTransferProblem(s: CurrencyTransferState): string | null {
  const amount = (v: string) => {
    const n = normalizeAmount(v)
    return n !== null && (n.split('.')[1] ?? '').length <= 4 ? toUnits(v) : -1n
  }
  if (!s.date) return 'Choose the date.'
  if (!s.sent.account_id) return 'Choose the account the money leaves.'
  if (!s.sent.currency) return 'Choose the currency that was sent.'
  if (amount(s.sent.amount) <= 0n) return 'Enter the amount sent.'
  if (s.fee.trim() !== '' && amount(s.fee) < 0n) return 'Enter the fee as a plain amount, or leave it empty.'
  if (!s.arrived.account_id) return 'Choose the account the money goes to.'
  if (s.sent.account_id === s.arrived.account_id) return 'The two accounts must differ.'
  if (!s.arrived.currency) return 'Choose the currency that arrived.'
  if (s.sent.currency === s.arrived.currency) return `Both sides are in ${s.sent.currency}. Use an ordinary transfer for that.`
  if (amount(s.arrived.amount) <= 0n) return 'Enter the amount that arrived.'
  return null
}

/** Builds the API body. Amounts stay strings so no float conversion happens. */
export function currencyTransferBody(s: CurrencyTransferState): CurrencyTransferBody {
  const side = (x: TransferSideState) => ({ ...x, amount: normalizeAmount(x.amount) ?? x.amount })
  return {
    date: s.date,
    description: s.description.trim() || null,
    notes: s.notes.trim() || null,
    reference_no: s.reference_no.trim() || null,
    payee_id: s.payee_id || null,
    sent: side(s.sent),
    arrived: side(s.arrived),
    fee: normalizeAmount(s.fee) ?? '0',
  }
}

/** What leaves the sending account: the amount sent plus the fee. */
export const totalLeaving = (s: CurrencyTransferState): string => unitsToString(toUnits(s.sent.amount) + toUnits(s.fee))

/**
 * Fills the form from the two saved halves (given in any order). Null when they are not the two
 * halves of one transfer. Duplicate dates it today; correct keeps its date.
 */
export function fromHalves(a: Transaction, b: Transaction, accounts: Account[], mode: 'correct' | 'duplicate'): CurrencyTransferState | null {
  const exchange = accounts.find((x) => x.system_key === 'currency_exchange')?.id
  const isSent = (t: Transaction) => t.lines.some((l) => l.account_id === exchange && l.direction === 'debit')
  const [sent, arrived] = isSent(a) ? [a, b] : [b, a]
  const left = sent.lines.find((l) => l.direction === 'credit')
  const put = sent.lines.find((l) => l.account_id === exchange && l.direction === 'debit')
  const got = arrived.lines.find((l) => l.direction === 'debit')
  if (!exchange || !left || !put || !got || got.account_id === exchange) return null
  const fee = toUnits(left.primary_amount) - toUnits(put.primary_amount)
  return {
    date: mode === 'duplicate' ? localToday() : sent.date,
    description: sent.description && !NEUTRAL.has(sent.description) ? sent.description : '',
    notes: sent.notes ?? '', reference_no: sent.reference_no ?? '', payee_id: sent.payee_id ?? '',
    sent: { project_id: sent.project_id, account_id: left.account_id, currency: sent.currency, amount: plainAmount(toUnits(put.primary_amount)) },
    arrived: { project_id: arrived.project_id, account_id: got.account_id, currency: arrived.currency, amount: plainAmount(toUnits(got.primary_amount)) },
    fee: fee > 0n ? plainAmount(fee) : '',
  }
}

const plain = (n: number, digits: number) => n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: digits })

/**
 * What the exchange came to, for reading only (the books hold the two typed amounts). ``dayRate`` is
 * how much of the arriving currency one unit of the sending currency was worth that day.
 */
export function rateSummary(s: CurrencyTransferState, dayRate: number | null): string | null {
  const sent = Number(normalizeAmount(s.sent.amount))
  const arrived = Number(normalizeAmount(s.arrived.amount))
  const { currency: from } = s.sent
  const { currency: to } = s.arrived
  if (!(sent > 0) || !(arrived > 0) || !from || !to || from === to) return null
  const got = arrived / sent
  // said the way round that gives a number above 1: "GHS 19.50 for each GBP", never "GBP 0.0513 for each GHS"
  const say = (rate: number) => (got >= 1 ? plain(rate, 4) : plain(1 / rate, 4))
  const first = got >= 1 ? `You got ${to} ${say(got)} for each ${from}.` : `You paid ${from} ${say(got)} for each ${to}.`
  if (!dayRate || !(dayRate > 0)) return `${first} There is no saved rate for that day to compare it with.`
  const gap = sent * dayRate - arrived
  const amount = `${to} ${formatMoney(Math.abs(gap).toFixed(4), to)}`
  const day = `The saved rate for that day is ${say(dayRate)}`
  if (Math.abs(gap) < sent * dayRate * 0.0005) return `${first} ${day}, about the same.`
  return gap > 0 ? `${first} ${day}, so the exchange cost you about ${amount}.` : `${first} ${day}, so you did about ${amount} better.`
}
