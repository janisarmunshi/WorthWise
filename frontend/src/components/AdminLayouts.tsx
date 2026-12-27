import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { wwApi, type AdminStatementLayout } from '@/lib/api'
import { errorText } from '@/lib/errors'
import { figureName } from '@/lib/statementLayouts'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5'

const anchorsText = (l: AdminStatementLayout) =>
  Object.entries(l.anchors).map(([key, a]) => `${figureName(key)}: “${a?.label}” (${a?.where === 'below' ? 'under' : 'after'})`).join('; ')

/** Platform admin: offered statement layouts to share or decline, and shared ones to rename or withdraw. */
export function AdminLayouts() {
  const qc = useQueryClient()
  const offered = useQuery({ queryKey: ['admin-layouts', 'offered'], queryFn: () => wwApi.adminListLayouts('offered') })
  const shared = useQuery({ queryKey: ['admin-layouts', 'shared'], queryFn: () => wwApi.adminListLayouts('shared') })
  const [notes, setNotes] = useState<Record<string, string>>({})
  const [renaming, setRenaming] = useState<{ id: string; name: string; bank: string } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const refresh = () => { setError(null); void qc.invalidateQueries({ queryKey: ['admin-layouts'] }) }
  const failed = (e: unknown) => setError(errorText(e, 'That did not work.'))
  const share = useMutation({ mutationFn: (id: string) => wwApi.adminShareLayout(id), onSuccess: refresh, onError: failed })
  const decline = useMutation({
    mutationFn: (v: { id: string; note: string }) => wwApi.adminDeclineLayout(v.id, v.note),
    onSuccess: refresh,
    onError: failed,
  })
  const rename = useMutation({
    mutationFn: (r: { id: string; name: string; bank: string }) => wwApi.adminEditLayout(r.id, { name: r.name.trim(), bank: r.bank.trim() }),
    onSuccess: () => { setRenaming(null); refresh() },
    onError: failed,
  })
  const withdraw = useMutation({ mutationFn: (id: string) => wwApi.adminWithdrawLayout(id), onSuccess: refresh, onError: failed })

  return (
    <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-3 text-sm" aria-labelledby="admin-layouts">
      <h2 id="admin-layouts" className="font-semibold">Statement layouts</h2>
      <p className="text-xs text-slate-500">Check the label words hold nothing personal (a name or card number) before sharing. Sharing makes a copy every organisation can pick.</p>

      <h3 className="font-medium">Offered</h3>
      {(offered.data ?? []).length === 0 && <p className="text-slate-500">Nothing waiting.</p>}
      <ul className="space-y-2">
        {(offered.data ?? []).map((l) => (
          <li key={l.id} className="rounded border border-slate-100 p-2 space-y-1">
            <div className="flex flex-wrap items-baseline gap-2">
              <span className="font-medium">{l.name}</span>
              {l.bank && <span className="text-slate-500">{l.bank}</span>}
              {l.org_name && <span className="text-xs text-slate-500">from {l.org_name}</span>}
            </div>
            <p className="text-xs text-slate-600">{anchorsText(l)}</p>
            <div className="flex flex-wrap items-center gap-2">
              <button type="button" className="text-xs px-2 py-1 rounded bg-emerald-600 text-white" onClick={() => share.mutate(l.id)}>Share with everyone</button>
              <input
                aria-label={`Note for ${l.name}`}
                value={notes[l.id] ?? ''}
                maxLength={300}
                placeholder="Why it is not shared"
                onChange={(e) => setNotes({ ...notes, [l.id]: e.target.value })}
                className={`${field} w-64`}
              />
              <button
                type="button"
                className="text-xs text-rose-600 disabled:opacity-40"
                disabled={!(notes[l.id] ?? '').trim()}
                onClick={() => decline.mutate({ id: l.id, note: (notes[l.id] ?? '').trim() })}
              >
                Decline
              </button>
            </div>
          </li>
        ))}
      </ul>

      <h3 className="font-medium">Shared with everyone</h3>
      {(shared.data ?? []).length === 0 && <p className="text-slate-500">None yet.</p>}
      <ul className="space-y-2">
        {(shared.data ?? []).map((l) => (
          <li key={l.id} className="rounded border border-slate-100 p-2 space-y-1">
            {renaming?.id === l.id ? (
              <div className="flex flex-wrap items-center gap-2">
                <input aria-label="Layout name" value={renaming.name} maxLength={80} onChange={(e) => setRenaming({ ...renaming, name: e.target.value })} className={`${field} w-56`} />
                <input aria-label="Bank" value={renaming.bank} maxLength={80} onChange={(e) => setRenaming({ ...renaming, bank: e.target.value })} className={`${field} w-40`} />
                <button type="button" className="text-xs text-emerald-700" disabled={!renaming.name.trim()} onClick={() => rename.mutate(renaming)}>Save</button>
                <button type="button" className="text-xs text-slate-500" onClick={() => setRenaming(null)}>Cancel</button>
              </div>
            ) : (
              <div className="flex flex-wrap items-baseline gap-2">
                <span className="font-medium">{l.name}</span>
                {l.bank && <span className="text-slate-500">{l.bank}</span>}
              </div>
            )}
            <p className="text-xs text-slate-600">{anchorsText(l)}</p>
            <div className="flex gap-3 text-xs">
              {renaming?.id !== l.id && (
                <button type="button" className="text-slate-600" onClick={() => setRenaming({ id: l.id, name: l.name, bank: l.bank })}>Rename</button>
              )}
              <button type="button" className="text-rose-600" onClick={() => withdraw.mutate(l.id)}>Withdraw</button>
            </div>
          </li>
        ))}
      </ul>
      {error && <p className="text-xs text-rose-600" role="alert">{error}</p>}
    </section>
  )
}
