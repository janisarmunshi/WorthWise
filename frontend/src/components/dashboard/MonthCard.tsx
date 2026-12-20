import { Bar, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis } from 'recharts'
import type { ReportData } from '@/lib/api'
import { monthFlows, savingsRate } from '@/lib/dashboard'
import { formatMoney } from '@/lib/money'
import { card, CardHead, Empty, isNeg, Loading, money, useTokens } from './ui'

/** Living within our means: this month's money in, out and kept, and the last six months beside it. */
export function MonthCard({ report, loading }: { report?: ReportData; loading: boolean }) {
  const c = useTokens({ inn: 'gain', out: 'rose-500', saved: 'slate-600', axis: 'slate-500' })
  const flows = monthFlows(report)
  const cur = report?.currency ?? null
  const now = flows[flows.length - 1]
  const rate = now ? savingsRate(now.income, now.saved) : null
  const data = flows.map((f) => ({
    label: new Date(`${f.month}-01T00:00:00`).toLocaleDateString(undefined, { month: 'short' }),
    in: Number(f.income), out: Number(f.spent), saved: Number(f.saved),
  }))
  return (
    <section className={card} aria-label="This month">
      <CardHead title="This month" link="Income & expenses" tab="reports" />
      {loading ? <Loading /> : !now ? <Empty>No income or spending recorded yet.</Empty> : (
        <>
          <dl className="mt-3 grid grid-cols-3 gap-2">
            <div className="rounded-lg bg-slate-50 p-2.5"><dt className="text-xs text-slate-500">Money in</dt><dd className="font-semibold text-gain">{money(now.income, cur)}</dd></div>
            <div className="rounded-lg bg-slate-50 p-2.5"><dt className="text-xs text-slate-500">Money out</dt><dd className="font-semibold text-rose-600">{money(now.spent, cur)}</dd></div>
            <div className="rounded-lg bg-slate-50 p-2.5">
              <dt className="text-xs text-slate-500">Kept</dt>
              <dd className={`font-semibold ${isNeg(now.saved) ? 'text-rose-600' : ''}`}>{money(now.saved, cur)}</dd>
              {rate !== null && <dd className="text-xs text-slate-500">{rate}% of income</dd>}
            </div>
          </dl>
          {data.length > 1 && (
            <figure className="mt-3">
              <div className="h-40" aria-hidden="true">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart data={data} margin={{ left: 0, right: 0, top: 8, bottom: 0 }} barGap={2}>
                    <XAxis dataKey="label" tick={{ fontSize: 11, fill: c.axis }} tickLine={false} axisLine={false} />
                    <Tooltip formatter={(v: unknown) => formatMoney(Number(v).toFixed(2), cur)} />
                    <Bar dataKey="in" name="Money in" fill={c.inn} radius={[4, 4, 0, 0]} maxBarSize={18} />
                    <Bar dataKey="out" name="Money out" fill={c.out} radius={[4, 4, 0, 0]} maxBarSize={18} />
                    <Line dataKey="saved" name="Kept" stroke={c.saved} strokeWidth={2} dot={false} type="monotone" />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
              <figcaption className="mt-1 flex gap-4 text-xs text-slate-600">
                <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-sm" style={{ background: c.inn }} />In</span>
                <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-sm" style={{ background: c.out }} />Out</span>
                <span className="flex items-center gap-1"><span className="h-0.5 w-3" style={{ background: c.saved }} />Kept</span>
                <span className="ml-auto">Last {data.length} months</span>
              </figcaption>
            </figure>
          )}
        </>
      )}
    </section>
  )
}
