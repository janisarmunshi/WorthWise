import { useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useOrgKey, useSession } from '@/lib/store'
import { wwApi, type Account, type ImportConfirmRow, type ImportPreviewResponse, type Project } from '@/lib/api'
import { CurrencySelect } from '@/components/CurrencySelect'
import { StatementTotals } from '@/components/StatementTotals'
import { errorText } from '@/components/TransactionForm'
import {
  BANK_PRESETS, BLANK_MAPPING, DATE_FORMATS, formatOf, mappingProblem, previewFields, useImportMappings,
  type CsvMapping, type StatementFormat,
} from '@/lib/importMappings'
import { accountLabel } from '@/lib/accounts'
import { accountAccess } from '@/lib/permissions'
import { useOpenRecord } from '@/lib/openRecord'

/** A credit card account: a liability marked as a card (the only accounts a PDF statement is read for). */
const isCard = (a: Account | undefined) => !!a && a.normal_balance === 'credit' && a.details?.kind === 'card'

export const PDF_CARDS_ONLY =
  'PDF statements are read only for credit card accounts. For a bank account, download the statement as CSV, OFX or QIF.'

interface PasswordNeeded { code: 'password_needed'; message: string }
/** The server's "this statement is locked" answer, if that is what the error is. */
function passwordNeeded(e: unknown): PasswordNeeded | null {
  const d = (e as { response?: { status?: number; data?: { detail?: unknown } } })?.response
  const detail = d?.data?.detail as PasswordNeeded | undefined
  return d?.status === 409 && detail?.code === 'password_needed' ? detail : null
}

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5'

function CategoryPicker({ value, onChange, accounts }: { value: string; onChange: (v: string) => void; accounts: Account[] }) {
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)} className="text-xs border border-slate-300 rounded px-1.5 py-1 bg-white">
      <option value="">Uncategorized</option>
      {accounts.map((a) => (
        <option key={a.id} value={a.id}>{accountLabel(a)}</option>
      ))}
    </select>
  )
}

const NONE: Record<string, CsvMapping> = {}

export function Import() {
  const qc = useQueryClient()
  const k = useOrgKey()
  const orgId = useSession((s) => s.orgId) ?? ''
  const canManageAccounts = accountAccess(useSession((s) => s.permissions)).canManage
  const accounts = useQuery({ queryKey: k('accounts'), queryFn: wwApi.listAccounts })
  const projects = useQuery({ queryKey: k('projects'), queryFn: wwApi.listProjects })
  const saved = useImportMappings((s) => s.byOrg[orgId]) ?? NONE
  const saveMapping = useImportMappings((s) => s.save)
  const removeMapping = useImportMappings((s) => s.remove)

  const [projectId, setProjectId] = useState('')
  // opened from Reconcile's "Import this statement": start with that account chosen
  const [sourceAccountId, setSourceAccountId] = useState(() => useOpenRecord.getState().take('import-statement')?.accountId ?? '')
  const [currencyChoice, setCurrency] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [mapping, setMapping] = useState<CsvMapping>(BLANK_MAPPING)
  const [preset, setPreset] = useState('')
  const [qifOrder, setQifOrder] = useState('dmy')
  const [mappingName, setMappingName] = useState('')
  const [preview, setPreview] = useState<ImportPreviewResponse | null>(null)
  const [overrides, setOverrides] = useState<Record<number, string>>({})
  const [included, setIncluded] = useState<Record<number, boolean>>({})
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState<string | null>(null)
  // a locked PDF: the server's message while the password popup is open
  const [locked, setLocked] = useState<string | null>(null)
  const [typedPassword, setTypedPassword] = useState('')
  const [saveOnCard, setSaveOnCard] = useState(false)
  // the typed password reaches the request through this and is cleared as it is sent; react-query's own
  // variables would keep it in memory for minutes after the statement opened
  const unlockWith = useRef<{ password: string; save: boolean } | null>(null)
  const closeLocked = () => { setLocked(null); setTypedPassword(''); setSaveOnCard(false) }
  // a layout chosen on the preview to check this statement's totals with (not secret; sent with each read)
  const layoutChoice = useRef<string | null>(null)
  // reading the same statement again for its totals keeps the ticks and categories already chosen
  const keepEdits = useRef(false)

  const format: StatementFormat = file ? formatOf(file.name) : 'csv'
  const setMap = (patch: Partial<CsvMapping>) => { setMapping((m) => ({ ...m, ...patch })); setPreset('') }
  const currency = currencyChoice || (projects.data ?? []).find((p) => p.id === projectId)?.base_currency || ''
  const sourceAccounts = (accounts.data ?? []).filter((a) => a.type === 'asset' || a.type === 'liability')
  const categoryAccounts = (accounts.data ?? []).filter((a) => (a.type === 'income' || a.type === 'expense') && !a.is_heading)
  const sourceAccount = (accounts.data ?? []).find((a) => a.id === sourceAccountId)
  const problem = format === 'csv' ? mappingProblem(mapping)
    : format === 'pdf' && sourceAccountId && !isCard(sourceAccount) ? PDF_CARDS_ONLY : null

  const choosePreset = (name: string) => {
    setPreset(name)
    const found = BANK_PRESETS.find((b) => b.name === name)?.mapping ?? saved[name.replace(/^Saved: /, '')]
    if (found) setMapping(found)
  }

  const runPreview = useMutation({
    mutationFn: async (unlocking?: boolean) => {
      const unlock = unlocking ? unlockWith.current : null
      unlockWith.current = null
      if (!file) throw new Error('choose a file')
      const form = new FormData()
      form.append('project_id', projectId)
      form.append('source_account_id', sourceAccountId)
      form.append('currency', currency)
      for (const [key, value] of Object.entries(previewFields(mapping, format, qifOrder))) form.append(key, value)
      if (layoutChoice.current && format === 'pdf') form.append('layout_id', layoutChoice.current)
      if (unlock) {
        // sent with this one request; the screen keeps no copy
        form.append('password', unlock.password)
        if (unlock.save) form.append('save_password', 'true')
      }
      form.append('file', file)
      return wwApi.previewImport(form)
    },
    onSuccess: (data) => {
      setLocked(null)
      setSaveOnCard(false)
      setError(null)
      setDone(null)
      setPreview(data)
      if (keepEdits.current) { keepEdits.current = false; return }
      setOverrides({})
      // lines already in the books start unticked, so a second upload of the same statement adds nothing
      setIncluded(Object.fromEntries(data.rows.map((r) => [r.row_number, !r.duplicate])))
    },
    onError: (e) => {
      const needed = passwordNeeded(e)
      if (needed) { setLocked(needed.message); return }
      closeLocked()  // the statement opened but could not be read: say why on the screen, not behind the popup
      setError(errorText(e, 'Could not read that file.'))
    },
  })
  const unlock = () => {
    const password = typedPassword
    setTypedPassword('')
    unlockWith.current = { password, save: canManageAccounts && saveOnCard }
    runPreview.mutate(true)
  }

  const categoryOf = (rowNumber: number, suggested: string | null) => overrides[rowNumber] ?? suggested ?? ''
  const rowsToImport = (preview?.rows ?? []).filter((r) => included[r.row_number] && categoryOf(r.row_number, r.account_id))
  const duplicates = (preview?.rows ?? []).filter((r) => r.duplicate).length
  const skippedUncategorized = (preview?.rows ?? []).filter((r) => included[r.row_number] && !categoryOf(r.row_number, r.account_id)).length

  const confirm = useMutation({
    mutationFn: () => {
      if (!preview) throw new Error('no preview')
      const rows: ImportConfirmRow[] = rowsToImport.map((r) => ({
        date: r.date, amount: Number(r.amount), payee_name: r.payee_name, notes: r.notes,
        reference_no: r.reference_no ?? null, account_id: categoryOf(r.row_number, r.account_id),
      }))
      return wwApi.confirmImport({ project_id: preview.project_id, source_account_id: preview.source_account_id, currency: preview.currency, rows })
    },
    onSuccess: (r) => {
      setError(null)
      setDone(`${r.created_count} ${r.created_count === 1 ? 'transaction was' : 'transactions were'} imported.`)
      setPreview(null)
      setFile(null)
      void qc.invalidateQueries({ queryKey: k('accounts') })
      void qc.invalidateQueries({ queryKey: k('transactions') })
    },
    onError: (e) => setError(errorText(e, 'Import failed.')),
  })

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-4">
      <h2 className="font-semibold mb-1">Import a bank statement</h2>
      <p className="text-xs text-slate-500 mb-3">CSV, OFX/QFX or QIF, or a credit card statement as PDF. Lines that are already in your books are spotted and left out.</p>
      {done && <p className="text-sm text-emerald-700 mb-2" role="status">{done}</p>}

      {!preview && (
        <div className="space-y-3 max-w-2xl">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <select aria-label="Project" value={projectId} onChange={(e) => setProjectId(e.target.value)} className={`${field} bg-white`}>
              <option value="">Select project…</option>
              {(projects.data ?? []).map((p: Project) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
            <select aria-label="Statement account" value={sourceAccountId} onChange={(e) => setSourceAccountId(e.target.value)} className={`${field} bg-white`}>
              <option value="">Select the account this statement is for…</option>
              {sourceAccounts.map((a) => <option key={a.id} value={a.id}>{accountLabel(a)}</option>)}
            </select>
            <CurrencySelect value={currency} onChange={setCurrency} title="Statement currency" />
            <input aria-label="Statement file" type="file" accept=".csv,.ofx,.qfx,.qif,.pdf,text/csv,application/pdf" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="text-sm" />
          </div>

          {format === 'qif' && (
            <label className="flex flex-wrap items-center gap-2 text-sm">
              <span className="w-40">Dates in this file are</span>
              <select aria-label="QIF date order" value={qifOrder} onChange={(e) => setQifOrder(e.target.value)} className={field}>
                <option value="dmy">day / month / year</option>
                <option value="mdy">month / day / year</option>
                <option value="ymd">year / month / day</option>
              </select>
            </label>
          )}

          {format === 'csv' && (
            <fieldset className="rounded-lg border border-slate-200 p-3 space-y-2">
              <legend className="text-xs font-medium text-slate-600 px-1">Columns in your CSV</legend>
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <select aria-label="Bank format" value={preset} onChange={(e) => choosePreset(e.target.value)} className={field}>
                  <option value="">Bank format…</option>
                  <optgroup label="Banks">{BANK_PRESETS.map((b) => <option key={b.name} value={b.name}>{b.name}</option>)}</optgroup>
                  {Object.keys(saved).length > 0 && (
                    <optgroup label="Saved by you">{Object.keys(saved).map((n) => <option key={n} value={`Saved: ${n}`}>{n}</option>)}</optgroup>
                  )}
                </select>
                {preset.startsWith('Saved: ') && (
                  <button type="button" className="text-xs text-rose-600" onClick={() => { removeMapping(orgId, preset.slice(7)); setPreset('') }}>delete saved format</button>
                )}
                <span className="text-xs text-slate-500">Check the names against the first row of your file.</span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <input aria-label="Date column" value={mapping.date} onChange={(e) => setMap({ date: e.target.value })} placeholder="Date column" className={field} />
                <select aria-label="Date format" value={mapping.dateFormat} onChange={(e) => setMap({ dateFormat: e.target.value })} className={field}>
                  {DATE_FORMATS.map((d) => <option key={d.value} value={d.value}>{d.label}</option>)}
                </select>
                <input aria-label="Description column" value={mapping.payee} onChange={(e) => setMap({ payee: e.target.value })} placeholder="Description column" className={field} />
                <input aria-label="Reference column" value={mapping.reference} onChange={(e) => setMap({ reference: e.target.value })} placeholder="Reference column (optional)" className={field} />
                <input aria-label="Amount column" value={mapping.amount} onChange={(e) => setMap({ amount: e.target.value })} placeholder="Amount column (one column)" className={field} />
                <input aria-label="Notes column" value={mapping.notes} onChange={(e) => setMap({ notes: e.target.value })} placeholder="Notes column (optional)" className={field} />
                <input aria-label="Debit column" value={mapping.debit} onChange={(e) => setMap({ debit: e.target.value })} placeholder="or Debit / Withdrawal column" className={field} />
                <input aria-label="Credit column" value={mapping.credit} onChange={(e) => setMap({ credit: e.target.value })} placeholder="and Credit / Deposit column" className={field} />
                <label className="flex items-center gap-2 text-sm">
                  <span>Lines above the header</span>
                  <input aria-label="Lines to skip" inputMode="numeric" value={mapping.skipRows} onChange={(e) => setMap({ skipRows: Math.max(0, Number(e.target.value.replace(/\D/g, '')) || 0) })} className={`${field} w-16 text-right`} />
                </label>
              </div>
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <input aria-label="Name for this format" value={mappingName} onChange={(e) => setMappingName(e.target.value)} placeholder="Name to save this format" className={`${field} w-56`} />
                <button type="button" disabled={!mappingName.trim() || problem !== null} className="text-xs text-emerald-700 disabled:opacity-40" onClick={() => { saveMapping(orgId, mappingName.trim(), mapping); setMappingName('') }}>save format</button>
              </div>
            </fieldset>
          )}

          {problem && <p className="text-xs text-slate-500" role="status">{problem}</p>}
          {error && <p className="text-xs text-rose-600" role="alert">{error}</p>}
          <button
            onClick={() => { layoutChoice.current = null; keepEdits.current = false; runPreview.mutate(undefined) }}
            disabled={!file || !projectId || !sourceAccountId || !currency || problem !== null || runPreview.isPending}
            className="text-sm px-3 py-1.5 bg-emerald-600 text-white rounded-lg disabled:opacity-50"
          >
            {runPreview.isPending ? 'Reading…' : 'Preview'}
          </button>
        </div>
      )}

      {locked !== null && (
        <div role="dialog" aria-modal="true" aria-labelledby="locked-title" className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4">
          <form
            className="w-full max-w-sm rounded-xl bg-white p-4 space-y-3 shadow-lg"
            onSubmit={(e) => { e.preventDefault(); if (typedPassword) unlock() }}
            onKeyDown={(e) => {
              if (e.key === 'Escape') { e.preventDefault(); closeLocked(); return }
              if (e.key !== 'Tab') return
              // keep the keyboard inside the popup while it is open
              const items = [...e.currentTarget.querySelectorAll<HTMLElement>('input, button')]
                .filter((el) => !(el as HTMLButtonElement).disabled)
              const first = items[0], last = items[items.length - 1]
              if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus() }
              else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus() }
            }}
          >
            <h3 id="locked-title" className="font-semibold">Locked statement</h3>
            <p className="text-sm text-slate-600">{locked}</p>
            <input
              aria-label="Statement password"
              type="password"
              autoComplete="off"
              autoFocus
              value={typedPassword}
              onChange={(e) => setTypedPassword(e.target.value)}
              className={`${field} w-full`}
            />
            {canManageAccounts && (
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" aria-label="Save on this card" checked={saveOnCard} onChange={(e) => setSaveOnCard(e.target.checked)} />
                <span>Save on this card (kept encrypted, never shown)</span>
              </label>
            )}
            <div className="flex justify-end gap-2">
              <button type="button" className="text-sm px-3 py-1.5 text-slate-500" onClick={closeLocked}>Cancel</button>
              <button type="submit" disabled={!typedPassword || runPreview.isPending} className="text-sm px-3 py-1.5 bg-emerald-600 text-white rounded-lg disabled:opacity-50">Open statement</button>
            </div>
          </form>
        </div>
      )}

      {preview && (
        <div>
          <p className="text-sm text-slate-500 mb-2">
            {preview.rows.length} lines read from {preview.format?.toUpperCase()}.
            {duplicates > 0 && <span className="text-amber-700"> {duplicates} already in your books and left out.</span>}
            {skippedUncategorized > 0 && <span className="text-amber-700"> {skippedUncategorized} need a category or they will be skipped.</span>}
          </p>
          <div className="max-h-96 overflow-y-auto border border-slate-100 rounded-lg">
            <table className="w-full text-xs">
              <thead className="sticky top-0 bg-slate-50">
                <tr className="text-left text-slate-400">
                  <th className="p-1.5"><span className="sr-only">Include</span></th>
                  <th className="p-1.5">Date</th>
                  <th className="p-1.5">Payee</th>
                  <th className="p-1.5 text-right">Amount</th>
                  <th className="p-1.5">Category</th>
                </tr>
              </thead>
              <tbody>
                {preview.rows.map((r) => (
                  <tr key={r.row_number} className={`border-t border-slate-50 ${included[r.row_number] ? '' : 'text-slate-400'}`}>
                    <td className="p-1.5">
                      <input type="checkbox" aria-label={`Import line ${r.row_number}`} checked={!!included[r.row_number]} onChange={(e) => setIncluded({ ...included, [r.row_number]: e.target.checked })} />
                    </td>
                    <td className="p-1.5">{r.date}</td>
                    <td className="p-1.5">{r.payee_name}{r.duplicate && <span className="ml-2 text-xs text-amber-700">already recorded</span>}</td>
                    <td className="p-1.5 text-right font-mono">{Number(r.amount).toFixed(2)}</td>
                    <td className="p-1.5">
                      <CategoryPicker value={categoryOf(r.row_number, r.account_id)} onChange={(v) => setOverrides({ ...overrides, [r.row_number]: v })} accounts={categoryAccounts} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {(preview.unread_lines ?? []).length > 0 && (
            <details className="mt-2 text-xs text-amber-800" open>
              <summary>
                {preview.unread_lines!.length} {preview.unread_lines!.length === 1 ? 'line' : 'lines'} could not be read. Check them against your statement and enter them yourself if needed.
              </summary>
              <ul className="mt-1 list-disc pl-5 font-mono">
                {preview.unread_lines!.map((line, i) => <li key={i}>{line}</li>)}
              </ul>
            </details>
          )}
          {preview.format === 'pdf' && (
            <StatementTotals
              preview={preview}
              accountId={preview.source_account_id}
              canManage={canManageAccounts}
              onLayoutChosen={(id) => { layoutChoice.current = id; keepEdits.current = true; runPreview.mutate(undefined) }}
            />
          )}
          {error && <p className="text-xs text-rose-600 mt-2" role="alert">{error}</p>}
          <div className="flex gap-2 justify-end mt-3">
            <button onClick={() => setPreview(null)} className="text-sm px-3 py-1.5 text-slate-500">Cancel</button>
            <button
              onClick={() => confirm.mutate()}
              disabled={confirm.isPending || rowsToImport.length === 0}
              className="text-sm px-3 py-1.5 bg-emerald-600 text-white rounded-lg disabled:opacity-50"
            >
              {confirm.isPending ? 'Importing…' : `Import ${rowsToImport.length} transactions`}
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
