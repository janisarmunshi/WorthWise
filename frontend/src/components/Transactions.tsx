import { useMemo, useState, type KeyboardEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus, Trash2 } from 'lucide-react'
import { useOrgKey, useSession } from '@/lib/store'
import { projectAccess } from '@/lib/permissions'
import { ProjectForm } from '@/components/Projects'
import { wwApi, type NewLine } from '@/lib/api'

type Row = { account_id: string; direction: 'debit' | 'credit'; amount: string; split_primary: string }

const emptyRow = (dir: 'debit' | 'credit'): Row => ({ account_id: '', direction: dir, amount: '', split_primary: '' })

function enterAsTab(e: KeyboardEvent<HTMLInputElement | HTMLSelectElement>) {
  if (e.key !== 'Enter') return
  e.preventDefault()
  const fields = Array.from(
    document.querySelectorAll<HTMLInputElement | HTMLSelectElement>('input, select'),
  ).filter((node) => !node.disabled)
  const idx = fields.indexOf(e.currentTarget)
  if (idx >= 0 && idx < fields.length - 1) {
    fields[idx + 1].focus()
  }
}

export function Transactions() {
  const qc = useQueryClient()
  const k = useOrgKey()
  const accounts = useQuery({ queryKey: k('accounts'), queryFn: wwApi.listAccounts })
  const projects = useQuery({ queryKey: k('projects'), queryFn: wwApi.listProjects })
  const [projectId, setProjectId] = useState<string>('')
  const activeProject = projectId || projects.data?.[0]?.id || ''
  const txns = useQuery({
    queryKey: k('transactions', activeProject),
    queryFn: () => wwApi.listTransactions(activeProject),
    enabled: !!activeProject,
  })

  const [date, setDate] = useState(new Date().toISOString().slice(0, 10))
  const [desc, setDesc] = useState('')
  const [status, setStatus] = useState<'draft' | 'posted'>('posted')
  const [rows, setRows] = useState<Row[]>([emptyRow('debit'), emptyRow('credit')])
  const [error, setError] = useState<string | null>(null)

  const totals = useMemo(() => {
    let d = 0, c = 0
    for (const r of rows) {
      const a = parseFloat(r.amount) || 0
      if (r.direction === 'debit') d += a
      else c += a
    }
    return { d, c, balanced: d === c && d > 0 }
  }, [rows])

  const create = useMutation({
    mutationFn: () => {
      const lines: NewLine[] = rows.map((r) => {
        const l: NewLine = { account_id: r.account_id, direction: r.direction, amount: parseFloat(r.amount) || 0 }
        if (r.split_primary.trim() !== '') { l.split_mode = 'absolute'; l.split_primary = parseFloat(r.split_primary) }
        return l
      })
      return wwApi.createTransaction({ project_id: activeProject, date, currency: 'INR', description: desc || undefined, status, lines })
    },
    onSuccess: () => {
      setError(null); setDesc(''); setRows([emptyRow('debit'), emptyRow('credit')])
      qc.invalidateQueries({ queryKey: k('transactions') })
    },
    onError: (e: unknown) => {
      const err = e as { response?: { data?: { detail?: unknown } } }
      const d = err?.response?.data?.detail
      setError(typeof d === 'string' ? d : Array.isArray(d) ? JSON.stringify(d) : 'Failed to create transaction.')
    },
  })

  const acctName = (id: string) => accounts.data?.find((a) => a.id === id)?.code ?? id.slice(0, 6)

  if (projects.isLoading) return <p className="text-sm text-slate-500">Loading…</p>
  if (projects.isError) return <p className="text-sm text-red-600">Could not load projects.</p>
  if (projects.isSuccess && !projects.data.length) return <FirstProjectSetup />
  if (!projects.data?.length) return <p className="text-sm text-slate-500">Loading…</p>

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      {/* Create form */}
      <div className="bg-white rounded-xl border border-slate-200 p-4">
        <h2 className="font-semibold mb-3">New transaction</h2>
        <div className="flex gap-2 mb-3">
          <select value={activeProject} onKeyDown={enterAsTab} onChange={(e) => setProjectId(e.target.value)} className="text-sm border border-slate-300 rounded-lg px-2 py-1.5">
            {projects.data.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <input type="date" value={date} onKeyDown={enterAsTab} onChange={(e) => setDate(e.target.value)} className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
          <select value={status} onKeyDown={enterAsTab} onChange={(e) => setStatus(e.target.value as 'draft' | 'posted')} className="text-sm border border-slate-300 rounded-lg px-2 py-1.5">
            <option value="posted">posted</option>
            <option value="draft">draft</option>
          </select>
        </div>
        <input value={desc} onKeyDown={enterAsTab} onChange={(e) => setDesc(e.target.value)} placeholder="Description" className="w-full text-sm border border-slate-300 rounded-lg px-2 py-1.5 mb-3" />

        <div className="space-y-2">
          {rows.map((r, i) => (
            <div key={i} className="flex gap-1.5 items-center">
              <select value={r.account_id} onKeyDown={enterAsTab} onChange={(e) => setRows(rows.map((x, j) => j === i ? { ...x, account_id: e.target.value } : x))} className="text-xs border border-slate-300 rounded px-1 py-1 flex-1">
                <option value="">account…</option>
                {accounts.data?.map((a) => <option key={a.id} value={a.id}>{a.code} {a.name}</option>)}
              </select>
              <select value={r.direction} onKeyDown={enterAsTab} onChange={(e) => setRows(rows.map((x, j) => j === i ? { ...x, direction: e.target.value as 'debit' | 'credit' } : x))} className="text-xs border border-slate-300 rounded px-1 py-1">
                <option value="debit">Dr</option>
                <option value="credit">Cr</option>
              </select>
              <input value={r.amount} onKeyDown={enterAsTab} onChange={(e) => setRows(rows.map((x, j) => j === i ? { ...x, amount: e.target.value } : x))} placeholder="amount" className="text-xs border border-slate-300 rounded px-1 py-1 w-20" />
              <input value={r.split_primary} onKeyDown={enterAsTab} onChange={(e) => setRows(rows.map((x, j) => j === i ? { ...x, split_primary: e.target.value } : x))} placeholder="primary" title="Optional: visible primary amount; rest becomes shadow" className="text-xs border border-slate-300 rounded px-1 py-1 w-16" />
              <button onClick={() => setRows(rows.filter((_, j) => j !== i))} className="text-slate-400 hover:text-rose-500"><Trash2 className="h-3.5 w-3.5" /></button>
            </div>
          ))}
        </div>
        <button onClick={() => setRows([...rows, emptyRow('debit')])} className="mt-2 text-xs text-emerald-700 flex items-center gap-1"><Plus className="h-3 w-3" />add line</button>

        <div className="mt-3 flex items-center justify-between text-sm">
          <span className={totals.balanced ? 'text-emerald-600' : 'text-slate-500'}>
            Dr {totals.d} / Cr {totals.c} {totals.balanced ? 'balanced' : status === 'posted' ? '(must balance)' : ''}
          </span>
          <button
            disabled={create.isPending || (status === 'posted' && !totals.balanced)}
            onClick={() => create.mutate()}
            className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm rounded-lg"
          >
            Save
          </button>
        </div>
        {error && <p className="text-xs text-rose-600 mt-2">{error}</p>}
      </div>

      {/* List */}
      <div className="bg-white rounded-xl border border-slate-200 p-4">
        <h2 className="font-semibold mb-2">Transactions <span className="text-slate-400 font-normal">({txns.data?.length ?? 0})</span></h2>
        <div className="space-y-2">
          {txns.data?.map((t) => (
            <div key={t.id} className="border border-slate-100 rounded-lg p-2.5">
              <div className="flex items-center justify-between text-sm">
                <span className="font-medium">{t.description || '(no description)'}</span>
                <span className={`text-[10px] px-1.5 py-0.5 rounded ${t.status === 'posted' ? 'bg-emerald-50 text-emerald-700' : 'bg-slate-100 text-slate-500'}`}>{t.status}</span>
              </div>
              <div className="text-xs text-slate-500">{t.date}</div>
              {t.lines.map((l) => (
                <div key={l.id} className="flex justify-between text-xs mt-1">
                  <span>{l.direction === 'debit' ? 'Dr' : 'Cr'} {acctName(l.account_id)}</span>
                  <span className="font-mono">
                    {l.amount}
                    {parseFloat(l.shadow_amount) > 0 && (
                      <span className="text-amber-600"> (P {l.primary_amount} · S {l.restricted ? '••••' : l.shadow_amount})</span>
                    )}
                  </span>
                </div>
              ))}
            </div>
          ))}
          {!txns.data?.length && <p className="text-sm text-slate-400">No transactions yet.</p>}
        </div>
      </div>
    </div>
  )
}

function FirstProjectSetup() {
  const { permissions } = useSession()
  if (!projectAccess(permissions).canManage) {
    return (
      <div className="bg-white rounded-xl border border-slate-200 p-4 max-w-xl">
        <h2 className="font-semibold mb-1">No projects yet</h2>
        <p className="text-sm text-slate-600">Ask your organization's admin to create a project or give you access to one.</p>
      </div>
    )
  }
  return (
    <div className="bg-white rounded-xl border border-emerald-200 p-4 max-w-xl">
      <h2 className="font-semibold mb-1">Set up your first project</h2>
      <p className="text-sm text-slate-600 mb-3">
        A project groups transactions, for example Personal, Family or Business. You can add more on the Projects tab.
      </p>
      <ProjectForm submitLabel="Create project" />
    </div>
  )
}
