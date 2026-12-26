import type { Account, Template, TemplateLine, Transaction, TxnBody, TxnLine, TxnLineInput } from './api'
import { localToday } from './dates'

export interface FormRow {
  /** Stable React key (rows are added and removed). */
  key: string
  account_id: string
  direction: 'debit' | 'credit'
  /** The primary part, which every member sees. */
  primary: string
  /** The secondary part, which only members with access to the project's full amounts see. */
  secondary: string
  memo: string
  /** The app filled the primary to balance the entry, so it may change it again. */
  auto?: boolean
  /** The same for the secondary. */
  autoSecondary?: boolean
}

export interface FormState {
  project_id: string
  date: string
  currency: string
  description: string
  notes: string
  payee_id: string
  reference_no: string
  status: 'draft' | 'posted'
  lines: FormRow[]
  /** "YYYY-MM" when the entry is received or paid in advance for that month; "" otherwise. */
  advance_month: string
}

let rowSeq = 0
export const newKey = () => `r${++rowSeq}`

export const emptyRow = (direction: 'debit' | 'credit'): FormRow => ({
  key: newKey(), account_id: '', direction, primary: '', secondary: '', memo: '',
})

export function emptyForm(project_id = '', currency = ''): FormState {
  return {
    project_id, date: localToday(), currency, description: '', notes: '', payee_id: '', reference_no: '',
    status: 'posted', lines: [emptyRow('debit'), emptyRow('credit')], advance_month: '',
  }
}

/** Prefills the form from an existing entry. Duplicate dates it today; correct keeps its date. */
export function formFromTransaction(t: Transaction, mode: 'correct' | 'duplicate'): FormState {
  // an advance's lines sit on the advance account; the form shows the income or spending account
  const sources = t.advance_source_accounts ?? []
  return {
    project_id: t.project_id,
    date: mode === 'duplicate' ? localToday() : t.date,
    currency: t.currency,
    description: t.description ?? '',
    notes: t.notes ?? '',
    payee_id: t.payee_id ?? '',
    reference_no: t.reference_no ?? '',
    status: 'posted',
    advance_month: mode === 'correct' ? (t.advance_month ?? '') : '',
    lines: followFirst(t.lines.map((l, i) => ({
      key: newKey(),
      account_id: sources[i] ?? l.account_id,
      direction: l.direction,
      primary: l.primary_amount,
      // a redacted line (shadow_amount null) copies with a blank secondary
      secondary: l.shadow_amount != null && toUnits(l.shadow_amount) > 0n ? l.shadow_amount : '',
      memo: l.memo ?? '',
    }))),
  }
}

export function formFromTemplate(t: Template): FormState {
  const base = emptyForm(t.project_id ?? '')
  return {
    ...base,
    description: t.description ?? '',
    payee_id: t.payee_id ?? '',
    lines: followFirst(t.lines.map((l) => ({
      key: newKey(),
      account_id: l.account_id,
      direction: l.direction,
      primary: l.amount ?? '',
      secondary: '',
      memo: l.memo ?? '',
    }))),
  }
}

/** In a copied two-line entry that balances, the second line's parts keep following the first. */
function followFirst(rows: FormRow[]): FormRow[] {
  if (rows.length !== 2 || rows[0].direction === rows[1].direction || !formTotals(rows).balanced || secondaryUneven(rows)) return rows
  return [rows[0], { ...rows[1], auto: true, autoSecondary: true }]
}

type Part = { value: 'primary'; flag: 'auto' } | { value: 'secondary'; flag: 'autoSecondary' }
const PRIMARY: Part = { value: 'primary', flag: 'auto' }
const SECONDARY: Part = { value: 'secondary', flag: 'autoSecondary' }

/** Sum of one part per side, in 1/10000 units. */
function sides(rows: FormRow[], part: Part['value']) {
  let debit = 0n, credit = 0n
  for (const r of rows) {
    const a = toUnits(r[part])
    if (r.direction === 'debit') debit += a
    else credit += a
  }
  return { debit, credit }
}

/** Today's balancing rule for one part, with that part's own auto flag. */
function rebalancePart(rows: FormRow[], part: Part, editing?: string): FormRow[] {
  const fillable = (r: FormRow) => r.key !== editing && (r[part.flag] === true || r[part.value].trim() === '')
  const typed = sides(rows.filter((r) => !fillable(r)), part.value)
  const short = typed.debit < typed.credit ? 'debit' : 'credit'
  const left = short === 'debit' ? typed.credit - typed.debit : typed.debit - typed.credit
  const target = left > 0n ? rows.find((r) => fillable(r) && r.direction === short) : undefined
  return rows.map((r) => {
    if (!fillable(r)) return r
    if (r === target) return { ...r, [part.value]: plainAmount(left), [part.flag]: true }
    return r[part.flag] ? { ...r, [part.value]: '', [part.flag]: false } : r
  })
}

/**
 * Puts what is left to balance into the first line on the short side that has no typed amount,
 * for Primary and Secondary separately. Typed amounts are never touched, nor is the line being
 * typed in (``editing``).
 */
export function rebalance(rows: FormRow[], editing?: string): FormRow[] {
  return rebalancePart(rebalancePart(rows, PRIMARY, editing), SECONDARY, editing)
}

/** Debit and credit sums of the secondary parts, in 1/10000 units. */
export const secondaryTotals = (rows: FormRow[]) => sides(rows, 'secondary')

/** True when the secondary parts differ between debit and credit (the server refuses that). */
export function secondaryUneven(rows: FormRow[]): boolean {
  const { debit, credit } = secondaryTotals(rows)
  return debit !== credit
}

/**
 * True when a row has a typed secondary that is not a valid amount: not a plain positive number,
 * or more than 4 decimals. ``toUnits`` would quietly read it as 0 or cut it short.
 */
export function secondaryInvalid(rows: FormRow[]): boolean {
  return rows.some((r) => {
    if (r.secondary.trim() === '') return false
    const n = normalizeAmount(r.secondary)
    return n === null || (n.split('.')[1] ?? '').length > 4
  })
}

/** Rows with every secondary part removed: what a member without access may send. */
export const clearSecondary = (rows: FormRow[]): FormRow[] =>
  rows.map((r) => (r.secondary === '' && !r.autoSecondary ? r : { ...r, secondary: '', autoSecondary: false }))

/**
 * Whether the caller may enter a secondary part in ``projectId``. ``all`` is the list with archived
 * projects in it: an entry in an archived project is still looked up there, not treated as no access.
 */
export function secondaryAllowed(
  projectId: string,
  projects: readonly { id: string; full_amounts?: boolean }[],
  all: readonly { id: string; full_amounts?: boolean }[] | undefined,
): boolean {
  const p = all?.find((x) => x.id === projectId) ?? projects.find((x) => x.id === projectId)
  return p?.full_amounts === true
}

const hasSecondary = (rows: FormRow[]) => rows.some((r) => toUnits(r.secondary) > 0n)

/**
 * True when saving an edit or correction would drop a secondary part the entry already has,
 * because access to its project cannot be confirmed. Save is then blocked, never cleared.
 */
export function secondaryAtRisk(
  mode: 'new' | 'edit' | 'correct',
  initial: FormState | undefined,
  secondaryOn: boolean,
): boolean {
  return !secondaryOn && mode !== 'new' && !!initial && hasSecondary(initial.lines)
}

/** What is sent: without access the secondary is cleared, unless clearing it would lose data. */
export function sendableForm(f: FormState, secondaryOn: boolean, atRisk: boolean): FormState {
  return secondaryOn || atRisk ? f : { ...f, lines: clearSecondary(f.lines) }
}

/** A line's total as a 4-place decimal string: primary + secondary. */
export const rowTotal = (r: FormRow): string => unitsToString(toUnits(r.primary) + toUnits(r.secondary))

/** The three figures of a saved line. Without access, Secondary reads 0 and Total equals Primary. */
export function lineParts(l: TxnLine): { primary: string; secondary: string; total: string } {
  return { primary: l.primary_amount, secondary: l.shadow_amount ?? '0', total: l.amount }
}

/** The side for an added line: the short side, otherwise the same side as the last line. */
export function nextDirection(rows: FormRow[]): 'debit' | 'credit' {
  const { debit, credit } = formTotals(rows)
  if (debit !== credit) return debit < credit ? 'debit' : 'credit'
  return rows[rows.length - 1]?.direction ?? 'debit'
}

/** Units as an input value, without trailing zeros: 4000000n -> "400". */
export const plainAmount = (u: bigint) => unitsToString(u).replace(/\.?0+$/, '')

/**
 * Template lines from form rows. Each stores only its primary part: a template never carries a
 * secondary part, so its amounts can be shown to everyone who uses it.
 */
export function templateLines(rows: FormRow[]): TemplateLine[] {
  return rows.filter((r) => r.account_id).map((r) => {
    const raw = r.primary.trim()
    return {
      account_id: r.account_id,
      direction: r.direction,
      amount: raw ? normalizeAmount(raw) ?? raw : null,
      memo: r.memo.trim() || null,
    }
  })
}

/** What a reversal would post: the same accounts with directions swapped. */
export function reversePreview(t: Transaction): { account_id: string; direction: 'debit' | 'credit' }[] {
  return t.lines.map((l) => ({
    account_id: l.account_id,
    direction: l.direction === 'debit' ? 'credit' : 'debit',
  }))
}

/**
 * Which actions to offer, by status and permission only (ruling R11). A reversed entry offers
 * nothing: its reversal must be voided first. A reversal offers no Correct. The server stays
 * authoritative.
 */
export function canAct(t: Transaction, perms: readonly string[], cashIds?: ReadonlySet<string>) {
  const none = { edit: false, void: false, correct: false, reverse: false }
  const full = perms.includes('transaction.create')
  // auditors: journal entries without a cash, bank or card line only
  const journal = !full && perms.includes('transaction.journal') && !!cashIds && !t.lines.some((l) => cashIds.has(l.account_id))
  if ((!full && !journal) || t.status === 'void' || t.reversed_by_id) return none
  const posted = t.status === 'posted'
  // a reversal is fixed by voiding it and reversing again, never by Correct (ruling R15)
  return { edit: t.status === 'draft', void: true, correct: posted && !t.reversal_of_id, reverse: posted }
}

/** Sum of debit and credit primary amounts as integers in 1/10000 units (no float drift). */
export function formTotals(rows: FormRow[]) {
  const { debit, credit } = sides(rows, 'primary')
  return { debit, credit, balanced: debit === credit && debit > 0n }
}

/**
 * Normalises typed money: thousands commas are stripped ("1,000" -> "1000") and a missing
 * leading zero is added (".5" -> "0.5"). Anything else non-numeric returns null.
 */
export function normalizeAmount(v: string): string | null {
  const t = v.trim().replace(/,/g, '')
  if (!/^(\d+\.?\d*|\.\d+)$/.test(t)) return null
  const [i, f] = t.split('.')
  return f ? `${i || '0'}.${f}` : i || '0'
}

/** Integer units of 1/10000; extra decimals beyond 4 are truncated (the server rejects them on save). */
export function toUnits(v: string): bigint {
  const n = normalizeAmount(v)
  if (n === null) return 0n
  const [i, f = ''] = n.split('.')
  return BigInt(i + f.padEnd(4, '0').slice(0, 4))
}

export function unitsToString(u: bigint): string {
  const s = u.toString().padStart(5, '0')
  return `${s.slice(0, -4)}.${s.slice(-4)}`
}

/** Builds the API body. Amounts stay strings so no float conversion happens. */
export function toBody(f: FormState, status: 'draft' | 'posted'): TxnBody {
  const lines: TxnLineInput[] = f.lines.map((r) => {
    const primary = normalizeAmount(r.primary) ?? (r.primary.trim() || '0')
    const l: TxnLineInput = { account_id: r.account_id, direction: r.direction, amount: primary }
    // a secondary part goes as the line total with the primary as an absolute split
    if (toUnits(r.secondary) > 0n) {
      l.amount = rowTotal(r)
      l.split_mode = 'absolute'
      l.split_primary = primary
    }
    if (r.memo.trim()) l.memo = r.memo.trim()
    return l
  })
  return {
    project_id: f.project_id,
    date: f.date,
    currency: f.currency,
    description: f.description.trim() || null,
    notes: f.notes.trim() || null,
    payee_id: f.payee_id || null,
    reference_no: f.reference_no.trim() || null,
    status,
    lines,
    advance_month: f.advance_month ? `${f.advance_month}-01` : null,
  }
}

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']

function monthLabel(period: string): string {
  const [y, m] = period.split('-').map(Number)
  return `${MONTHS[m - 1]} ${y}`
}

/** The months an entry dated ``entryDate`` can be in advance for: the 12 after its own month. */
export function advanceMonths(entryDate: string): { value: string; label: string }[] {
  const [y, m] = entryDate.split('-').map(Number)
  return Array.from({ length: 12 }, (_, i) => {
    const n = y * 12 + (m - 1) + i + 1
    const value = `${Math.floor(n / 12)}-${String((n % 12) + 1).padStart(2, '0')}`
    return { value, label: monthLabel(value) }
  })
}

/** Only an entry with an income or spending line can be received or paid in advance. */
export function advanceAllowed(lines: FormRow[], accounts: Pick<Account, 'id' | 'type'>[]): boolean {
  const types = new Map(accounts.map((a) => [a.id, a.type]))
  return lines.some((l) => ['income', 'expense'].includes(types.get(l.account_id) ?? ''))
}

/** "Advance for January 2027" on an advance; "From the advance of 18 Dec 2026" on its clearing entry. */
export function advanceLabel(t: Pick<Transaction, 'advance_month' | 'advance_of_id' | 'advance_of_date'>): string | null {
  if (t.advance_month) return `Advance for ${monthLabel(t.advance_month)}`
  if (t.advance_of_id && t.advance_of_date) {
    const [y, m, d] = t.advance_of_date.split('-').map(Number)
    return `From the advance of ${d} ${MONTHS[m - 1].slice(0, 3)} ${y}`
  }
  return null
}

const LAST_PROJECT = 'worthwise-last-project'

/** Remembers the project of the last new entry, so the next one starts there. */
export function rememberProject(id: string): void {
  try {
    if (id) localStorage.setItem(LAST_PROJECT, id)
  } catch {
    /* storage unavailable: the form falls back to the first project */
  }
}

/** The project a new entry starts in: the last one used if it still exists, otherwise the first. */
export function startProject<P extends { id: string }>(projects: P[]): P | undefined {
  let id: string | null = null
  try {
    id = localStorage.getItem(LAST_PROJECT)
  } catch {
    /* ignore */
  }
  return projects.find((p) => p.id === id) ?? projects[0]
}

/** The chosen advance month, or "" when the entry's new date no longer allows it. */
export function keepAdvanceMonth(month: string, entryDate: string): string {
  return month && advanceMonths(entryDate).some((m) => m.value === month) ? month : ''
}
