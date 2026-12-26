import type { Budget } from '@/lib/api'
import { budgetRing, type PlannedSpending } from '@/lib/dashboard'
import { card, CardHead, Empty, isNeg, Loading, money, sign, useTokens } from './ui'

/** This month's budgets as one ring, with what is left to spend each day. */
export function BudgetRing({ budgets, plans = [], period, currency, today, loading }: {
  budgets?: Budget[]; plans?: PlannedSpending[]; period: string; currency: string | null; today: string; loading: boolean
}) {
  const c = useTokens({ track: 'slate-100', ok: 'emerald-600', over: 'rose-500' })
  const r = budgetRing(budgets ?? [], plans, period, currency ?? '', today)
  const limit = Number(r.limit), spent = Number(r.spent)
  const used = limit > 0 ? Math.min(1, spent / limit) : 0
  const R = 52, C = 2 * Math.PI * R
  const [y, m, d] = today.split('-').map(Number)
  const pace = d / new Date(Date.UTC(y, m, 0)).getUTCDate()
  const hasMain = limit > 0
  return (
    <section className={card} aria-label="Budgets">
      <CardHead title="Budget this month" link="Budget" tab="budgets" />
      {loading ? <Loading /> : !hasMain && r.others.length === 0 ? <Empty>No spending limit or planned spending for this month.</Empty> : (
        <>
          {hasMain && (
            <div className="mt-3 flex items-center gap-5">
              <svg viewBox="0 0 128 128" className="h-32 w-32 shrink-0" role="img"
                aria-label={`${money(r.spent, currency)} spent of ${money(r.limit, currency)}`}>
                <circle cx="64" cy="64" r={R} fill="none" stroke={c.track} strokeWidth="12" />
                <circle cx="64" cy="64" r={R} fill="none" stroke={isNeg(r.left) ? c.over : c.ok} strokeWidth="12" strokeLinecap="round"
                  strokeDasharray={`${used * C} ${C}`} transform="rotate(-90 64 64)" />
                {/* where an even pace would be today */}
                <line x1="64" y1="6" x2="64" y2="18" stroke="currentColor" strokeWidth="2" className="text-slate-500"
                  transform={`rotate(${pace * 360} 64 64)`} />
                <text x="64" y="58" textAnchor="middle" className="fill-slate-500" fontSize="10">{isNeg(r.left) ? 'Over by' : 'Left'}</text>
                <text x="64" y="76" textAnchor="middle" className="fill-slate-900" fontSize="15" fontWeight="700">{money(sign(r.left), currency)}</text>
              </svg>
              <div className="min-w-0 text-sm">
                <p><span className="text-lg font-semibold">{money(r.spent, currency)}</span> <span className="text-slate-500">of {money(r.limit, currency)}</span></p>
                {r.perDay !== null
                  ? <p className="mt-1 text-slate-600">Safe to spend <span className="font-semibold text-gain">{money(r.perDay, currency)}</span> a day for the rest of the month</p>
                  : <p className="mt-1 text-rose-600">Nothing left to spend this month.</p>}
                <p className="mt-2 flex flex-wrap gap-1.5 text-xs">
                  {r.over > 0 && <span className="rounded bg-rose-50 px-2 py-0.5 text-rose-700">{r.over} over</span>}
                  {r.near > 0 && <span className="rounded bg-amber-50 px-2 py-0.5 text-amber-800">{r.near} near limit</span>}
                  {r.onTrack > 0 && <span className="rounded bg-emerald-50 px-2 py-0.5 text-gain">{r.onTrack} on track</span>}
                </p>
              </div>
            </div>
          )}
          {hasMain && <p className="mt-2 text-xs text-slate-500">The tick shows where an even pace would be today.</p>}
          {r.others.length > 0 && (
            <ul className="mt-3 divide-y divide-slate-100 text-sm">
              {r.others.map((b) => (
                <li key={b.id} className="flex justify-between py-1.5">
                  <span className="truncate">{b.name}</span>
                  <span className={b.is_over_budget ? 'text-rose-600' : 'text-slate-600'}>{money(b.spent, b.currency)} of {money(b.limit_amount, b.currency)}</span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  )
}
