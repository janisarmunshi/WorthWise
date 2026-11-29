import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useOrgKey } from '@/lib/store'
import { wwApi } from '@/lib/api'
import { localToday } from '@/lib/dates'
import { formatMoney, plainDecimal } from '@/lib/money'

export function Budgets() {
  const qc = useQueryClient()
  const k = useOrgKey()
  const budgets = useQuery({ queryKey: k('budgets'), queryFn: wwApi.listBudgets })
  const projects = useQuery({ queryKey: k('projects'), queryFn: wwApi.listProjects })

  const [projectId, setProjectId] = useState('')
  const [name, setName] = useState('Monthly Ops')
  const [kind, setKind] = useState('project')
  const [period, setPeriod] = useState(localToday().slice(0, 7))
  const [limit, setLimit] = useState('15000')
  const [notes, setNotes] = useState('Operations envelope')

  const create = useMutation({
    mutationFn: () => wwApi.createBudget({
      project_id: projectId || null,
      name,
      kind,
      period,
      limit_amount: Number(limit) || 0,
      notes,
    }),
    onSuccess: () => {
      setName('Monthly Ops')
      setKind('project')
      setPeriod(localToday().slice(0, 7))
      setLimit('15000')
      setNotes('Operations envelope')
      qc.invalidateQueries({ queryKey: k('budgets') })
    },
  })

  const settings = useQuery({ queryKey: k('settings'), queryFn: wwApi.orgSettings })
  // a budget is in its project's currency; without a project, the organisation's
  const currency =
    projects.data?.find((p) => p.id === projectId)?.base_currency ?? settings.data?.base_currency ?? ''

  const rows = useMemo(() => budgets.data ?? [], [budgets.data])

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <section className="bg-white rounded-xl border border-slate-200 p-4">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold">New budget</h2>
          <span className="text-xs text-slate-500">envelope</span>
        </div>
        <div className="mt-3 grid gap-2">
          <select value={projectId} onChange={(e) => setProjectId(e.target.value)} className="text-sm border border-slate-300 rounded-lg px-2 py-1.5">
            <option value="">Household-wide</option>
            {projects.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Budget name" className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
          <input value={kind} onChange={(e) => setKind(e.target.value)} placeholder="Kind (project, household, savings)" className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
          <div className="grid grid-cols-2 gap-2">
            <span className="text-sm text-slate-600 border border-slate-200 bg-slate-100 rounded-lg px-2 py-1.5" title="A budget uses its project's currency">{currency || '…'}</span>
            <input value={period} onChange={(e) => setPeriod(e.target.value)} placeholder="YYYY-MM" className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
          </div>
          <input value={limit} onChange={(e) => setLimit(e.target.value)} placeholder="Limit amount" className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
          <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={3} placeholder="Notes" className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
          <button onClick={() => create.mutate()} disabled={create.isPending} className="px-3 py-1.5 bg-emerald-600 text-white text-sm rounded-lg">
            Save budget
          </button>
        </div>
      </section>

      <section className="bg-white rounded-xl border border-slate-200 p-4">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold">Budgets</h2>
          <span className="text-sm text-slate-500">({rows.length})</span>
        </div>
        <div className="mt-3 space-y-2">
          {rows.length === 0 && <p className="text-sm text-slate-500">No budgets yet.</p>}
          {rows.map((b) => (
            <div key={b.id} className="border border-slate-100 rounded-lg p-3">
              <div className="flex items-center justify-between">
                <span className="font-medium text-sm">{b.name}</span>
                <span className="text-[10px] px-2 py-0.5 rounded bg-emerald-50 text-emerald-700">{b.period}</span>
              </div>
              <div className="text-xs text-slate-500 mt-1">
                {b.kind} · {b.currency} {b.spent === null ? '—' : formatMoney(plainDecimal(b.spent), b.currency)} / {formatMoney(plainDecimal(b.limit_amount), b.currency)}
              </div>
              {b.is_over_budget && (
                <div className="text-[11px] font-medium text-red-600 mt-1">
                  ⚠ Over budget by {b.currency} {formatMoney((Number(b.spent) - Number(b.limit_amount)).toFixed(4), b.currency)}
                </div>
              )}
              {b.missing_rates.length > 0 && (
                <div className="text-[11px] text-amber-700 mt-1">
                  Add exchange rates to total the spending:{' '}
                  {b.missing_rates.map((m) => `${m.from_currency} to ${m.to_currency} from ${m.on_date}`).join('; ')}
                </div>
              )}
              <div className="text-[11px] text-slate-500 mt-1">{b.notes ?? ''}</div>
            </div>
          ))}
        </div>
      </section>
    </div>
  )
}
