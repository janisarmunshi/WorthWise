import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { wwApi } from '@/lib/api'
import { nomineeStatus, scopeText } from '@/lib/nominee'
import { useSession } from '@/lib/store'
import { goToTab } from '@/lib/nav'

/** Organizations where you are someone's nominee: ask for access, or open it read-only. */
export function Nominations() {
  const qc = useQueryClient()
  const list = useQuery({ queryKey: ['nominations'], queryFn: wwApi.myNominations })
  const enter = useSession((s) => s.enterNomineeView)
  const [error, setError] = useState<string | null>(null)
  const ask = useMutation({
    mutationFn: wwApi.requestNomineeAccess,
    onSuccess: () => { setError(null); void qc.invalidateQueries({ queryKey: ['nominations'] }) },
    onError: () => setError('The request did not go through. Try again.'),
  })
  if (!list.data || list.data.length === 0) return null
  return (
    <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-3" aria-label="You are a nominee">
      <h2 className="font-semibold">You are a nominee</h2>
      <p className="text-xs text-slate-500">
        You can see these records read-only. This is not a will and gives no right to any money or property.
      </p>
      <ul className="divide-y divide-slate-100">
        {list.data.map((n) => (
          <li key={n.id} className="py-2 flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-sm font-medium">{n.org_name}</div>
              <div className="text-xs text-slate-500">{scopeText(n.all_projects, n.project_names)}</div>
              <div className="text-xs text-slate-500">{nomineeStatus(n, n.wait_days)}</div>
            </div>
            {n.status === 'ready' && (
              <button type="button" onClick={() => ask.mutate(n.id)} disabled={ask.isPending}
                className="text-sm px-3 py-1.5 rounded-lg border border-slate-300 text-slate-800 hover:bg-slate-50">Request access</button>
            )}
            {n.status === 'open' && (
              <button type="button" onClick={() => { enter({ orgId: n.org_id, name: n.org_name, allProjects: n.all_projects }); goToTab('dashboard') }}
                className="text-sm px-3 py-1.5 rounded-lg bg-emerald-600 text-white hover:bg-emerald-700">Open read-only</button>
            )}
          </li>
        ))}
      </ul>
      {error && <p className="text-sm text-rose-600">{error}</p>}
    </section>
  )
}
