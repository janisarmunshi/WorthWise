import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useOrgKey } from '@/lib/store'
import { wwApi, type ImportPreviewResponse, type LayoutAnchor, type LayoutFigure, type StatementTotalsResult, type TotalsCheck } from '@/lib/api'
import { errorText } from '@/components/TransactionForm'
import { FIGURES, figureName, isAmountWord, proposeAnchor } from '@/lib/statementLayouts'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5'
const CHECK_NAMES: Record<TotalsCheck['name'], string> = {
  charges: 'Purchases & charges',
  credits: 'Payments & credits',
  balance: 'Total amount due',
}
const money = (v: string) => Math.abs(Number(v)).toFixed(2)

/** The statement's own totals checked against the rows read, and teaching or picking a layout. */
export function StatementTotals({ preview, accountId, canManage, onTotals }: {
  preview: ImportPreviewResponse
  accountId: string
  canManage: boolean
  /** The statement's totals checked with the chosen layout (from the lines already read, no second upload). */
  onTotals: (totals: StatementTotalsResult) => void
}) {
  const qc = useQueryClient()
  const k = useOrgKey()
  const layouts = useQuery({ queryKey: k('statement-layouts'), queryFn: wwApi.listStatementLayouts })
  const [teaching, setTeaching] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const totals = preview.totals ?? null
  const suggested = preview.suggested_layouts ?? []

  // people who manage accounts keep the choice on the card; others use it for this statement only
  const use = useMutation({
    mutationFn: async (layoutId: string) => {
      if (canManage) await wwApi.setCardLayout(accountId, layoutId)
      return wwApi.checkStatementLayout(layoutId, {
        other_lines: preview.other_lines ?? [],
        amounts: preview.rows.map((r) => r.amount),
      })
    },
    onSuccess: (totals) => {
      setError(null)
      if (canManage) void qc.invalidateQueries({ queryKey: k('accounts') })
      onTotals(totals)
    },
    onError: (e) => setError(errorText(e, 'Could not use that layout.')),
  })

  const picker = (
    <select
      aria-label="Choose a layout"
      value=""
      onChange={(e) => { if (e.target.value) use.mutate(e.target.value) }}
      className={`${field} bg-white`}
    >
      <option value="">Choose a layout…</option>
      {(layouts.data ?? []).map((l) => (
        <option key={l.id} value={l.id}>{l.name}{l.bank ? ` (${l.bank})` : ''}{l.own ? '' : ' - shared'}</option>
      ))}
    </select>
  )

  return (
    <section className="mt-3 rounded-lg border border-slate-200 p-3 text-sm" aria-labelledby="statement-totals">
      <h3 id="statement-totals" className="font-medium mb-1">Statement totals</h3>
      {totals?.withdrawn && <p className="text-amber-700 mb-2">This layout was withdrawn; choose another</p>}
      {totals && !totals.withdrawn && (
        <div className="space-y-1 mb-2">
          <p className="text-xs text-slate-500">Checked with the layout “{totals.layout_name}”.</p>
          <ul className="space-y-0.5">
            {FIGURES.filter((f) => f.key in totals.figures).map((f) => (
              <li key={f.key} className="flex justify-between gap-3">
                <span>{f.label}</span>
                {totals.figures[f.key] == null
                  ? <span className="text-slate-500">Not found on this statement</span>
                  : <span className="font-mono">{Number(totals.figures[f.key]).toFixed(2)}</span>}
              </li>
            ))}
          </ul>
          {totals.checks.length > 0 && (
            <ul className="space-y-0.5 pt-1 border-t border-slate-100">
              {totals.checks.map((c) => (
                <li key={c.name} className={c.ok ? 'text-emerald-700' : 'text-amber-700'}>
                  {CHECK_NAMES[c.name]}: {c.ok
                    ? 'Matches the statement'
                    : `Differs by ${money(c.difference)} — fees or interest may be counted differently by your bank`}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      {!totals && suggested.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 mb-2">
          <span className="text-slate-500">These layouts fit this statement:</span>
          {suggested.map((s) => (
            <button key={s.id} type="button" className="text-xs px-2 py-1 rounded border border-emerald-600 text-emerald-700" onClick={() => use.mutate(s.id)}>
              Use {s.name}
            </button>
          ))}
        </div>
      )}
      {!totals && suggested.length === 0 && !teaching && (
        <p className="text-slate-500 mb-2">Check this statement’s totals by choosing a layout{canManage ? ' or teaching one' : ''}.</p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {(layouts.data ?? []).length > 0 && picker}
        {canManage && !teaching && (
          <button type="button" className="text-xs text-emerald-700" onClick={() => setTeaching(true)}>Teach this statement</button>
        )}
      </div>
      {error && <p className="text-xs text-rose-600 mt-1" role="alert">{error}</p>}
      {teaching && (
        <Teach
          preview={preview}
          onCancel={() => setTeaching(false)}
          onSaved={(id) => { setTeaching(false); void qc.invalidateQueries({ queryKey: k('statement-layouts') }); use.mutate(id) }}
        />
      )}
    </section>
  )
}

function Teach({ preview, onCancel, onSaved }: {
  preview: ImportPreviewResponse
  onCancel: () => void
  onSaved: (layoutId: string) => void
}) {
  const lines = preview.other_lines ?? []
  const [name, setName] = useState('')
  const [bank, setBank] = useState('')
  const [picked, setPicked] = useState<{ line: number; piece: number } | null>(null)
  const [anchors, setAnchors] = useState<Partial<Record<LayoutFigure, LayoutAnchor>>>({})
  const [problem, setProblem] = useState<string | null>(null)

  const assign = (key: LayoutFigure) => {
    if (!picked) return
    const anchor = proposeAnchor(lines[picked.line], picked.piece)
    if (!anchor) { setProblem('No label words were found next to this figure; pick another figure.'); return }
    setProblem(null)
    setAnchors((a) => ({ ...a, [key]: anchor }))
    setPicked(null)
  }
  const save = useMutation({
    mutationFn: () => wwApi.createStatementLayout({ name: name.trim(), bank: bank.trim(), anchors }),
    onSuccess: (layout) => onSaved(layout.id),
    onError: (e) => setProblem(errorText(e, 'Could not save the layout.')),
  })
  const pickedText = picked ? lines[picked.line].pieces[picked.piece].text : null

  return (
    <div className="mt-3 space-y-2 border-t border-slate-100 pt-3">
      <p className="text-xs text-slate-500">
        Click a figure from the statement’s summary, then say which figure it is. Only the label words are saved, never the amounts.
      </p>
      {lines.length === 0 && <p className="text-slate-500">No summary figures were found on this statement.</p>}
      <ul className="max-h-60 overflow-y-auto rounded border border-slate-100 p-2 font-mono text-xs space-y-1">
        {lines.map((line, li) => (
          <li key={li} className="flex flex-wrap gap-1">
            {line.pieces.map((p, pi) => isAmountWord(p.text) ? (
              <button
                key={pi}
                type="button"
                aria-label={`Figure ${p.text}`}
                aria-pressed={picked?.line === li && picked.piece === pi}
                onClick={() => setPicked({ line: li, piece: pi })}
                className={`px-1 rounded border ${picked?.line === li && picked.piece === pi ? 'border-emerald-600 bg-emerald-50' : 'border-slate-300'}`}
              >
                {p.text}
              </button>
            ) : <span key={pi} className="text-slate-500">{p.text}</span>)}
          </li>
        ))}
      </ul>
      {pickedText && (
        <label className="flex flex-wrap items-center gap-2">
          <span>{pickedText} is the</span>
          <select aria-label="This figure is" value="" onChange={(e) => assign(e.target.value as LayoutFigure)} className={`${field} bg-white`}>
            <option value="">choose…</option>
            {FIGURES.map((f) => <option key={f.key} value={f.key}>{f.label}</option>)}
          </select>
        </label>
      )}
      {Object.keys(anchors).length > 0 && (
        <ul className="space-y-1">
          {(Object.entries(anchors) as [LayoutFigure, LayoutAnchor][]).map(([key, a]) => (
            <li key={key} className="flex flex-wrap items-center gap-2">
              <span className="w-40">{figureName(key)}</span>
              <input
                aria-label={`Label for ${figureName(key)}`}
                value={a.label}
                maxLength={60}
                onChange={(e) => setAnchors((all) => ({ ...all, [key]: { ...a, label: e.target.value } }))}
                className={`${field} w-56`}
              />
              <span className="text-xs text-slate-500">{a.where === 'below' ? 'figure under it' : 'figure after it'}</span>
              <button type="button" className="text-xs text-rose-600" onClick={() => setAnchors((all) => { const next = { ...all }; delete next[key]; return next })}>remove</button>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <input aria-label="Layout name" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} placeholder="Name, e.g. Lotus Platinum card" className={`${field} w-56`} />
        <input aria-label="Bank" value={bank} maxLength={80} onChange={(e) => setBank(e.target.value)} placeholder="Bank (optional)" className={`${field} w-40`} />
      </div>
      {!anchors.total_due && <p className="text-xs text-slate-500">A layout needs the total amount due.</p>}
      {problem && <p className="text-xs text-rose-600" role="alert">{problem}</p>}
      <div className="flex gap-2 justify-end">
        <button type="button" className="text-sm px-3 py-1.5 text-slate-500" onClick={onCancel}>Cancel</button>
        <button
          type="button"
          disabled={!name.trim() || !anchors.total_due || save.isPending}
          onClick={() => save.mutate()}
          className="text-sm px-3 py-1.5 bg-emerald-600 text-white rounded-lg disabled:opacity-50"
        >
          Save layout
        </button>
      </div>
    </div>
  )
}
