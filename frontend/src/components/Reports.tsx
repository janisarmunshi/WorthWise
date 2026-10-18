import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useSession, useOrgKey } from '@/lib/store'
import { wwApi } from '@/lib/api'
import { localToday } from '@/lib/dates'

type ReportType = 'net-worth' | 'cash-flow' | 'spending'

const COLOR_BLUE = '#2a78d6'
const COLOR_ORANGE = '#eb6834'

function defaultRange(): { from: string; to: string } {
  const to = new Date()
  const from = new Date()
  from.setMonth(from.getMonth() - 6)
  return { from: localToday(from), to: localToday(to) }
}

function NetWorthChart({ dateFrom, dateTo }: { dateFrom: string; dateTo: string }) {
  const k = useOrgKey()
  const q = useQuery({
    queryKey: k('report-net-worth', dateFrom, dateTo),
    queryFn: () => wwApi.getNetWorthReport({ date_from: dateFrom, date_to: dateTo }),
  })
  if (q.isLoading) return <p className="text-sm text-slate-500">Loading…</p>
  if (q.isError || !q.data) return <p className="text-sm text-rose-600">Failed to load report.</p>

  const points = q.data.trend.map((t) => Number(t.net_worth))
  if (points.length === 0) return <p className="text-sm text-slate-500">No data in range.</p>

  const width = 640
  const height = 200
  const pad = 24
  const min = Math.min(...points, 0)
  const max = Math.max(...points, 0)
  const range = max - min || 1
  const stepX = (width - pad * 2) / Math.max(points.length - 1, 1)
  const toY = (v: number) => height - pad - ((v - min) / range) * (height - pad * 2)
  const path = points.map((v, i) => `${i === 0 ? 'M' : 'L'} ${pad + i * stepX} ${toY(v)}`).join(' ')

  const last = points[points.length - 1]

  return (
    <div>
      <p className="text-2xl font-semibold text-slate-800 mb-2">
        {last.toLocaleString(undefined, { minimumFractionDigits: 2 })}
      </p>
      <svg viewBox={`0 0 ${width} ${height}`} className="w-full h-auto" role="img" aria-label="Net worth trend">
        <line x1={pad} y1={toY(0)} x2={width - pad} y2={toY(0)} stroke="#c3c2b7" strokeWidth={1} />
        <path d={path} fill="none" stroke={COLOR_BLUE} strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <div className="flex justify-between text-xs text-slate-400 mt-1">
        <span>{q.data.dates[0]}</span>
        <span>{q.data.dates[q.data.dates.length - 1]}</span>
      </div>
    </div>
  )
}

function CashFlowChart({ dateFrom, dateTo }: { dateFrom: string; dateTo: string }) {
  const k = useOrgKey()
  const q = useQuery({
    queryKey: k('report-cash-flow', dateFrom, dateTo),
    queryFn: () => wwApi.getCashFlowReport({ date_from: dateFrom, date_to: dateTo, bucket: 'month' }),
  })
  if (q.isLoading) return <p className="text-sm text-slate-500">Loading…</p>
  if (q.isError || !q.data) return <p className="text-sm text-rose-600">Failed to load report.</p>
  if (q.data.buckets.length === 0) return <p className="text-sm text-slate-500">No data in range.</p>

  const maxVal = Math.max(...q.data.buckets.flatMap((b) => [Number(b.income), Number(b.expense)]), 1)

  return (
    <div>
      <div className="flex items-center gap-4 mb-2 text-xs">
        <span className="flex items-center gap-1"><span className="w-2.5 h-2.5 rounded-sm" style={{ background: COLOR_BLUE }} />Income</span>
        <span className="flex items-center gap-1"><span className="w-2.5 h-2.5 rounded-sm" style={{ background: COLOR_ORANGE }} />Expense</span>
      </div>
      <div className="space-y-2">
        {q.data.buckets.map((b) => (
          <div key={b.period} className="flex items-center gap-2 text-xs">
            <span className="w-16 text-slate-500">{b.period}</span>
            <div className="flex-1 space-y-0.5">
              <div className="h-3 rounded-sm" style={{ width: `${(Number(b.income) / maxVal) * 100}%`, background: COLOR_BLUE, minWidth: 2 }} />
              <div className="h-3 rounded-sm" style={{ width: `${(Number(b.expense) / maxVal) * 100}%`, background: COLOR_ORANGE, minWidth: 2 }} />
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

function SpendingChart({ dateFrom, dateTo }: { dateFrom: string; dateTo: string }) {
  const k = useOrgKey()
  const q = useQuery({
    queryKey: k('report-spending', dateFrom, dateTo),
    queryFn: () => wwApi.getSpendingReport({ date_from: dateFrom, date_to: dateTo }),
  })
  if (q.isLoading) return <p className="text-sm text-slate-500">Loading…</p>
  if (q.isError || !q.data) return <p className="text-sm text-rose-600">Failed to load report.</p>
  if (q.data.categories.length === 0) return <p className="text-sm text-slate-500">No spending in range.</p>

  const maxVal = Math.max(...q.data.categories.map((c) => Number(c.amount)), 1)

  return (
    <div className="space-y-2">
      {q.data.categories.map((c) => (
        <div key={c.account_id} className="flex items-center gap-2 text-xs">
          <span className="w-32 truncate text-slate-600">{c.account_name}</span>
          <div className="flex-1 bg-slate-100 rounded-sm h-3">
            <div className="h-3 rounded-sm" style={{ width: `${(Number(c.amount) / maxVal) * 100}%`, background: COLOR_BLUE }} />
          </div>
          <span className="w-20 text-right text-slate-700 font-mono">{Number(c.amount).toLocaleString(undefined, { minimumFractionDigits: 2 })}</span>
        </div>
      ))}
      <div className="pt-2 border-t border-slate-100 flex justify-between text-sm font-semibold">
        <span>Total</span>
        <span>{Number(q.data.total).toLocaleString(undefined, { minimumFractionDigits: 2 })}</span>
      </div>
    </div>
  )
}

export function Reports() {
  const { orgRole, productAdmin } = useSession()
  const canSeeNetWorth = orgRole === 'owner' || orgRole === 'admin' || productAdmin
  const reportTypes = (['net-worth', 'cash-flow', 'spending'] as const).filter(
    (r) => r !== 'net-worth' || canSeeNetWorth,
  )
  const [chosen, setReport] = useState<ReportType>('net-worth')
  const report: ReportType = reportTypes.includes(chosen) ? chosen : reportTypes[0]
  const [{ from, to }, setRange] = useState(defaultRange())

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-4">
      <div className="flex items-center justify-between mb-4 flex-wrap gap-2">
        <div className="flex gap-1">
          {reportTypes.map((r) => (
            <button
              key={r}
              onClick={() => setReport(r)}
              className={`px-3 py-1.5 text-sm font-medium rounded-lg capitalize ${report === r ? 'bg-emerald-600 text-white' : 'text-slate-600 hover:bg-slate-100'}`}
            >
              {r.replace('-', ' ')}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-2 text-sm">
          <input type="date" value={from} onChange={(e) => setRange((r) => ({ ...r, from: e.target.value }))} className="border border-slate-300 rounded-lg px-2 py-1" />
          <span className="text-slate-400">to</span>
          <input type="date" value={to} onChange={(e) => setRange((r) => ({ ...r, to: e.target.value }))} className="border border-slate-300 rounded-lg px-2 py-1" />
        </div>
      </div>

      {report === 'net-worth' && <NetWorthChart dateFrom={from} dateTo={to} />}
      {report === 'cash-flow' && <CashFlowChart dateFrom={from} dateTo={to} />}
      {report === 'spending' && <SpendingChart dateFrom={from} dateTo={to} />}
    </div>
  )
}
