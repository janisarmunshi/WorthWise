import { Area, AreaChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { ReportData } from '@/lib/api'
import { seriesChange, type Range } from '@/lib/dashboard'
import { formatMoney } from '@/lib/money'
import { card, CardHead, isNeg, money, sign, useTokens } from './ui'

const RANGES: Range[] = ['1M', '3M', '1Y', '5Y']
const RANGE_WORDS: Record<Range, string> = { '1M': 'this past month', '3M': 'in 3 months', '1Y': 'this past year', '5Y': 'in 5 years' }

interface Props {
  series?: ReportData
  monthChange: string | null
  currency: string | null
  range: Range
  onRange: (r: Range) => void
  loading: boolean
}

/** The big question first: is the family's net worth growing? */
export function NetWorthHero({ series, monthChange, currency, range, onRange, loading }: Props) {
  const c = useTokens({ line: 'emerald-600', fill: 'emerald-400', axis: 'slate-500', gain: 'gain', loss: 'rose-600', liab: 'rose-500' })
  const total = series?.series?.find((s) => s.key === 'total') ?? series?.series?.[0]
  const points = total?.points ?? []
  const last = points[points.length - 1]
  const delta = seriesChange(points)
  const assets = Number(last?.assets ?? 0), liabilities = Number(last?.liabilities ?? 0)
  const share = assets + liabilities > 0 ? (assets / (assets + liabilities)) * 100 : 0
  const data = points.map((p) => ({ date: p.date, value: Number(p.net_worth) }))
  const up = (v: string) => (isNeg(v) ? '▼' : '▲')

  return (
    <section className={`${card} md:p-6`} aria-label="Net worth">
      <CardHead title="Family net worth" link="Net worth report" tab="reports" />
      <div className="mt-2 grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <div>
          <p className="text-4xl md:text-5xl font-bold tracking-tight">
            {loading && !last ? '…' : money(last?.net_worth ?? null, currency)}
            {last && currency && <span className="ml-2 text-base font-medium text-slate-500">{currency}</span>}
          </p>
          {monthChange !== null && (
            <p className={`mt-2 text-sm font-medium ${isNeg(monthChange) ? 'text-rose-600' : 'text-gain'}`}>
              {up(monthChange)} {money(sign(monthChange), currency)} this month
            </p>
          )}
          {points.length > 1 && (
            <p className="mt-1 text-sm text-slate-600">
              <span className={isNeg(delta.change) ? 'text-rose-600' : 'text-gain'}>{up(delta.change)} {money(sign(delta.change), currency)}</span>
              {delta.percent !== null && <span> ({delta.percent > 0 ? '+' : ''}{delta.percent}%)</span>} {RANGE_WORDS[range]}
            </p>
          )}
          {last && (
            <div className="mt-5">
              <dl className="flex justify-between gap-4 text-sm">
                <div><dt className="text-xs text-slate-500">What you own</dt><dd className="font-semibold text-gain">{money(last.assets, currency)}</dd></div>
                <div className="text-right"><dt className="text-xs text-slate-500">What you owe</dt><dd className="font-semibold text-rose-600">{money(last.liabilities, currency)}</dd></div>
              </dl>
              <div className="mt-2 flex h-2.5 gap-0.5 overflow-hidden rounded-full" role="img"
                aria-label={`Owned ${money(last.assets, currency)}, owed ${money(last.liabilities, currency)}`}>
                <div className="rounded-full" style={{ width: `${share}%`, background: c.gain }} />
                <div className="flex-1 rounded-full" style={{ background: liabilities > 0 ? c.liab : 'transparent' }} />
              </div>
            </div>
          )}
        </div>
        <div>
          <div role="radiogroup" aria-label="Chart range" className="flex justify-end gap-1">
            {RANGES.map((r) => (
              <button key={r} type="button" role="radio" aria-checked={range === r} onClick={() => onRange(r)}
                className={`min-h-[36px] rounded-md border px-3 py-1 text-xs font-medium sm:min-h-0 ${range === r ? 'border-emerald-600 bg-emerald-600 text-white' : 'border-slate-200 text-slate-600 hover:bg-slate-50'}`}>
                {r}
              </button>
            ))}
          </div>
          {data.length > 1 ? (
            <div className="mt-2 h-44" aria-hidden="true">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={data} margin={{ left: 0, right: 4, top: 8, bottom: 0 }}>
                  <defs>
                    <linearGradient id="nwFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor={c.fill} stopOpacity={0.35} />
                      <stop offset="100%" stopColor={c.fill} stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <XAxis dataKey="date" tick={{ fontSize: 11, fill: c.axis }} tickLine={false} axisLine={false} minTickGap={40}
                    tickFormatter={(d: string) => new Date(`${d}T00:00:00`).toLocaleDateString(undefined, { month: 'short', ...(range === '5Y' ? { year: '2-digit' } : {}) })} />
                  <YAxis hide domain={['dataMin', 'dataMax']} />
                  <Tooltip formatter={(v: unknown) => formatMoney(Number(v).toFixed(2), currency)} labelFormatter={(d: unknown) => String(d)} />
                  <Area type="monotone" dataKey="value" name="Net worth" stroke={c.line} strokeWidth={2.5} fill="url(#nwFill)" dot={false} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <p className="mt-6 text-sm text-slate-500">The trend line appears once there are entries over time.</p>
          )}
          {data.length > 1 && <p className="sr-only">Net worth went from {money(delta.start, currency)} to {money(delta.end, currency)} {RANGE_WORDS[range]}.</p>}
        </div>
      </div>
    </section>
  )
}
