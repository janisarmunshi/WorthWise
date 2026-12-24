import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useOrgKey } from '@/lib/store'
import { wwApi } from '@/lib/api'
import { localToday } from '@/lib/dates'
import { formatMoney } from '@/lib/money'
import { MissingRates } from './MissingRates'
import { accountLabel } from '@/lib/accounts'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5'
const tone = (v: string | null) => (v === null ? 'text-slate-400' : Number(v) > 0 ? 'text-gain' : Number(v) < 0 ? 'text-rose-700' : '')

/** Money kept in other currencies: what it was booked at, what it is worth on the day, and the difference. */
export function Revaluation({ currency, projectIds, onOpenRates }: { currency: string; projectIds: string[]; onOpenRates: () => void }) {
  const k = useOrgKey()
  const [on, setOn] = useState(localToday())
  const q = useQuery({
    queryKey: k('report', 'revaluation', on, currency, projectIds),
    queryFn: () => wwApi.revaluation({ date_to: on, currency: currency || undefined, project_ids: projectIds.length ? projectIds : undefined }),
    enabled: !!on,
  })
  const r = q.data
  const cur = r?.currency ?? currency
  return (
    <section className="space-y-3" aria-label="Currency gains">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="font-medium">Gains and losses on other currencies</h3>
          <p className="text-xs text-slate-500 max-w-prose">
            Accounts holding money in another currency, valued at the rates of the days the money came in and at the rate on the date you pick.
            The difference is what exchange rates have done to them: a gain until you convert or spend it. Nothing is posted to your books.
          </p>
        </div>
        <label className="text-xs text-slate-600 flex items-center gap-2 no-print">On <input type="date" value={on} onChange={(e) => setOn(e.target.value)} className={field} /></label>
      </div>
      {q.isError && <p className="text-sm text-rose-600" role="alert">This report could not be loaded.</p>}
      {r && r.missing_rates.length > 0 && <MissingRates missing={r.missing_rates} onOpenRates={onOpenRates} />}
      {r && r.rows.length === 0 && <p className="text-sm text-slate-500">Every balance is in {cur}: nothing to revalue.</p>}
      {r && r.rows.length > 0 && (
        <>
          <div className="grid gap-3 grid-cols-3 text-sm max-w-xl">
            <div><p className="text-xs text-slate-500">On money you have</p><p className={`font-medium ${tone(r.gain_on_assets)}`}>{formatMoney(r.gain_on_assets, cur)}</p></div>
            <div><p className="text-xs text-slate-500">On money you owe</p><p className={`font-medium ${tone(r.gain_on_liabilities)}`}>{formatMoney(r.gain_on_liabilities, cur)}</p></div>
            <div><p className="text-xs text-slate-500">Altogether</p><p className={`text-lg font-semibold ${tone(r.total_gain)}`}>{formatMoney(r.total_gain, cur)}</p></div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-xs text-slate-500 border-b border-slate-200">
                  <th className="p-2">Account</th><th className="p-2 text-right">Balance</th><th className="p-2 text-right">Booked at</th>
                  <th className="p-2 text-right">Rate on {r.date_to}</th><th className="p-2 text-right">Worth now</th><th className="p-2 text-right">Gain or loss</th>
                </tr>
              </thead>
              <tbody>
                {r.rows.map((x) => (
                  <tr key={`${x.account_id}-${x.currency}`} className="border-b border-slate-50">
                    <td className="p-2">{accountLabel(x, ' ')}{x.type === 'liability' && <span className="text-xs text-slate-400"> (owed)</span>}</td>
                    <td className="p-2 text-right font-mono">{formatMoney(x.balance, x.currency)}</td>
                    <td className="p-2 text-right font-mono">{x.booked === null ? '—' : formatMoney(x.booked, cur)}</td>
                    <td className="p-2 text-right font-mono">{x.rate === null ? '—' : Number(x.rate).toPrecision(6)}</td>
                    <td className="p-2 text-right font-mono">{x.worth_now === null ? '—' : formatMoney(x.worth_now, cur)}</td>
                    <td className={`p-2 text-right font-mono ${tone(x.gain)}`}>{x.gain === null ? '—' : formatMoney(x.gain, cur)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-xs text-slate-500">The total is the same as the “Exchange difference” line on the balance sheet. Keep rates up to date under Exchange rates so this stays current.</p>
        </>
      )}
    </section>
  )
}
