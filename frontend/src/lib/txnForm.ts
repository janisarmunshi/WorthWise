import type { Template, Transaction, TxnBody, TxnLineInput } from './api'

export interface FormRow {
  account_id: string
  direction: 'debit' | 'credit'
  amount: string
  split_primary: string
  memo: string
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

export const todayISO = () => new Date().toISOString().slice(0, 10)

export const emptyRow = (direction: 'debit' | 'credit'): FormRow => ({
  account_id: '', direction, amount: '', split_primary: '', memo: '',
})

export function emptyForm(project_id = '', currency = 'INR'): FormState {
  return {
    project_id, date: todayISO(), currency, description: '', notes: '', payee_id: '', reference_no: '',
    status: 'posted', lines: [emptyRow('debit'), emptyRow('credit')],
  }
}

/** Prefills the form from an existing entry. Duplicate dates it today; correct keeps its date. */
export function formFromTransaction(t: Transaction, mode: 'correct' | 'duplicate'): FormState {
  return {
    project_id: t.project_id,
    date: mode === 'duplicate' ? todayISO() : t.date,
    currency: t.currency,
    description: t.description ?? '',
    notes: t.notes ?? '',
    payee_id: t.payee_id ?? '',
    reference_no: t.reference_no ?? '',
    status: 'posted',
    lines: t.lines.map((l) => ({
      account_id: l.account_id,
      direction: l.direction,
      amount: l.amount,
      // a split is carried as its primary part; the rest becomes shadow again
      split_primary: l.shadow_amount != null && Number(l.shadow_amount) > 0 ? l.primary_amount : '',
      memo: l.memo ?? '',
    })),
  }
}

export function formFromTemplate(t: Template): FormState {
  const base = emptyForm(t.project_id ?? '')
  return {
    ...base,
    description: t.description ?? '',
    payee_id: t.payee_id ?? '',
    lines: t.lines.map((l) => ({
      account_id: l.account_id,
      direction: l.direction,
      amount: l.amount ?? '',
      split_primary: '',
      memo: l.memo ?? '',
    })),
  }
}

/** What a reversal would post: the same accounts with directions swapped. */
export function reversePreview(t: Transaction): { account_id: string; direction: 'debit' | 'credit' }[] {
  return t.lines.map((l) => ({
    account_id: l.account_id,
    direction: l.direction === 'debit' ? 'credit' : 'debit',
  }))
}

/** Which actions to offer. The server stays authoritative. */
export function canAct(t: Transaction, perms: readonly string[]) {
  const none = { edit: false, void: false, correct: false, reverse: false }
  if (!perms.includes('transaction.create') || t.status === 'void') return none
  const posted = t.status === 'posted'
  const hidden = t.lines.some((l) => l.restricted && l.shadow_amount == null)
  return {
    edit: t.status === 'draft' && !hidden,
    void: !hidden,
    correct: posted && !hidden,
    reverse: posted,
  }
}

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

export function toUnits(v: string): bigint {
  const m = /^(\d+)(?:\.(\d*))?$/.exec(v.trim())
  if (!m) return 0n
  return BigInt(m[1] + (m[2] ?? '').padEnd(4, '0').slice(0, 4))
}

export function unitsToString(u: bigint): string {
  const s = u.toString().padStart(5, '0')
  return `${s.slice(0, -4)}.${s.slice(-4)}`
}

/** Builds the API body. Amounts stay strings so no float conversion happens. */
export function toBody(f: FormState, status: 'draft' | 'posted'): TxnBody {
  const lines: TxnLineInput[] = f.lines.map((r) => {
    const l: TxnLineInput = { account_id: r.account_id, direction: r.direction, amount: r.amount.trim() || '0' }
    if (r.split_primary.trim() !== '') { l.split_mode = 'absolute'; l.split_primary = r.split_primary.trim() }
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
