import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { wwApi, type SignupRow } from '@/lib/api'
import { AdminLayouts } from '@/components/AdminLayouts'

const pct = (part: number, whole: number) => (whole ? `${Math.round((part / whole) * 100)}%` : '–')

/** Sign-up numbers for the product team: counted in CountPanda's own database, never sent anywhere. */
export function Signups() {
  const [days, setDays] = useState(30)
  const q = useQuery({ queryKey: ['admin-signups', days], queryFn: () => wwApi.signupReport(days) })
  if (q.isLoading) return <p className="text-sm text-slate-500">Loading sign-ups…</p>
  if (q.isError || !q.data) return <p className="text-sm text-red-600">The sign-up report could not be loaded.</p>
  const t = q.data.totals
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold">Sign-ups</h2>
          <p className="text-xs text-slate-500">Counted in CountPanda&apos;s own database since {q.data.since}. Only platform admins see this.</p>
        </div>
        <select value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="Period"
          className="text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white">
          {[7, 30, 90, 365].map((d) => <option key={d} value={d}>Last {d} days</option>)}
        </select>
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <Figure label="Accounts created" value={String(t.signups)} />
        <Figure label="Made a first entry" value={`${t.first_entry}`} note={pct(t.first_entry, t.signups)} />
        <Figure label="Share with someone" value={`${t.shared}`} note={pct(t.shared, t.signups)} />
      </div>
      <Table title="By source" first="Source (?src= of the link)" rows={q.data.by_source} />
      <Table title="By day" first="Day" rows={q.data.by_day} />
      <p className="text-xs text-slate-500">
        Tag campaign links with a source, for example countpanda.com/?src=instagram-reel1. People who
        arrive without one are counted as direct.
      </p>
      <AdminLayouts />
    </div>
  )
}

function Figure({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="bg-white rounded-xl border border-slate-200 p-4">
      <div className="text-xs text-slate-500">{label}</div>
      <div className="text-2xl font-semibold tabular-nums">{value} {note && <span className="text-sm font-normal text-slate-500">{note}</span>}</div>
    </div>
  )
}

function Table({ title, first, rows }: { title: string; first: string; rows: SignupRow[] }) {
  return (
    <div className="bg-white rounded-xl border border-slate-200 p-4 overflow-x-auto">
      <h3 className="text-sm font-semibold mb-2">{title}</h3>
      {rows.length === 0 ? <p className="text-sm text-slate-500">No sign-ups in this period yet.</p> : (
        <table className="w-full text-sm">
          <thead><tr className="text-left text-slate-500 border-b border-slate-200">
            <th className="py-1.5 pr-3">{first}</th><th className="py-1.5 pr-3 text-right">Accounts</th>
            <th className="py-1.5 pr-3 text-right">First entry</th><th className="py-1.5 text-right">Sharing</th>
          </tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.key} className="border-b border-slate-100">
              <td className="py-1.5 pr-3">{r.key}</td>
              <td className="py-1.5 pr-3 text-right tabular-nums">{r.signups}</td>
              <td className="py-1.5 pr-3 text-right tabular-nums">{r.first_entry} <span className="text-slate-400">{pct(r.first_entry, r.signups)}</span></td>
              <td className="py-1.5 text-right tabular-nums">{r.shared} <span className="text-slate-400">{pct(r.shared, r.signups)}</span></td>
            </tr>))}
          </tbody>
        </table>
      )}
    </div>
  )
}
