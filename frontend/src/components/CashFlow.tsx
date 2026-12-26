import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useOrgKey } from '@/lib/store'
import { wwApi, type CashFlowMonth } from '@/lib/api'
import { formatMoney, plainDecimal } from '@/lib/money'
import { InfoButton } from '@/components/InfoButton'

const ORG = '__organization'
const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white'
const MONTHS_BACK = 3

const monthLabel = (period: string) => {
  const [y, m] = period.split('-').map(Number)
  return new Date(y, m - 1, 1).toLocaleDateString(undefined, { month: 'short', year: 'numeric' })
}
const diff = (a: string | null, b: string | null) => (a == null || b == null ? null : (Number(a) - Number(b)).toFixed(4))

/** Cash and bank money month by month: what happened, what the Budget says is coming, and what should be left. */
export function CashFlow() {
  const k = useOrgKey()
  const [scope, setScope] = useState('')
  const [ahead, setAhead] = useState(6)
  const projects = useQuery({ queryKey: k('projects'), queryFn: wwApi.listProjects })
  const projectList = useMemo(() => (projects.data ?? []).filter((p) => !p.is_archived), [projects.data])
  // the whole organization is offered only when the server answers for it
  const org = useQuery({
    queryKey: k('cash-flow', ORG, ahead),
    queryFn: () => wwApi.getCashFlow({ months_back: MONTHS_BACK, months_ahead: ahead }),
    retry: false,
    placeholderData: (prev) => prev,
  })
  const orgAllowed = org.data !== undefined
  const current = scope === ORG && orgAllowed ? ORG : (projectList.find((p) => p.id === scope)?.id ?? projectList[0]?.id ?? '')
  const project = useQuery({
    queryKey: k('cash-flow', current, ahead),
    queryFn: () => wwApi.getCashFlow({ project_id: current, months_back: MONTHS_BACK, months_ahead: ahead }),
    enabled: current !== '' && current !== ORG,
  })
  const view = current === ORG ? org.data : project.data
  const loading = current !== ORG && current !== '' && project.isLoading

  return (
    <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4" aria-label="Cash flow">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="flex items-center gap-2 font-semibold">Cash flow <InfoButton id="plan.cashFlow" /></h2>
          <p className="text-xs text-slate-500">Your cash and bank accounts: what happened, what your Budget says is coming, and what should be left.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select aria-label="Cash flow for" value={current} onChange={(e) => setScope(e.target.value)} className={field}>
            {projectList.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            {orgAllowed && <option value={ORG}>Whole organization</option>}
          </select>
          <select aria-label="Months ahead" value={ahead} onChange={(e) => setAhead(Number(e.target.value))} className={field}>
            {[3, 6, 9, 12].map((n) => <option key={n} value={n}>{n} months ahead</option>)}
          </select>
        </div>
      </div>
      {loading && <p className="text-sm text-slate-500">Loading…</p>}
      {project.isError && current !== ORG && <p className="text-sm text-rose-700">The cash flow could not be loaded.</p>}
      {projects.isSuccess && projectList.length === 0 && <p className="text-sm text-slate-500">Create a project first; its cash flow appears here.</p>}
      {view && (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-left text-xs text-slate-500">
                  <th className="p-2 font-medium">Month</th>
                  <th className="p-2 text-right font-medium"><span className="inline-flex items-center gap-1">Starts with <InfoButton id="plan.startsWith" /></span></th>
                  <th className="p-2 text-right font-medium">Money in</th>
                  <th className="p-2 text-right font-medium">Money out</th>
                  <th className="p-2 text-right font-medium">Loan principal</th>
                  <th className="p-2 text-right font-medium"><span className="inline-flex items-center gap-1">Ends with <InfoButton id="plan.endsWith" /></span></th>
                </tr>
              </thead>
              <tbody>{view.months.map((m) => <MonthRow key={m.month} m={m} currency={view.currency} />)}</tbody>
            </table>
          </div>
          {view.missing_rates.length > 0 && (
            <p className="text-xs text-amber-700" role="status">
              Add exchange rates to count every amount: {view.missing_rates.map((r) => `${r.from_currency} to ${r.to_currency} from ${r.on_date}`).join('; ')}
            </p>
          )}
          <p className="flex items-center gap-1 text-xs text-slate-500">
            Actual figures follow your cash and bank accounts, so card spending shows when you pay the card. Projected figures follow your Budget, which counts card spending when you spend.
            <InfoButton id="plan.projectedVsActual" />
          </p>
        </>
      )}
    </section>
  )
}

function MonthRow({ m, currency }: { m: CashFlowMonth; currency: string }) {
  const money = (v: string | null) => (v == null ? '—' : formatMoney(plainDecimal(v), currency))
  const neg = (v: string | null) => (v != null && Number(v) < 0 ? 'text-rose-600' : '')
  const cell = 'p-2 text-right font-mono align-top'
  if (m.kind === 'current') {
    const three = (projected: string | null, actual: string | null, difference: string | null) => (
      <dl className="grid grid-cols-[auto_auto] justify-end gap-x-2 text-xs">
        <dt className="text-slate-500">Projected</dt><dd>{money(projected)}</dd>
        <dt className="text-slate-500">Actual</dt><dd>{money(actual)}</dd>
        <dt className="text-slate-500">Difference</dt><dd>{money(difference)}</dd>
      </dl>
    )
    return (
      <tr className="border-b border-slate-100 bg-emerald-50/40">
        <td className="p-2 align-top font-medium">{monthLabel(m.month)}<div className="text-xs font-normal text-slate-500">this month</div></td>
        <td className={cell}>{money(m.starts_with)}</td>
        <td className={cell}>{three(m.projected_in, m.actual_in, diff(m.actual_in, m.projected_in))}</td>
        <td className={cell}>{three(m.projected_out, m.actual_out, diff(m.projected_out, m.actual_out))}</td>
        <td className={cell}>{money(m.loan_principal)}</td>
        <td className={cell}>
          <dl className="grid grid-cols-[auto_auto] justify-end gap-x-2 text-xs">
            <dt className="text-slate-500">Projected</dt><dd className={`font-semibold ${neg(m.ends_with_projected)}`}>{money(m.ends_with_projected)}</dd>
            <dt className="text-slate-500">So far</dt><dd>{money(m.ends_with_actual)}</dd>
          </dl>
        </td>
      </tr>
    )
  }
  const past = m.kind === 'past'
  return (
    <tr className="border-b border-slate-100">
      <td className="p-2 align-top">{monthLabel(m.month)}<div className="text-xs text-slate-500">{past ? 'actual' : 'projected'}</div></td>
      <td className={cell}>{money(m.starts_with)}</td>
      <td className={`${cell} text-gain`}>{money(past ? m.actual_in : m.projected_in)}</td>
      <td className={`${cell} text-rose-600`}>{money(past ? m.actual_out : m.projected_out)}</td>
      <td className={cell}>{past ? '' : money(m.loan_principal)}</td>
      <td className={`${cell} font-medium ${neg(past ? m.ends_with_actual : m.ends_with_projected)}`}>{money(past ? m.ends_with_actual : m.ends_with_projected)}</td>
    </tr>
  )
}
