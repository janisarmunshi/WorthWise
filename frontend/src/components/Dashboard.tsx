import { lazy, Suspense, useState } from 'react'
import { InviteCard } from '@/components/InviteCard'
// the two chart cards bring in the charting library, so they load after the page itself
const NetWorthHero = lazy(() => import('@/components/dashboard/NetWorthHero').then((m) => ({ default: m.NetWorthHero })))
// loaded only when someone confirms a deposit's interest or maturity from the list
const ConfirmFromList = lazy(() => import('@/components/Deposits').then((m) => ({ default: m.ConfirmFromList })))
const MonthCard = lazy(() => import('@/components/dashboard/MonthCard').then((m) => ({ default: m.MonthCard })))
const ChartLoading = ({ label }: { label: string }) => (
  <section className="bg-white rounded-xl border border-slate-200 p-4" aria-label={label}><p className="text-sm text-slate-400">Loading…</p></section>
)
import { BudgetRing } from '@/components/dashboard/BudgetRing'
import { DueSoonCard } from '@/components/dashboard/DueSoonCard'
import { DebtsCard, GoalsCard, ProjectsCard, RecentCard } from '@/components/dashboard/SmallCards'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { recordAccess } from '@/lib/permissions'
import { errorText } from '@/lib/errors'
import { useOrgKey, useSession } from '@/lib/store'
import { useOnboarding } from '@/lib/onboarding'
import { wwApi, type ReportData } from '@/lib/api'
import { formatMoney } from '@/lib/money'
import { localToday } from '@/lib/dates'
import { goToTab } from '@/lib/nav'
import { depositUpcoming } from '@/lib/deposits'
import { cashAccounts, cell, comingUp, draftsToEnter, loanUpcoming, rangeStart, upcoming, type Range } from '@/lib/dashboard'
import { cardDues } from '@/lib/accountDetails'

const card = 'bg-white rounded-xl border border-slate-200 p-4'
const more = 'text-xs text-emerald-700 hover:text-emerald-900'


function Missing({ report }: { report?: ReportData }) {
  if (!report || report.complete || !report.missing_rates.length) return null
  const pairs = [...new Set(report.missing_rates.map((m) => `${m.from_currency}→${m.to_currency}`))]
  return (
    <p className="text-xs text-amber-700 mt-1" role="status">
      Some amounts could not be converted. Add an exchange rate for {pairs.join(', ')}.
    </p>
  )
}

/** The first day of the month five months before this one: six months of bars including this one. */
function sixMonthsBack(today: string): string {
  const [y, m] = today.split('-').map(Number)
  const t = y * 12 + (m - 1) - 5
  return `${Math.floor(t / 12)}-${String((t % 12) + 1).padStart(2, '0')}-01`
}

export function Dashboard() {
  const k = useOrgKey()
  const today = localToday()
  const qc = useQueryClient()
  const { canRecord } = recordAccess(useSession((s) => s.permissions))
  const [confirming, setConfirming] = useState<{ holdingId: string; eventId: string } | null>(null)
  const [confirmError, setConfirmError] = useState<string | null>(null)
  const monthStart = `${today.slice(0, 8)}01`
  const period = today.slice(0, 7)
  const range = { date_from: monthStart, date_to: today, currency_view: 'mine', columns: 'total' }

  const role = useSession((s) => s.orgRole)
  const productAdmin = useSession((s) => s.productAdmin)
  const viewing = useSession((s) => s.viewingAs)
  // a nominee sees every project only when named for all of them; otherwise like a limited member
  const nominations = useQuery({ queryKey: ['nominations', 'banner'], queryFn: wwApi.myNominations, enabled: !!viewing })
  const nomination = viewing ? nominations.data?.find((n) => n.org_id === viewing.orgId) : undefined
  const nomineeLoading = !!viewing && nominations.isLoading
  const seesAllProjects = role === 'owner' || role === 'admin' || productAdmin
    || (!!viewing && nomination?.all_projects === true)
  const worth = useQuery({ queryKey: k('dash', 'net-worth', today), queryFn: () => wwApi.getReport('net-worth', range), enabled: seesAllProjects })
  const [chartRange, setChartRange] = useState<Range>('1Y')
  const trendFrom = rangeStart(today, chartRange)
  const trend = useQuery({
    queryKey: k('dash', 'net-worth-trend', today, chartRange),
    queryFn: () => wwApi.getReport('net-worth', { date_from: trendFrom, date_to: today, currency_view: 'mine', columns: 'project' }),
    enabled: seesAllProjects,
    placeholderData: (prev) => prev,
  })
  const sixFrom = sixMonthsBack(today)
  const pl = useQuery({
    queryKey: k('dash', 'profit-loss-6m', today),
    queryFn: () => wwApi.getReport('profit-loss', { date_from: sixFrom, date_to: today, currency_view: 'mine', columns: 'month' }),
  })
  const goals = useQuery({ queryKey: k('goals'), queryFn: wwApi.listGoals })
  const recent = useQuery({ queryKey: k('dash', 'recent'), queryFn: () => wwApi.searchTransactions({ limit: 5, offset: 0 }) })
  const accounts = useQuery({ queryKey: k('accounts'), queryFn: wwApi.listAccounts })
  const recurring = useQuery({ queryKey: k('recurring'), queryFn: wwApi.listRecurring })
  const budgets = useQuery({ queryKey: k('budgets'), queryFn: wwApi.listBudgets })
  // each project's planned spending, for projects with no spending limit this month (refused unless every project is visible)
  const orgPlan = useQuery({ queryKey: k('plan-org', period), queryFn: () => wwApi.getOrgPlan(period), retry: false })
  const planned = (orgPlan.data?.projects ?? []).flatMap((p) => (p.spending?.projected != null
    ? [{ project_id: p.project_id, currency: orgPlan.data!.currency, planned_spending: p.spending.projected, spent: p.spending.actual }]
    : []))
  const projects = useQuery({ queryKey: k('projects'), queryFn: wwApi.listProjects })
  const loans = useQuery({ queryKey: k('loans'), queryFn: wwApi.listLoans })
  const deposits = useQuery({ queryKey: k('deposits', 'upcoming'), queryFn: () => wwApi.depositUpcoming(30) })
  const orgId = useSession((s) => s.orgId)
  const isOwner = useSession((s) => s.orgRole) === 'owner'
  const startGuide = useOnboarding((s) => s.set)

  const change = cell(worth.data, 'net_worth', 'total:change')
  const cur = trend.data?.currency ?? worth.data?.currency ?? pl.data?.currency ?? null
  const totalPoints = (trend.data?.series?.find((s) => s.key === 'total') ?? trend.data?.series?.[0])?.points ?? []

  const cash = accounts.data ? cashAccounts(accounts.data) : []
  const coming = comingUp([...(recurring.data ? upcoming(recurring.data, today, 30, 20) : []), ...(loans.data ? loanUpcoming(loans.data, today) : []), ...(deposits.data ? depositUpcoming(deposits.data) : [])])
  const draftsDue = draftsToEnter(coming)
  const cards = accounts.data ? cardDues(accounts.data, today) : []

  return (
    <div className="space-y-4">
      <h2 className="font-semibold text-lg">Dashboard</h2>
      <InviteCard />

      {isOwner && orgId && projects.isSuccess && projects.data.length === 0 && (
        <section className={`${card} flex flex-wrap items-center justify-between gap-2`} aria-label="Set-up guide">
          <p className="text-sm">New here? The set-up guide takes a few minutes: currency, first project, bank accounts and people.</p>
          <button type="button" className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white text-sm rounded-lg" onClick={() => startGuide(orgId, 'open')}>Start the set-up guide</button>
        </section>
      )}

      {nomineeLoading ? <section className={card}><p className="text-sm text-slate-400">Loading…</p></section> : seesAllProjects ? (
        <Suspense fallback={<ChartLoading label="Net worth" />}>
          <NetWorthHero series={trend.data} monthChange={change} currency={cur} range={chartRange} onRange={setChartRange} loading={trend.isLoading} />
        </Suspense>
      ) : (
        <section className={card} aria-label="Net worth">
          <h3 className="text-sm font-medium text-slate-600">Net worth</h3>
          <p className="text-sm text-slate-500 mt-2">Net worth adds up every project, so it is shown only to people who can see all of them.</p>
        </section>
      )}
      <Missing report={trend.data} />

      <div className="grid gap-4 md:grid-cols-2">
        <Suspense fallback={<ChartLoading label="This month" />}>
          <MonthCard report={pl.data} loading={pl.isLoading} />
        </Suspense>
        <BudgetRing budgets={budgets.data} plans={planned} period={period} currency={cur} today={today} loading={budgets.isLoading} />
      </div>
      <Missing report={pl.data} />

      <div className="grid gap-4 md:grid-cols-2">
        <GoalsCard goals={goals.data} accounts={accounts.data} today={today} loading={goals.isLoading || accounts.isLoading} />
        {seesAllProjects
          ? <DebtsCard points={totalPoints} monthStart={monthStart} currency={cur} loans={loans.data} loading={trend.isLoading} />
          : <RecentCard items={recent.data?.items} projects={projects.data} loading={recent.isLoading} />}
      </div>

      {seesAllProjects && <ProjectsCard report={trend.data} currency={cur} />}

      <div className="grid gap-4 md:grid-cols-2">
        <section className={card} aria-label="Cash and bank">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-medium text-slate-600">Cash and bank</h3>
            <button type="button" className={more} onClick={() => goToTab('accounts')}>Accounts</button>
          </div>
          {accounts.isLoading ? <p className="text-sm text-slate-400 mt-2">Loading…</p> : cash.length === 0 ? (
            <p className="text-sm text-slate-500 mt-2">No cash or bank accounts yet. Add one under Accounts.</p>
          ) : (
            <ul className="mt-2 divide-y divide-slate-100 text-sm">
              {cash.map((a) => (
                <li key={a.id} className="flex items-center justify-between py-1.5">
                  <span className="truncate">{a.name}</span>
                  <span className="font-mono">{a.current_balance === null ? 'mixed' : formatMoney(a.current_balance, a.balance_currency)}</span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className={`${card} min-w-0`} aria-label="Coming up">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-medium text-slate-600">Coming up in 30 days</h3>
            <button type="button" className={more} onClick={() => goToTab('recurring')}>Recurring</button>
          </div>
          {recurring.isLoading ? <p className="text-sm text-slate-400 mt-2">Loading…</p> : coming.length === 0 ? (
            <p className="text-sm text-slate-500 mt-2">Nothing scheduled. Set up salary, rent or bills under Recurring.</p>
          ) : (
            <ul className="mt-2 divide-y divide-slate-100 text-sm">
              {coming.map((u, i) => (
                <li key={`${u.id}-${u.date}-${i}`} className="flex items-center justify-between gap-2 py-1.5">
                  <span className="truncate">
                    <span className={`text-xs mr-2 ${u.overdue ? 'text-rose-600 font-medium' : 'text-slate-500'}`}>{u.date}</span>
                    {u.name}
                    {u.mode === 'draft' && <span className="ml-1 text-xs text-slate-500">(you check it)</span>}
                    {u.error && <span className="block text-xs text-rose-600 whitespace-normal" role="alert">{u.error}</span>}
                  </span>
                  <span className="flex items-center gap-2 shrink-0">
                    <span className="font-mono whitespace-nowrap">{u.amount ? `${u.estimate ? '≈ ' : ''}${formatMoney(u.amount, u.currency)}` : '—'}</span>
                    {u.confirm && canRecord && !viewing && u.date <= today && (
                      <button type="button" className="text-xs text-emerald-700 hover:text-emerald-900 min-h-[32px] px-1" onClick={() => { setConfirmError(null); setConfirming(u.confirm!) }}>Confirm</button>
                    )}
                  </span>
                </li>
              ))}
            </ul>
          )}
          {draftsDue > 0 && <p className="text-xs text-slate-500 mt-1">{draftsDue} of these will wait as drafts for you to enter the amount.</p>}
          {confirmError && <p className="text-xs text-rose-600 mt-1" role="alert">{confirmError}</p>}
          {confirming && (
            <Suspense fallback={null}>
              <ConfirmFromList {...confirming} onClose={() => setConfirming(null)}
                onDone={() => { for (const key of ['deposits', 'holding', 'holdings', 'accounts', 'transactions', 'portfolio']) void qc.invalidateQueries({ queryKey: k(key) }) }}
                onError={(e) => setConfirmError(errorText(e, 'That did not work.'))} />
            </Suspense>
          )}
        </section>
      </div>

      {!viewing && <DueSoonCard today={today} />}

      {cards.length > 0 && (
        <section className={card} aria-label="Credit cards">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-medium text-slate-600">Credit card payments</h3>
            <button type="button" className={more} onClick={() => goToTab('accounts')}>Accounts</button>
          </div>
          <ul className="mt-2 divide-y divide-slate-100 text-sm">
            {cards.map((c) => (
              <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 py-1.5">
                <span><span className="text-xs mr-2 text-slate-500">due {c.date}</span>{c.name}</span>
                <span className="font-mono">
                  {formatMoney(c.owed ?? '0', c.currency)}
                  {c.minimum && <span className="ml-2 text-xs text-slate-500">min about {formatMoney(c.minimum, c.currency)}</span>}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {seesAllProjects && <RecentCard items={recent.data?.items} projects={projects.data} loading={recent.isLoading} />}
    </div>
  )
}
