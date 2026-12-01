import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useOrgKey } from '@/lib/store'
import { wwApi, type Account, type ImportConfirmRow, type ImportPreviewResponse, type Project } from '@/lib/api'
import { CurrencySelect } from '@/components/CurrencySelect'

function AccountPicker({ value, onChange, accounts }: { value: string; onChange: (v: string) => void; accounts: Account[] }) {
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)} className="text-xs border border-slate-300 rounded px-1.5 py-1 bg-white">
      <option value="">Uncategorized</option>
      {accounts.map((a) => (
        <option key={a.id} value={a.id}>{a.code} — {a.name}</option>
      ))}
    </select>
  )
}

export function Import() {
  const qc = useQueryClient()
  const k = useOrgKey()
  const accounts = useQuery({ queryKey: k('accounts'), queryFn: wwApi.listAccounts })
  const projects = useQuery({ queryKey: k('projects'), queryFn: wwApi.listProjects })

  const [projectId, setProjectId] = useState('')
  const [sourceAccountId, setSourceAccountId] = useState('')
  const [currencyChoice, setCurrency] = useState('')
  const [dateColumn, setDateColumn] = useState('Date')
  const [amountColumn, setAmountColumn] = useState('Amount')
  const [payeeColumn, setPayeeColumn] = useState('Description')
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<ImportPreviewResponse | null>(null)
  const [overrides, setOverrides] = useState<Record<number, string>>({})

  // a statement is usually in its project's currency
  const currency =
    currencyChoice || (projects.data ?? []).find((p) => p.id === projectId)?.base_currency || ''
  const sourceAccounts = (accounts.data ?? []).filter((a) => a.type === 'asset' || a.type === 'liability')
  const categoryAccounts = (accounts.data ?? []).filter((a) => a.type === 'income' || a.type === 'expense')

  const runPreview = useMutation({
    mutationFn: async () => {
      if (!file) throw new Error('choose a file')
      const form = new FormData()
      form.append('project_id', projectId)
      form.append('source_account_id', sourceAccountId)
      form.append('currency', currency)
      form.append('date_column', dateColumn)
      form.append('amount_column', amountColumn)
      form.append('payee_column', payeeColumn)
      form.append('file', file)
      return wwApi.previewImport(form)
    },
    onSuccess: (data) => {
      setPreview(data)
      setOverrides({})
    },
  })

  const confirm = useMutation({
    mutationFn: () => {
      if (!preview) throw new Error('no preview')
      const rows: ImportConfirmRow[] = preview.rows
        .map((r) => ({
          date: r.date,
          amount: Number(r.amount),
          payee_name: r.payee_name,
          notes: r.notes,
          account_id: overrides[r.row_number] ?? r.account_id ?? '',
        }))
        .filter((r) => r.account_id)
      return wwApi.confirmImport({
        project_id: preview.project_id,
        source_account_id: preview.source_account_id,
        currency: preview.currency,
        rows,
      })
    },
    onSuccess: () => {
      setPreview(null)
      setFile(null)
      qc.invalidateQueries({ queryKey: k('accounts') })
      qc.invalidateQueries({ queryKey: k('transactions') })
    },
  })

  const uncategorizedCount = preview?.rows.filter((r) => !overrides[r.row_number] && !r.account_id).length ?? 0

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-4">
      <h2 className="font-semibold mb-3">Import Transactions (CSV)</h2>

      {!preview && (
        <div className="grid grid-cols-2 gap-2 max-w-lg">
          <select value={projectId} onChange={(e) => setProjectId(e.target.value)} className="text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white">
            <option value="">Select project…</option>
            {(projects.data ?? []).map((p: Project) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <select value={sourceAccountId} onChange={(e) => setSourceAccountId(e.target.value)} className="text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white">
            <option value="">Select source account…</option>
            {sourceAccounts.map((a) => <option key={a.id} value={a.id}>{a.code} — {a.name}</option>)}
          </select>
          <CurrencySelect value={currency} onChange={setCurrency} title="Statement currency" />
          <input type="file" accept=".csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="text-sm" />
          <input value={dateColumn} onChange={(e) => setDateColumn(e.target.value)} placeholder="Date column name" className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
          <input value={amountColumn} onChange={(e) => setAmountColumn(e.target.value)} placeholder="Amount column name" className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
          <input value={payeeColumn} onChange={(e) => setPayeeColumn(e.target.value)} placeholder="Payee/Description column name" className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
          {runPreview.isError && <p className="col-span-2 text-xs text-rose-600">Failed to parse CSV — check column names.</p>}
          <button
            onClick={() => runPreview.mutate()}
            disabled={!file || !projectId || !sourceAccountId || runPreview.isPending}
            className="col-span-2 text-sm px-3 py-1.5 bg-emerald-600 text-white rounded-lg disabled:opacity-50"
          >
            {runPreview.isPending ? 'Parsing…' : 'Preview'}
          </button>
        </div>
      )}

      {preview && (
        <div>
          <p className="text-sm text-slate-500 mb-2">
            {preview.rows.length} rows parsed. {uncategorizedCount > 0 && (
              <span className="text-amber-600">{uncategorizedCount} uncategorized (assign a category or they'll be skipped).</span>
            )}
          </p>
          <div className="max-h-96 overflow-y-auto border border-slate-100 rounded-lg">
            <table className="w-full text-xs">
              <thead className="sticky top-0 bg-slate-50">
                <tr className="text-left text-slate-400">
                  <th className="p-1.5">Date</th>
                  <th className="p-1.5">Payee</th>
                  <th className="p-1.5 text-right">Amount</th>
                  <th className="p-1.5">Category</th>
                </tr>
              </thead>
              <tbody>
                {preview.rows.map((r) => (
                  <tr key={r.row_number} className="border-t border-slate-50">
                    <td className="p-1.5">{r.date}</td>
                    <td className="p-1.5">{r.payee_name}</td>
                    <td className="p-1.5 text-right font-mono">{Number(r.amount).toFixed(2)}</td>
                    <td className="p-1.5">
                      <AccountPicker
                        value={overrides[r.row_number] ?? r.account_id ?? ''}
                        onChange={(v) => setOverrides({ ...overrides, [r.row_number]: v })}
                        accounts={categoryAccounts}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {confirm.isError && <p className="text-xs text-rose-600 mt-2">Import failed.</p>}
          <div className="flex gap-2 justify-end mt-3">
            <button onClick={() => setPreview(null)} className="text-sm px-3 py-1.5 text-slate-500">Cancel</button>
            <button
              onClick={() => confirm.mutate()}
              disabled={confirm.isPending}
              className="text-sm px-3 py-1.5 bg-emerald-600 text-white rounded-lg disabled:opacity-50"
            >
              {confirm.isPending ? 'Importing…' : `Import ${preview.rows.length - uncategorizedCount} transactions`}
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
