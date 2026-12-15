import type { Template, TemplateLine, Transaction, TxnBody, TxnLineInput } from './api'
import { localToday } from './dates'

export interface FormRow {
  /** Stable React key (rows are added and removed). */
  key: string
  account_id: string
  direction: 'debit' | 'credit'
  amount: string
  split_primary: string
  memo: string
  /** The app filled this amount to balance the entry, so it may change it again. */
  auto?: boolean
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
}

let rowSeq = 0
export const newKey = () => `r${++rowSeq}`

export const emptyRow = (direction: 'debit' | 'credit'): FormRow => ({
  key: newKey(), account_id: '', direction, amount: '', split_primary: '', memo: '',
})

export function emptyForm(project_id = '', currency = ''): FormState {
  return {
    project_id, date: localToday(), currency, description: '', notes: '', payee_id: '', reference_no: '',
    status: 'posted', lines: [emptyRow('debit'), emptyRow('credit')],
  }
}

/** Prefills the form from an existing entry. Duplicate dates it today; correct keeps its date. */
export function formFromTransaction(t: Transaction, mode: 'correct' | 'duplicate'): FormState {
  return {
    project_id: t.project_id,
    date: mode === 'duplicate' ? localToday() : t.date,
    currency: t.currency,
    description: t.description ?? '',
    notes: t.notes ?? '',
    payee_id: t.payee_id ?? '',
    reference_no: t.reference_no ?? '',
    status: 'posted',
    lines: followFirst(t.lines.map((l) => ({
      key: newKey(),
      account_id: l.account_id,
      direction: l.direction,
      amount: l.amount,
      // a split is carried as its primary part; the rest becomes shadow again
      split_primary: l.shadow_amount != null && Number(l.shadow_amount) > 0 ? l.primary_amount : '',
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
      amount: l.amount ?? '',
      split_primary: '',
      memo: l.memo ?? '',
    }))),
  }
}

/** In a copied two-line entry that balances, the second amount keeps following the first. */
function followFirst(rows: FormRow[]): FormRow[] {
  if (rows.length !== 2 || rows[0].direction === rows[1].direction || !formTotals(rows).balanced) return rows
  return [rows[0], { ...rows[1], auto: true }]
}

/**
 * Puts what is left to balance into the first line on the short side that has no typed amount.
 * Typed amounts are never touched, nor is the line being typed in (``editing``).
 */
export function rebalance(rows: FormRow[], editing?: string): FormRow[] {
  const fillable = (r: FormRow) => r.key !== editing && (r.auto === true || r.amount.trim() === '')
  const typed = formTotals(rows.filter((r) => !fillable(r)))
  const short = typed.debit < typed.credit ? 'debit' : 'credit'
  const left = short === 'debit' ? typed.credit - typed.debit : typed.debit - typed.credit
  const target = left > 0n ? rows.find((r) => fillable(r) && r.direction === short) : undefined
  return rows.map((r) => {
    if (!fillable(r)) return r
    if (r === target) return { ...r, amount: plainAmount(left), auto: true }
    return r.auto ? { ...r, amount: '', auto: false } : r
  })
}

/** The side for an added line: the short side, otherwise the same side as the last line. */
export function nextDirection(rows: FormRow[]): 'debit' | 'credit' {
  const { debit, credit } = formTotals(rows)
  if (debit !== credit) return debit < credit ? 'debit' : 'credit'
  return rows[rows.length - 1]?.direction ?? 'debit'
}

/** Units as an input value, without trailing zeros: 4000000n -> "400". */
const plainAmount = (u: bigint) => unitsToString(u).replace(/\.?0+$/, '')

/**
 * Template lines from form rows. A split row stores only its primary part: a template never
 * carries a split's full amount (the server also refuses amounts from restricted members).
 */
export function templateLines(rows: FormRow[]): TemplateLine[] {
  return rows.filter((r) => r.account_id).map((r) => {
    const raw = (r.split_primary.trim() !== '' ? r.split_primary : r.amount).trim()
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

/** True when any line has a part the viewer cannot see. */
export const hasHiddenAmounts = (t: Transaction) => t.lines.some((l) => l.restricted)

/** Sum of debit and credit amounts as integers in 1/10000 units (no float drift). */
export function formTotals(rows: FormRow[]) {
  let d = 0n, c = 0n
  for (const r of rows) {
    const a = toUnits(r.amount)
    if (r.direction === 'debit') d += a
    else c += a
  }
  return { debit: d, credit: c, balanced: d === c && d > 0n }
}

/**
 * True when rows on exactly one side hide part of their amount. The hidden part can then be
 * worked out from the other side's visible amounts. Unparsable input counts as not hiding.
 */
export function oneSidedSplit(rows: FormRow[]): boolean {
  // Only a parsable split beside a parsable amount counts, so the note does not flash mid-typing.
  const hides = (r: FormRow) =>
    normalizeAmount(r.split_primary) !== null &&
    normalizeAmount(r.amount) !== null &&
    toUnits(r.split_primary) < toUnits(r.amount)
  const debit = rows.some((r) => r.direction === 'debit' && hides(r))
  const credit = rows.some((r) => r.direction === 'credit' && hides(r))
  return debit !== credit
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
    const l: TxnLineInput = { account_id: r.account_id, direction: r.direction, amount: normalizeAmount(r.amount) ?? (r.amount.trim() || '0') }
    if (r.split_primary.trim() !== '') { l.split_mode = 'absolute'; l.split_primary = normalizeAmount(r.split_primary) ?? r.split_primary.trim() }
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
  }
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
