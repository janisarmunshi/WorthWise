import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useOrgKey } from '@/lib/store'
import { wwApi } from '@/lib/api'
import { localToday } from '@/lib/dates'

export function Instruments() {
  const qc = useQueryClient()
  const k = useOrgKey()
  const instruments = useQuery({ queryKey: k('instruments'), queryFn: wwApi.listInstruments })
  const projects = useQuery({ queryKey: k('projects'), queryFn: wwApi.listProjects })
  const [projectId, setProjectId] = useState('')
  const [name, setName] = useState('VPS')
  const [kind, setKind] = useState('vps')
  const [provider, setProvider] = useState('DigitalOcean')
  const [currency, setCurrency] = useState('INR')
  const [amount, setAmount] = useState('1499')
  const [startDate, setStartDate] = useState(localToday())
  const [endDate, setEndDate] = useState('')
  const [details, setDetails] = useState('{"host":"demo.worthwise.local","size":"2 vCPU"}')

  const create = useMutation({
    mutationFn: () => wwApi.createInstrument({
      project_id: projectId || null,
      name,
      kind,
      provider,
      status: 'active',
      currency,
      amount: Number(amount) || 0,
      start_date: startDate || null,
      end_date: endDate || null,
      details: safeParse(details),
    }),
    onSuccess: () => {
      setName('VPS')
      setKind('vps')
      setProvider('DigitalOcean')
      setCurrency('INR')
      setAmount('1499')
      setDetails('{"host":"demo.worthwise.local","size":"2 vCPU"}')
      qc.invalidateQueries({ queryKey: k('instruments') })
    },
  })

  const rows = useMemo(() => instruments.data ?? [], [instruments.data])

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <section className="bg-white rounded-xl border border-slate-200 p-4">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold">New instrument</h2>
          <span className="text-xs text-slate-500">nature-specific</span>
        </div>
        <div className="mt-3 grid gap-2">
          <select value={projectId} onChange={(e) => setProjectId(e.target.value)} className="text-sm border border-slate-300 rounded-lg px-2 py-1.5">
            <option value="">Household-wide</option>
            {projects.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Name" className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
          <input value={kind} onChange={(e) => setKind(e.target.value)} placeholder="Kind (vps/domain/loan/...)" className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
          <input value={provider} onChange={(e) => setProvider(e.target.value)} placeholder="Provider" className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
          <div className="grid grid-cols-2 gap-2">
            <input value={currency} onChange={(e) => setCurrency(e.target.value)} placeholder="Currency" className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
            <input value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="Amount" className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
            <input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
          </div>
          <textarea value={details} onChange={(e) => setDetails(e.target.value)} rows={4} placeholder="JSON details" className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
          <button onClick={() => create.mutate()} disabled={create.isPending} className="px-3 py-1.5 bg-emerald-600 text-white text-sm rounded-lg">
            Save instrument
          </button>
        </div>
      </section>

      <section className="bg-white rounded-xl border border-slate-200 p-4">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold">Instruments</h2>
          <span className="text-sm text-slate-500">({rows.length})</span>
        </div>
        <div className="mt-3 space-y-2">
          {rows.length === 0 && <p className="text-sm text-slate-500">No instruments yet.</p>}
          {rows.map((i) => (
            <div key={i.id} className="border border-slate-100 rounded-lg p-3">
              <div className="flex items-center justify-between">
                <span className="font-medium text-sm">{i.name}</span>
                <span className="text-[10px] px-2 py-0.5 rounded bg-emerald-50 text-emerald-700">{i.status}</span>
              </div>
              <div className="text-xs text-slate-500 mt-1">
                {i.kind} · {i.provider || 'provider'} · {i.currency} {i.amount}
              </div>
              <div className="text-[11px] text-slate-500 mt-1">{i.details ? JSON.stringify(i.details) : ''}</div>
            </div>
          ))}
        </div>
      </section>
    </div>
  )
}

function safeParse(input: string): Record<string, unknown> {
  try {
    return JSON.parse(input) as Record<string, unknown>
  } catch {
    return { raw: input }
  }
}
