import type { Account, Goal, LoanSummary, Project, ReportData, Transaction } from '@/lib/api'
import { debtChange, goalOrder, projectValues, type Point } from '@/lib/dashboard'
import { goalProgress } from '@/lib/plan'
import { goToTab } from '@/lib/nav'
import { Bar, card, CardHead, Empty, isNeg, isZero, Loading, money, sign } from './ui'

/** Are we getting where we planned? The goals nearest their date. */
export function GoalsCard({ goals, accounts, today, loading }: { goals?: Goal[]; accounts?: Account[]; today: string; loading: boolean }) {
  const items = goalOrder((goals ?? []).map((goal) => ({ goal, progress: goalProgress(goal, accounts ?? [], today) })), 3)
  return (
    <section className={card} aria-label="Goals">
      <CardHead title="Goals" link="Plan" tab="plan" />
      {loading ? <Loading /> : items.length === 0 ? <Empty>No goals yet. Add one under Plan, like a house or school fees.</Empty> : (
        <ul className="mt-2 space-y-3 text-sm">
          {items.map(({ goal, progress }) => (
            <li key={goal.id}>
              <div className="flex items-baseline justify-between gap-2">
                <span className="truncate font-medium">{goal.name}</span>
                <span className={progress.reached ? 'text-gain' : 'text-slate-600'}>{progress.reached ? 'Reached' : `${progress.percent}%`}</span>
              </div>
              <Bar percent={progress.percent} tone={progress.reached ? 'bg-gain' : 'bg-emerald-600'} />
              <p className="mt-1 text-xs text-slate-500">
                {money(progress.saved ?? '0', goal.currency)} of {money(goal.target_amount, goal.currency)}
                {!progress.reached && goal.target_date && ` · by ${goal.target_date}`}
                {!progress.reached && progress.perMonth && ` · ${money(progress.perMonth, goal.currency)} a month`}
              </p>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

/** Is debt going down? Total owed, the change since the month began, and active loans. */
export function DebtsCard({ points, monthStart, currency, loans, loading }: {
  points: Point[]; monthStart: string; currency: string | null; loans?: LoanSummary[]; loading: boolean
}) {
  const d = debtChange(points, monthStart)
  const active = (loans ?? []).filter((l) => l.active)
  return (
    <section className={card} aria-label="Debts">
      <CardHead title="What you owe" link="Loans" tab="loans" />
      {loading ? <Loading /> : isZero(d.owed) && active.length === 0 ? <Empty>No debts recorded. Well done.</Empty> : (
        <>
          <p className="mt-2 text-2xl font-semibold">{money(d.owed, currency)}</p>
          {!isZero(d.paidDown) && (
            <p className={`text-sm ${isNeg(d.paidDown) ? 'text-rose-600' : 'text-gain'}`}>
              {isNeg(d.paidDown) ? `▲ ${money(sign(d.paidDown), currency)} more than at the start of the month` : `▼ Paid down ${money(d.paidDown, currency)} this month`}
            </p>
          )}
          {active.length > 0 && (
            <ul className="mt-3 divide-y divide-slate-100 text-sm">
              {active.map((l) => (
                <li key={l.id} className="flex items-baseline justify-between gap-2 py-1.5">
                  <span className="min-w-0">
                    <span className="block truncate">{l.name}</span>
                    {l.next_due && <span className="text-xs text-slate-500">next {money(l.emi, l.currency)} on {l.next_due}</span>}
                  </span>
                  <span className="font-mono">{money(l.outstanding, l.currency)}</span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  )
}

/** Where the money is: the latest value of each project. */
export function ProjectsCard({ report, currency }: { report?: ReportData; currency: string | null }) {
  const rows = projectValues(report)
  if (rows.length < 2) return null
  const max = Math.max(...rows.map((r) => Math.abs(Number(r.value))), 1)
  return (
    <section className={card} aria-label="By project">
      <CardHead title="Where the money is" link="Projects" tab="projects" />
      <ul className="mt-2 space-y-2.5 text-sm">
        {rows.map((r) => (
          <li key={r.key}>
            <div className="flex justify-between gap-2"><span className="truncate">{r.label}</span><span className={`font-mono ${isNeg(r.value) ? 'text-rose-600' : ''}`}>{money(r.value, currency)}</span></div>
            <Bar percent={(Math.abs(Number(r.value)) / max) * 100} tone={isNeg(r.value) ? 'bg-rose-500' : 'bg-emerald-600'} />
          </li>
        ))}
      </ul>
    </section>
  )
}

/** The latest entries, without amounts (amounts can have parts some people may not see). */
export function RecentCard({ items, projects, loading }: { items?: Transaction[]; projects?: Project[]; loading: boolean }) {
  const name = new Map((projects ?? []).map((p) => [p.id, p.name]))
  return (
    <section className={card} aria-label="Recent entries">
      <CardHead title="Recent entries" link="Transactions" tab="transactions" />
      {loading ? <Loading /> : !items?.length ? <Empty>No entries yet.</Empty> : (
        <ul className="mt-2 divide-y divide-slate-100 text-sm">
          {items.map((t) => (
            <li key={t.id}>
              <button type="button" onClick={() => goToTab('transactions')} className="flex w-full items-center justify-between gap-3 py-2 text-left hover:bg-slate-50">
                <span className="min-w-0">
                  <span className="block truncate font-medium">{t.description || t.payee_name || 'Entry'}</span>
                  <span className="text-xs text-slate-500">{t.date}{name.get(t.project_id) ? ` · ${name.get(t.project_id)}` : ''}</span>
                </span>
                {t.status !== 'posted' && <span className="rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-600">{t.status}</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
