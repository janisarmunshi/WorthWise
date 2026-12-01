import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, Download, Printer } from 'lucide-react'
import { useOrgKey } from '@/lib/store'
import { wwApi } from '@/lib/api'
import { formatMoney, plainDecimal } from '@/lib/money'
import { rangeLabel } from '@/lib/dates'

const PAGE = 50

/** Blank when there is no figure: mixed currencies are never totalled. */
const money = (value: string | null, currency: string | null) =>
  value === null ? '—' : formatMoney(plainDecimal(value), currency)

interface Props {
  accountId: string
  onClose: () => void
  onOpenTransaction?: (id: string) => void
}

export function Ledger({ accountId, onClose, onOpenTransaction }: Props) {
  const k = useOrgKey()
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [offset, setOffset] = useState(0)
  const [exporting, setExporting] = useState(false)
  const [exportError, setExportError] = useState(false)

  const params = { date_from: dateFrom || undefined, date_to: dateTo || undefined }
  const q = useQuery({
    queryKey: k('ledger', accountId, params, offset),
    queryFn: () => wwApi.getLedger(accountId, { ...params, limit: PAGE, offset }),
  })

  const exportCsv = async () => {
    setExporting(true)
    setExportError(false)
    try {
      const url = await wwApi.ledgerCsvUrl(accountId, params)
      const a = document.createElement('a')
      a.href = url
      a.download = `ledger-${q.data?.account.code ?? accountId}.csv`
      document.body.appendChild(a)
      a.click()
      a.remove()
      URL.revokeObjectURL(url)
    } catch {
      setExportError(true)
    } finally {
      setExporting(false)
    }
  }

  const d = q.data
  const cur = d?.currency ?? d?.account.currency ?? null
  const total = d?.total_entries ?? 0

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-4 print:border-0 print:p-0">
      <div className="flex items-center justify-between mb-3 no-print">
        <button onClick={onClose} className="text-sm text-slate-600 flex items-center gap-1">
          <ArrowLeft className="h-4 w-4" />Back to chart
        </button>
        <div className="flex gap-3">
          <button onClick={exportCsv} disabled={exporting || !d} className="text-sm flex items-center gap-1 text-emerald-700 disabled:opacity-50">
            <Download className="h-4 w-4" />Export CSV
          </button>
          <button onClick={() => window.print()} className="text-sm flex items-center gap-1 text-emerald-700">
            <Printer className="h-4 w-4" />Print
          </button>
        </div>
      </div>

      {exportError && <p className="text-xs text-rose-600 mb-2 no-print">Export failed. Try again.</p>}
      {q.isLoading && <p className="text-sm text-slate-500">Loading ledger…</p>}
      {q.isError && <p className="text-sm text-rose-600">Failed to load ledger.</p>}

      {d && (
        <>
          <h2 className="font-semibold">{d.account.code} — {d.account.name}</h2>
          <p className="text-xs text-slate-500 mb-2">
            {rangeLabel(dateFrom, dateTo)}{d.account.is_heading ? ' (includes sub-accounts)' : ''}
            {d.currency ? ` · ${d.currency}` : ''}
          </p>
          {d.mixed_currencies && (
            <p className="text-xs text-amber-700 bg-amber-50 rounded px-2 py-1 mb-2">
              These entries are in more than one currency, so there is no running balance or total. Use Reports to see
              them converted.
            </p>
          )}
          <div className="flex gap-2 items-center mb-3 text-sm no-print">
            <label className="text-slate-500">From</label>
            <input type="date" value={dateFrom} onChange={(e) => { setDateFrom(e.target.value); setOffset(0) }} className="border border-slate-300 rounded-lg px-2 py-1" />
            <label className="text-slate-500">To</label>
            <input type="date" value={dateTo} onChange={(e) => { setDateTo(e.target.value); setOffset(0) }} className="border border-slate-300 rounded-lg px-2 py-1" />
          </div>

          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs text-slate-500 border-b border-slate-200">
                <th className="py-1 pr-2">Date</th>
                <th className="pr-2">Description</th>
                <th className="pr-2">Other account</th>
                <th className="pr-2 text-right">Debit</th>
                <th className="pr-2 text-right">Credit</th>
                <th className="text-right">Balance</th>
              </tr>
            </thead>
            <tbody>
              <tr className="bg-slate-50 font-medium">
                <td className="py-1 pr-2" colSpan={5}>Opening balance</td>
                <td className="text-right font-mono">{money(d.opening_balance, cur)}</td>
              </tr>
              {d.entries.map((e, i) => (
                <tr
                  key={`${e.transaction_id}-${e.account_id}-${i}`}
                  onClick={() => onOpenTransaction?.(e.transaction_id)}
                  className={`border-b border-slate-100 ${onOpenTransaction ? 'cursor-pointer hover:bg-slate-50' : ''}`}
                >
                  <td className="py-1 pr-2 whitespace-nowrap">{e.date}</td>
                  <td className="pr-2">
                    {e.description || e.payee_name || '—'}
                    {e.reference_no && <span className="text-xs text-slate-400 ml-1">#{e.reference_no}</span>}
                    {e.is_reversal && <span className="ml-1 text-[10px] px-1 rounded bg-rose-50 text-rose-700">reversal</span>}
                    {e.is_replacement && <span className="ml-1 text-[10px] px-1 rounded bg-sky-50 text-sky-700">replacement</span>}
                    {e.is_opening && <span className="ml-1 text-[10px] px-1 rounded bg-slate-100 text-slate-600">opening</span>}
                    {e.restricted && <span className="ml-1 text-[10px] px-1 rounded bg-amber-50 text-amber-700">primary view</span>}
                  </td>
                  <td className="pr-2 text-slate-600">{e.other_accounts}</td>
                  <td className="pr-2 text-right font-mono">{Number(e.debit) ? `${d.mixed_currencies ? `${e.currency} ` : ''}${money(e.debit, e.currency)}` : ''}</td>
                  <td className="pr-2 text-right font-mono">{Number(e.credit) ? `${d.mixed_currencies ? `${e.currency} ` : ''}${money(e.credit, e.currency)}` : ''}</td>
                  <td className="text-right font-mono">{money(e.balance, cur)}</td>
                </tr>
              ))}
              {d.entries.length === 0 && (
                <tr><td colSpan={6} className="py-3 text-center text-slate-400">No entries in this range.</td></tr>
              )}
              <tr className="font-semibold border-t border-slate-300">
                <td className="py-1" colSpan={3}>Totals</td>
                <td className="pr-2 text-right font-mono">{money(d.total_debit, cur)}</td>
                <td className="pr-2 text-right font-mono">{money(d.total_credit, cur)}</td>
                <td />
              </tr>
              <tr className="font-semibold">
                <td className="py-1" colSpan={5}>Closing balance</td>
                <td className="text-right font-mono">{money(d.closing_balance, cur)}</td>
              </tr>
            </tbody>
          </table>

          <div className="flex items-center justify-between mt-3 text-xs text-slate-500 no-print">
            <span>{total === 0 ? 0 : offset + 1}–{Math.min(offset + PAGE, total)} of {total}</span>
            <div className="flex gap-2">
              <button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))} className="px-2 py-1 border rounded disabled:opacity-40">Previous</button>
              <button disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)} className="px-2 py-1 border rounded disabled:opacity-40">Next</button>
            </div>
          </div>
        </>
      )}
    </div>
  )
}
