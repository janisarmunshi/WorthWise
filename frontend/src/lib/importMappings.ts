import { create } from 'zustand'
import { persist } from 'zustand/middleware'

export type StatementFormat = 'csv' | 'ofx' | 'qif' | 'pdf'

/** How the columns of a bank's CSV map to a transaction. Blank means the file has no such column. */
export interface CsvMapping {
  date: string
  payee: string
  /** One signed column, or leave blank and use debit and credit. */
  amount: string
  debit: string
  credit: string
  notes: string
  reference: string
  dateFormat: string
  skipRows: number
}

export const BLANK_MAPPING: CsvMapping = {
  date: 'Date', payee: 'Description', amount: 'Amount', debit: '', credit: '', notes: '', reference: '',
  dateFormat: '%Y-%m-%d', skipRows: 0,
}

/**
 * Starting points for common Indian bank statements. Banks change their headings between account
 * types and over time, so these are meant to be checked against the file and adjusted.
 */
export const BANK_PRESETS: { name: string; mapping: CsvMapping }[] = [
  { name: 'HDFC Bank', mapping: { ...BLANK_MAPPING, date: 'Date', payee: 'Narration', amount: '', debit: 'Withdrawal Amt.', credit: 'Deposit Amt.', reference: 'Chq./Ref.No.', dateFormat: '%d/%m/%y' } },
  { name: 'ICICI Bank', mapping: { ...BLANK_MAPPING, date: 'Transaction Date', payee: 'Description', amount: '', debit: 'Debit', credit: 'Credit', reference: 'Ref No./Cheque No.', dateFormat: '%d/%m/%Y' } },
  { name: 'State Bank of India', mapping: { ...BLANK_MAPPING, date: 'Txn Date', payee: 'Description', amount: '', debit: 'Debit', credit: 'Credit', reference: 'Ref No./Cheque No.', dateFormat: '%d %b %Y' } },
  { name: 'Axis Bank', mapping: { ...BLANK_MAPPING, date: 'Tran Date', payee: 'PARTICULARS', amount: '', debit: 'DR', credit: 'CR', reference: 'CHQNO', dateFormat: '%d-%m-%Y' } },
]

export const DATE_FORMATS: { value: string; label: string }[] = [
  { value: '%Y-%m-%d', label: '2026-12-31' },
  { value: '%d/%m/%Y', label: '31/12/2026' },
  { value: '%d/%m/%y', label: '31/12/26' },
  { value: '%m/%d/%Y', label: '12/31/2026' },
  { value: '%d-%m-%Y', label: '31-12-2026' },
  { value: '%d %b %Y', label: '31 Dec 2026' },
  { value: '%d-%b-%Y', label: '31-Dec-2026' },
]

/** The format a file is read as, from its name; the server also looks inside the file. */
export function formatOf(filename: string): StatementFormat {
  const n = filename.toLowerCase()
  if (n.endsWith('.pdf')) return 'pdf'
  return n.endsWith('.ofx') || n.endsWith('.qfx') ? 'ofx' : n.endsWith('.qif') ? 'qif' : 'csv'
}

/** Why the CSV mapping cannot be used yet; null when it can. */
export function mappingProblem(m: CsvMapping): string | null {
  if (!m.date.trim()) return 'Enter the name of the date column.'
  if (!m.payee.trim()) return 'Enter the name of the description column.'
  if (!m.amount.trim() && !m.debit.trim() && !m.credit.trim()) return 'Enter the amount column, or the debit and credit columns.'
  return null
}

/** The form fields the server reads for a statement. */
export function previewFields(m: CsvMapping, format: StatementFormat, qifOrder: string): Record<string, string> {
  if (format !== 'csv') return format === 'qif' ? { format, qif_date_order: qifOrder } : { format }
  const out: Record<string, string> = { format, date_column: m.date.trim(), payee_column: m.payee.trim(), date_format: m.dateFormat, skip_rows: String(m.skipRows) }
  const optional: [string, string][] = [['amount_column', m.amount], ['debit_column', m.debit], ['credit_column', m.credit], ['notes_column', m.notes], ['reference_column', m.reference]]
  for (const [k, v] of optional) if (v.trim()) out[k] = v.trim()
  return out
}

interface State {
  /** Mappings saved by name, per organization, in the browser. */
  byOrg: Record<string, Record<string, CsvMapping>>
  save: (orgId: string, name: string, mapping: CsvMapping) => void
  remove: (orgId: string, name: string) => void
}

export const useImportMappings = create<State>()(
  persist(
    (set) => ({
      byOrg: {},
      save: (orgId, name, mapping) => set((s) => ({ byOrg: { ...s.byOrg, [orgId]: { ...s.byOrg[orgId], [name]: mapping } } })),
      remove: (orgId, name) =>
        set((s) => {
          const { [name]: _gone, ...rest } = s.byOrg[orgId] ?? {}
          return { byOrg: { ...s.byOrg, [orgId]: rest } }
        }),
    }),
    { name: 'worthwise-import-mappings' },
  ),
)
