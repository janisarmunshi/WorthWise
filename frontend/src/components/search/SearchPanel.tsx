import { useEffect, useMemo, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Search, X } from 'lucide-react'
import { wwApi, type SearchHit, type SearchResponse } from '@/lib/api'
import { useOrgKey } from '@/lib/store'
import { useOpenRecord, type OpenRequest } from '@/lib/openRecord'
import { GROUP_LABELS, SEARCH_COVERS, SEARCH_EXAMPLE, hitToOpenRequest } from '@/lib/search'

const DEBOUNCE_MS = 300

function amountText(hit: SearchHit): string | null {
  if (hit.amount == null) return null
  const n = Number(hit.amount)
  const shown = Number.isFinite(n) ? n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : hit.amount
  return hit.currency ? `${hit.currency} ${shown}` : shown
}

/** Transactions with the same words and amount range the server searched, so both lists agree. */
function seeAllRequest(r: SearchResponse): OpenRequest {
  return {
    kind: 'transactions-filter', q: r.words.join(' '),
    ...(r.amount_min != null && r.amount_max != null ? { amountMin: String(r.amount_min), amountMax: String(r.amount_max) } : {}),
  }
}

function details(hit: SearchHit): string {
  const parts = [hit.date, hit.subtitle, hit.project_name, amountText(hit), hit.status === 'void' ? 'voided' : hit.status === 'done' ? 'done' : null]
  return parts.filter(Boolean).join(' · ')
}

/** Global search: one box, results grouped by kind; a result opens on its own screen. */
export function SearchPanel({ onClose }: { onClose: () => void }) {
  const k = useOrgKey()
  const openRecord = useOpenRecord((s) => s.open)
  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  const [active, setActive] = useState(0)
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => { inputRef.current?.focus() }, [])
  useEffect(() => {
    const h = setTimeout(() => { setQ(text.trim()); setActive(0) }, DEBOUNCE_MS)
    return () => clearTimeout(h)
  }, [text])

  // keyed by the query, so a slow answer for an older query never shows over a newer one
  const results = useQuery({ queryKey: k('search', q), queryFn: () => wwApi.search(q), enabled: q.length > 0 })
  const groups = useMemo(() => (results.data?.groups ?? []).filter((g) => g.hits.length > 0), [results.data])
  const flat = useMemo(() => groups.flatMap((g) => g.hits), [groups])

  const choose = (hit: SearchHit) => { openRecord(hitToOpenRequest(hit)); onClose() }
  // Escape closes from anywhere in the panel; the arrows and Enter belong to the search box only,
  // so Enter on a focused button (Close, a result) does what that button says
  const onPanelKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape') { e.preventDefault(); onClose() }
  }
  const settled = text.trim() === q // Enter before the newest words have been searched would open an old result
  const onInputKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setActive((i) => Math.min(i + 1, Math.max(flat.length - 1, 0))) }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setActive((i) => Math.max(i - 1, 0)) }
    else if (e.key === 'Enter') { e.preventDefault(); if (settled && flat[active]) choose(flat[active]) }
  }

  const entries = results.data?.groups.find((g) => g.kind === 'transactions')
  const searched = q.length > 0 && results.isSuccess

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-slate-900/30 sm:p-6" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label="Search"
        className="flex h-full w-full flex-col bg-white sm:h-auto sm:max-h-[80vh] sm:max-w-2xl sm:rounded-2xl sm:shadow-xl"
        onClick={(e) => e.stopPropagation()} onKeyDown={onPanelKeyDown}>
        <div className="flex items-center gap-2 border-b border-slate-200 px-4 py-3">
          <Search className="h-4 w-4 shrink-0 text-slate-500" aria-hidden />
          <input ref={inputRef} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={onInputKeyDown} maxLength={200}
            aria-label="Search entries, loans and more" placeholder="Search by name or amount"
            className="min-w-0 flex-1 bg-transparent py-1 text-base outline-none placeholder:text-slate-400" />
          <button type="button" className="icon-btn text-slate-500" aria-label="Close search" onClick={onClose}><X className="h-4 w-4" /></button>
        </div>
        <div className="flex-1 overflow-y-auto px-2 py-2">
          {!q && (
            <div className="px-3 py-4 text-sm text-slate-600">
              <p className="font-medium text-slate-800">{SEARCH_EXAMPLE}</p>
              <p className="mt-1">Searches {SEARCH_COVERS} in every project you can open.</p>
            </div>
          )}
          {q && results.isLoading && <p className="px-3 py-4 text-sm text-slate-500">Searching…</p>}
          {q && results.isError && <p className="px-3 py-4 text-sm text-red-700">Search didn't work. Check your connection and try again.</p>}
          {searched && groups.length === 0 && (
            <p className="px-3 py-4 text-sm text-slate-600">Nothing found for "{q}". {SEARCH_EXAMPLE}.</p>
          )}
          {groups.map((g) => (
            <section key={g.kind} aria-label={GROUP_LABELS[g.kind] ?? g.kind} className="mb-2">
              <h3 className="px-3 pb-1 pt-2 text-xs font-semibold text-slate-500">{GROUP_LABELS[g.kind] ?? g.kind}</h3>
              <ul>
                {g.hits.map((hit) => {
                  const i = flat.indexOf(hit)
                  return (
                    <li key={`${hit.kind}-${hit.id}`}>
                      <button type="button" onClick={() => choose(hit)} onMouseEnter={() => setActive(i)}
                        className={`w-full rounded-lg px-3 py-2 text-left ${i === active ? 'bg-slate-100' : 'hover:bg-slate-50'}`}>
                        <span className="block truncate text-sm font-medium text-slate-900">{hit.title}</span>
                        {details(hit) && <span className="block text-xs text-slate-500">{details(hit)}</span>}
                      </button>
                    </li>
                  )
                })}
              </ul>
              {g.kind === 'transactions' && entries?.more && (
                <button type="button" className="px-3 py-1 text-sm text-emerald-700 hover:underline"
                  onClick={() => { openRecord(seeAllRequest(results.data!)); onClose() }}>
                  See all in Transactions
                </button>
              )}
            </section>
          ))}
        </div>
      </div>
    </div>
  )
}
