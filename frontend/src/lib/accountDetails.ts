import type { Account } from './api'
import { toUnits } from './txnForm'

export type DetailKind = '' | 'bank' | 'card' | 'wallet' | 'cash'

/** The bank, card or wallet fields of an account as typed; every field may be blank. */
export interface DetailsForm {
  kind: DetailKind
  bankName: string
  masked: string
  ifsc: string
  statementDay: string
  dueDay: string
  creditLimit: string
  minPercent: string
}

export const BLANK_DETAILS: DetailsForm = { kind: '', bankName: '', masked: '', ifsc: '', statementDay: '', dueDay: '', creditLimit: '', minPercent: '' }

export function detailsForm(a: Pick<Account, 'details'>): DetailsForm {
  const d = a.details
  if (!d) return BLANK_DETAILS
  return {
    kind: (d.kind ?? '') as DetailKind, bankName: d.bank_name ?? '', masked: d.masked_number ?? '', ifsc: d.ifsc ?? '',
    statementDay: d.statement_day ? String(d.statement_day) : '', dueDay: d.due_day ? String(d.due_day) : '',
    creditLimit: d.credit_limit ? String(Number(d.credit_limit)) : '', minPercent: d.min_due_percent ? String(Number(d.min_due_percent)) : '',
  }
}

/** Why the details cannot be saved yet; null when they can. */
export function detailsProblem(f: DetailsForm): string | null {
  if (/\d{5,}/.test(f.masked)) return 'Keep only the last 4 digits of the number, for example XXXX1234. Full numbers are not stored.'
  if (f.ifsc.trim() && !/^[A-Za-z]{4}0[A-Za-z0-9]{6}$/.test(f.ifsc.trim())) return 'An IFSC code is 4 letters, a 0, then 6 letters or digits, for example HDFC0001234.'
  for (const [label, v] of [['Statement day', f.statementDay], ['Due day', f.dueDay]] as const) {
    if (v.trim() && !(/^\d{1,2}$/.test(v.trim()) && Number(v) >= 1 && Number(v) <= 31)) return `${label} must be a day of the month from 1 to 31.`
  }
  if (f.minPercent.trim() && !(Number(f.minPercent) >= 0 && Number(f.minPercent) <= 100)) return 'The minimum due percentage is between 0 and 100.'
  if (f.creditLimit.trim() && !(Number(f.creditLimit) >= 0)) return 'The credit limit must be a number.'
  return null
}

/** The payload for the server, or null when nothing is filled in (which clears the details). */
export function detailsPayload(f: DetailsForm): Record<string, string | number> | null {
  const out: Record<string, string | number> = {}
  if (f.kind) out.kind = f.kind
  if (f.bankName.trim()) out.bank_name = f.bankName.trim()
  if (f.masked.trim()) out.masked_number = f.masked.trim()
  if (f.ifsc.trim()) out.ifsc = f.ifsc.trim().toUpperCase()
  if (f.statementDay.trim()) out.statement_day = Number(f.statementDay)
  if (f.dueDay.trim()) out.due_day = Number(f.dueDay)
  if (f.creditLimit.trim()) out.credit_limit = f.creditLimit.trim()
  if (f.minPercent.trim()) out.min_due_percent = f.minPercent.trim()
  return Object.keys(out).length ? out : null
}

const pad = (n: number) => String(n).padStart(2, '0')

/** The next date on or after `today` that falls on `day` of the month (a 31st falls on a month's last day). */
export function nextDayOfMonth(day: number, today: string): string {
  const [y, m, d] = today.split('-').map(Number)
  const at = (year: number, month: number) => {
    const last = new Date(Date.UTC(year, month, 0)).getUTCDate()
    return `${year}-${pad(month)}-${pad(Math.min(day, last))}`
  }
  const thisMonth = at(y, m)
  if (thisMonth >= `${y}-${pad(m)}-${pad(d)}`) return thisMonth
  return m === 12 ? at(y + 1, 1) : at(y, m + 1)
}

/** What a card statement asks you to pay at least: the balance times the percentage, to the cent. */
export function minimumDue(balance: string, percent: string | number | null | undefined): string | null {
  if (percent === null || percent === undefined || percent === '') return null
  const owed = toUnits(balance.replace('-', ''))
  const pct = BigInt(Math.round(Number(percent) * 100))
  const units = (owed * pct) / 10000n
  const cents = units / 100n * 100n
  const text = cents.toString().padStart(5, '0')
  return `${text.slice(0, -4)}.${text.slice(-4)}`
}

export interface CardDue {
  id: string
  name: string
  date: string
  owed: string | null
  minimum: string | null
  currency: string | null
}

/** Credit cards under liabilities with a due day and something owed (the same cards the morning email
 * lists): the next due date, the amount owed and the estimated minimum. */
export function cardDues(accounts: Account[], today: string): CardDue[] {
  return accounts
    .filter((a) => a.is_active && !a.is_heading && a.normal_balance === 'credit' && a.details?.kind === 'card' && a.details.due_day)
    .map((a) => {
      const owed = a.current_balance && Number(a.current_balance) > 0 ? a.current_balance : null
      return { id: a.id, name: a.name, date: nextDayOfMonth(a.details!.due_day!, today), owed, minimum: owed ? minimumDue(owed, a.details!.min_due_percent) : null, currency: a.balance_currency }
    })
    .filter((c) => c.owed !== null)
    .sort((x, y) => x.date.localeCompare(y.date))
}
