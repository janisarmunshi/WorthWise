import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useOrgKey, useSession } from '@/lib/store'
import { wwApi } from '@/lib/api'
import { actionLabel, describe, groupByDay } from '@/lib/activity'
import { goToTab } from '@/lib/nav'
import { RestoreBackup } from '@/components/RestoreBackup'
import { useTxnNav } from '@/lib/store'

const PAGE = 50

/** What changed in the books, by whom and when; plus a download of all your data. */
export function Activity() {
  const k = useOrgKey()
  const role = useSession((s) => s.orgRole)
  const canExport = role === 'owner' || role === 'admin'
  const ask = useTxnNav((s) => s.ask)
  const [offset, setOffset] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const log = useQuery({ queryKey: k('activity', offset), queryFn: () => wwApi.listActivity({ limit: PAGE, offset }) })
  const rows = log.data ?? []

  const download = async (kind: 'data' | 'transactions.csv', name: string) => {
    try {
      setError(null)
      const url = await wwApi.downloadExport(kind)
      const a = document.createElement('a')
      a.href = url
      a.download = name
      a.click()
      setTimeout(() => URL.revokeObjectURL(url), 10_000)
    } catch {
      setError('Could not prepare the download.')
    }
  }

  return (
    <div className="space-y-4">
      <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-2">
        <h2 className="font-semibold">Activity</h2>
        <p className="text-xs text-slate-500">Changes to your entries, newest first.{role === 'owner' || role === 'admin' ? ' As an owner or admin you also see vault use.' : ''}</p>
        {log.isLoading && <p className="text-sm text-slate-500">Loading…</p>}
        {log.isError && <p className="text-sm text-rose-600">Could not load the activity.</p>}
        {log.isSuccess && rows.length === 0 && <p className="text-sm text-slate-500">Nothing yet.</p>}
        {groupByDay(rows).map((g) => (
          <div key={g.day}>
            <h3 className="text-xs font-medium text-slate-500 mt-2">{g.day}</h3>
            <ul className="divide-y divide-slate-100">
              {g.rows.map((r) => (
                <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-1.5 text-sm">
                  <span>
                    <span className="text-xs text-slate-400 mr-2">{r.at.slice(11, 16)}</span>
                    <b className="font-medium">{r.actor}</b> {actionLabel(r.action).toLowerCase()}
                    {describe(r) && <span className="text-xs text-slate-500"> · {describe(r)}</span>}
                  </span>
                  {r.transaction_id && (
                    <button type="button" className="text-xs text-emerald-700" onClick={() => { ask({ id: r.transaction_id as string, action: 'open' }); goToTab('transactions') }}>Open</button>
                  )}
                </li>
              ))}
            </ul>
          </div>
        ))}
        <div className="flex justify-between pt-2">
          <button type="button" className="text-xs text-slate-600 disabled:opacity-40" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>← Newer</button>
          <button type="button" className="text-xs text-slate-600 disabled:opacity-40" disabled={rows.length < PAGE} onClick={() => setOffset(offset + PAGE)}>Older →</button>
        </div>
      </section>

      {canExport && (
        <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-2" aria-label="Your data">
          <h2 className="font-semibold">Your data</h2>
          <p className="text-xs text-slate-500">A full backup of your books, to keep safe or to restore into a new organization. Vault secrets are never included.</p>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="px-3 py-1.5 border border-slate-300 rounded-lg text-sm hover:bg-slate-50" onClick={() => void download('data', `countpanda-backup-${new Date().toISOString().slice(0, 10)}.json`)}>Download full backup</button>
            <button type="button" className="px-3 py-1.5 border border-slate-300 rounded-lg text-sm hover:bg-slate-50" onClick={() => void download('transactions.csv', 'countpanda-transactions.csv')}>Download transactions (CSV)</button>
          </div>
          {error && <p className="text-xs text-rose-600" role="alert">{error}</p>}
        </section>
      )}
      <RestoreBackup />
    </div>
  )
}
