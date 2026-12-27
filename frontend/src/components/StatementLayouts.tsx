import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { wwApi, type Account, type StatementLayout } from '@/lib/api'
import { errorText } from '@/lib/errors'
import { useOrgKey } from '@/lib/store'
import { figureName } from '@/lib/statementLayouts'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5'

const STATUS: Record<StatementLayout['status'], string> = {
  private: 'Only your organisation',
  offered: 'Offered to everyone, waiting for review',
  shared: 'Shared with everyone',
  declined: 'Not shared',
  withdrawn: 'Withdrawn',
}

/** A card's statement layout: which one its PDF statements are checked with (people who manage accounts). */
export function CardLayoutField({ account }: { account: Account }) {
  const qc = useQueryClient()
  const k = useOrgKey()
  const layouts = useQuery({ queryKey: k('statement-layouts'), queryFn: wwApi.listStatementLayouts })
  const [current, setCurrent] = useState(account.statement_layout_id ?? null)
  const [error, setError] = useState<string | null>(null)
  const set = useMutation({
    mutationFn: (layoutId: string | null) => wwApi.setCardLayout(account.id, layoutId),
    onSuccess: (a) => { setCurrent(a.statement_layout_id ?? null); setError(null); void qc.invalidateQueries({ queryKey: k('accounts') }) },
    onError: (e) => setError(errorText(e, 'The layout could not be set.')),
  })
  const list = layouts.data ?? []
  const withdrawn = current !== null && layouts.isSuccess && !list.some((l) => l.id === current)
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <span>Statement layout</span>
      <select
        aria-label="Statement layout"
        value={withdrawn ? '' : current ?? ''}
        onChange={(e) => set.mutate(e.target.value || null)}
        disabled={set.isPending}
        className={`${field} bg-white`}
      >
        <option value="">None</option>
        {list.map((l) => <option key={l.id} value={l.id}>{l.name}{l.bank ? ` (${l.bank})` : ''}{l.own ? '' : ' - shared'}</option>)}
      </select>
      {withdrawn && <span className="text-amber-700">This layout was withdrawn; choose another</span>}
      {list.length === 0 && <span className="text-xs text-slate-500">Teach one from a PDF statement on the Import screen.</span>}
      {error && <span className="text-xs text-rose-600" role="alert">{error}</span>}
    </div>
  )
}

/** The organisation's own statement layouts: rename, delete, offer to everyone, withdraw an offer. */
export function StatementLayouts() {
  const qc = useQueryClient()
  const k = useOrgKey()
  const layouts = useQuery({ queryKey: k('statement-layouts'), queryFn: wwApi.listStatementLayouts })
  const [error, setError] = useState<string | null>(null)
  const [renaming, setRenaming] = useState<{ id: string; name: string; bank: string } | null>(null)
  const refresh = () => { setError(null); void qc.invalidateQueries({ queryKey: k('statement-layouts') }) }
  const failed = (e: unknown) => setError(errorText(e, 'That did not work.'))
  const offer = useMutation({ mutationFn: (id: string) => wwApi.offerStatementLayout(id), onSuccess: refresh, onError: failed })
  const withdraw = useMutation({ mutationFn: (id: string) => wwApi.withdrawLayoutOffer(id), onSuccess: refresh, onError: failed })
  const remove = useMutation({ mutationFn: (id: string) => wwApi.deleteStatementLayout(id), onSuccess: refresh, onError: failed })
  const rename = useMutation({
    mutationFn: (r: { id: string; name: string; bank: string }) => wwApi.updateStatementLayout(r.id, { name: r.name.trim(), bank: r.bank.trim() }),
    onSuccess: () => { setRenaming(null); refresh() },
    onError: failed,
  })
  const own = (layouts.data ?? []).filter((l) => l.own)

  return (
    <section className="rounded-lg border border-slate-200 p-3 text-sm space-y-2" aria-labelledby="layouts-title">
      <h3 id="layouts-title" className="font-medium">Statement layouts</h3>
      <p className="text-xs text-slate-500">
        Where your card statements print their totals, so an import can be checked against them. A layout holds label words only, never amounts.
        Offering one lets the CountPanda administrator share it with everyone.
      </p>
      {own.length === 0 && <p className="text-slate-500">None yet. Teach one from a PDF statement on the Import screen.</p>}
      <ul className="space-y-2">
        {own.map((l) => (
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
                <span className="text-xs text-slate-500">{STATUS[l.status]}</span>
              </div>
            )}
            <p className="text-xs text-slate-500">
              {Object.entries(l.anchors).map(([key, a]) => `${figureName(key)}: “${a?.label}”`).join('; ')}
            </p>
            {l.status === 'declined' && l.admin_note && <p className="text-xs text-amber-700">Administrator’s note: {l.admin_note}</p>}
            <div className="flex flex-wrap gap-3 text-xs">
              {(l.status === 'private' || l.status === 'declined') && (
                <button type="button" className="text-emerald-700" onClick={() => offer.mutate(l.id)}>Offer to everyone</button>
              )}
              {l.status === 'offered' && (
                <button type="button" className="text-slate-600" onClick={() => withdraw.mutate(l.id)}>Withdraw offer</button>
              )}
              {renaming?.id !== l.id && (
                <button type="button" className="text-slate-600" onClick={() => setRenaming({ id: l.id, name: l.name, bank: l.bank })}>Rename</button>
              )}
              <button type="button" className="text-rose-600" onClick={() => remove.mutate(l.id)}>Delete</button>
            </div>
          </li>
        ))}
      </ul>
      {error && <p className="text-xs text-rose-600" role="alert">{error}</p>}
    </section>
  )
}
