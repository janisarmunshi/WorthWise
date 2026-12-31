import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ArrowLeft } from 'lucide-react'
import { useOrgKey, useTxnNav } from '@/lib/store'
import { wwApi, type DrillRef } from '@/lib/api'
import type { ReportQuery } from '@/lib/reportParams'
import { TransactionDetail } from '@/components/TransactionDetail'
import { MissingRates } from './MissingRates'
import { ReportTable } from './ReportTable'
import { amount, currencyColumns } from './format'

const PAGE = 50

/** The drill link's own dates and filters on top of the report's view, projects and amounts. */
function params(query: ReportQuery, ref: DrillRef) {
  const out: Record<string, unknown> = {
    currency_view: query.currency_view,
    currency: query.currency,
    project_ids: query.project_ids,
  }
  for (const [key, value] of Object.entries(ref)) if (value !== null) out[key] = value
  return out
}

interface Props {
  query: ReportQuery
  drill: DrillRef
  title: string
  onClose: () => void
  onDrill: (ref: DrillRef, title: string) => void
  onOpenRates: () => void
}

export function DrillDown({ query, drill, title, onClose, onDrill, onOpenRates }: Props) {
  return (
    <div>
      <button onClick={onClose} className="text-sm text-slate-600 flex items-center gap-1 mb-2 no-print">
        <ArrowLeft className="h-4 w-4" />Back to the report
      </button>
      <h3 className="font-semibold">{title}</h3>
      <p className="text-xs text-slate-500 mb-2">
        {drill.basis === 'closing' || !drill.date_from ? `Up to ${drill.date_to}` : `${drill.date_from} to ${drill.date_to}`}
      </p>
      {drill.basis === 'surplus' ? (
        <Surplus query={query} drill={drill} onDrill={onDrill} onOpenRates={onOpenRates} />
      ) : drill.basis === 'fx_diff' ? (
        <ExchangeDifference query={query} drill={drill} onOpenRates={onOpenRates} />
      ) : (
        <Entries key={JSON.stringify(drill)} query={query} drill={drill} onOpenRates={onOpenRates} />
      )}
    </div>
  )
}

/** Income and expenses behind a surplus row, for that column's dates, project or currency. */
function Surplus({
  query, drill, onDrill, onOpenRates,
}: {
  query: ReportQuery
  drill: DrillRef
  onDrill: (ref: DrillRef, title: string) => void
  onOpenRates: () => void
}) {
  const k = useOrgKey()
  const p = {
    date_from: drill.date_from ?? undefined,
    date_to: drill.date_to,
    currency_view: query.currency_view,
    currency: query.currency,
    project_ids: drill.project_id ? [drill.project_id] : query.project_ids,
    columns: 'total',
    compare: 'none',
  }
  const q = useQuery({ queryKey: k('report', 'profit-loss', p), queryFn: () => wwApi.getReport('profit-loss', p) })
  if (q.isLoading) return <p className="text-sm text-slate-500">Loading…</p>
  if (q.isError || !q.data) return <p className="text-sm text-rose-600">Could not load income and expenses.</p>
  if (!q.data.complete) return <MissingRates missing={q.data.missing_rates} onOpenRates={onOpenRates} />
  let report = q.data
  // as entered: only the clicked currency's columns (its Primary, Secondary and Total)
  if (drill.txn_currency) report = currencyColumns(report, drill.txn_currency)
  return <ReportTable report={report} onDrill={onDrill} />
}

function Entries({ query, drill, onOpenRates }: { query: ReportQuery; drill: DrillRef; onOpenRates: () => void }) {
  const k = useOrgKey()
  const [offset, setOffset] = useState(0)
  const [open, setOpen] = useState<string | null>(null)
  const ask = useTxnNav((s) => s.ask)
  const p = params(query, drill)
  const q = useQuery({
    queryKey: k('report-entries', p, offset),
    queryFn: () => wwApi.reportEntries({ ...p, limit: PAGE, offset }),
  })
  if (q.isLoading) return <p className="text-sm text-slate-500">Loading entries…</p>
  if (q.isError || !q.data) return <p className="text-sm text-rose-600">Could not load the entries.</p>
  const d = q.data
  if (!d.complete) return <MissingRates missing={d.missing_rates} onOpenRates={onOpenRates} />
  const converted = d.entries.some((e) => e.currency !== (d.currency ?? e.currency))

  return (
    <div className={open ? 'grid gap-4 lg:grid-cols-[1fr_360px]' : ''}>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs text-slate-500 border-b border-slate-200">
              <th className="py-1 pr-3">Date</th>
              <th className="pr-3">Project</th>
              <th className="pr-3 min-w-[12rem]">Description</th>
              <th className="pr-3 min-w-[8rem]">Account</th>
              <th className="pr-3 min-w-[8rem]">Other account</th>
              <th className="pr-3 text-right whitespace-nowrap">Primary</th>
              <th className="pr-3 text-right whitespace-nowrap">Secondary</th>
              <th className="pr-3 text-right whitespace-nowrap">Total</th>
              {converted && (
                <>
                  <th className="pr-3 text-right whitespace-nowrap">Primary in {d.currency}</th>
                  <th className="pr-3 text-right whitespace-nowrap">Secondary in {d.currency}</th>
                  <th className="text-right whitespace-nowrap">Total in {d.currency}</th>
                </>
              )}
            </tr>
          </thead>
          <tbody>
            {d.entries.map((e, i) => (
              <tr key={`${e.transaction_id}-${e.account_id}-${i}`} onClick={() => setOpen(e.transaction_id)} className="border-b border-slate-100 cursor-pointer hover:bg-slate-50">
                <td className="py-1 pr-3 whitespace-nowrap">{e.date}</td>
                <td className="pr-3">{e.project_name}</td>
                <td className="pr-3">{e.description || e.payee || '—'}</td>
                <td className="pr-3">{e.account_name}</td>
                <td className="pr-3 text-slate-600">{e.other_accounts}</td>
                <td className="pr-3 text-right font-mono whitespace-nowrap">{e.currency} {amount(e.primary, e.currency)}</td>
                <td className="pr-3 text-right font-mono whitespace-nowrap">{amount(e.secondary, e.currency)}</td>
                <td className="pr-3 text-right font-mono whitespace-nowrap">{amount(e.amount, e.currency)}</td>
                {converted && (
                  <>
                    <td className="pr-3 text-right font-mono whitespace-nowrap">{e.converted_primary === null ? '' : amount(e.converted_primary, d.currency)}</td>
                    <td className="pr-3 text-right font-mono whitespace-nowrap">{e.converted_secondary === null ? '' : amount(e.converted_secondary, d.currency)}</td>
                    <td className="text-right font-mono whitespace-nowrap">{e.converted === null ? '' : amount(e.converted, d.currency)}</td>
                  </>
                )}
              </tr>
            ))}
          </tbody>
        </table>
        {d.total_entries === 0 && <p className="text-sm text-slate-400 py-2">No entries.</p>}
        <div className="mt-2 text-sm text-right">
          {d.subtotals.map((s) => (
            <p key={s.currency} className="text-slate-600">
              {s.currency} entries:{' '}
              <span className="font-mono">
                Primary {amount(s.primary, s.currency)} · Secondary {amount(s.secondary, s.currency)} · Total {amount(s.amount, s.currency)}
              </span>
            </p>
          ))}
          {d.total === null && d.subtotals.length > 1 && (
            <p className="text-xs text-slate-500">No grand total: these entries are in different currencies.</p>
          )}
          {d.total !== null && (
            <p className="font-semibold">
              Total {d.currency ?? ''}:{' '}
              <span className="font-mono">
                {(() => {
                  const c = d.currency ?? d.subtotals[0]?.currency ?? null
                  return `Primary ${amount(d.total_primary ?? d.total, c)} · Secondary ${amount(d.total_secondary ?? '0', c)} · Total ${amount(d.total, c)}`
                })()}
              </span>
            </p>
          )}
        </div>
        <div className="flex items-center justify-between mt-2 text-xs text-slate-500 no-print">
          <span>{d.total_entries === 0 ? 0 : offset + 1}–{Math.min(offset + PAGE, d.total_entries)} of {d.total_entries}</span>
          <div className="flex gap-2">
            <button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))} className="px-2 py-1 border rounded disabled:opacity-40">Previous</button>
            <button disabled={offset + PAGE >= d.total_entries} onClick={() => setOffset(offset + PAGE)} className="px-2 py-1 border rounded disabled:opacity-40">Next</button>
          </div>
        </div>
      </div>
      {open && (
        <TransactionDetail
          id={open}
          onClose={() => setOpen(null)}
          onOpen={setOpen}
          onEdit={(t) => ask({ id: t.id, action: 'edit' })}
          onCorrect={(t) => ask({ id: t.id, action: 'correct' })}
          onDuplicate={(t) => ask({ id: t.id, action: 'duplicate' })}
        />
      )}
    </div>
  )
}

function ExchangeDifference({ query, drill, onOpenRates }: { query: ReportQuery; drill: DrillRef; onOpenRates: () => void }) {
  const k = useOrgKey()
  const p = params(query, drill)
  const q = useQuery({ queryKey: k('report-fx', p), queryFn: () => wwApi.exchangeDifference(p) })
  if (q.isLoading) return <p className="text-sm text-slate-500">Loading…</p>
  if (q.isError || !q.data) return <p className="text-sm text-rose-600">Could not load the breakdown.</p>
  const d = q.data
  if (!d.complete) return <MissingRates missing={d.missing_rates} onOpenRates={onOpenRates} />
  return (
    <table className="w-full text-sm">
      <thead>
        <tr className="text-xs text-slate-500 border-b border-slate-200">
          <th className="py-1 text-left">Currency</th>
          <th className="text-right">Assets less liabilities</th>
          <th className="text-right">At the rates of the day</th>
          <th className="text-right">At the closing rate</th>
          <th className="text-right">Difference</th>
        </tr>
      </thead>
      <tbody>
        {d.rows.map((r) => (
          <tr key={r.currency} className="border-b border-slate-100 text-right font-mono">
            <td className="py-1 text-left font-sans">{r.currency}</td>
            <td>{amount(r.balance, r.currency)}</td>
            <td>{amount(r.at_movement, d.currency)}</td>
            <td>{amount(r.at_closing, d.currency)}</td>
            <td>{amount(r.difference, d.currency)}</td>
          </tr>
        ))}
        {d.total !== null && (
          <tr className="font-semibold text-right">
            <td className="py-1 text-left" colSpan={4}>Exchange difference</td>
            <td className="font-mono">{amount(d.total, d.currency)}</td>
          </tr>
        )}
      </tbody>
    </table>
  )
}
