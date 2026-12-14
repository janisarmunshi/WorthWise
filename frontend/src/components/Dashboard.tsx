import { InviteCard } from '@/components/InviteCard'
import { useQuery } from '@tanstack/react-query'
import { useOrgKey, useSession } from '@/lib/store'
import { useOnboarding } from '@/lib/onboarding'
import { wwApi, type ReportData } from '@/lib/api'
import { formatMoney } from '@/lib/money'
import { localToday } from '@/lib/dates'
import { goToTab } from '@/lib/nav'
import { budgetFlags, cashAccounts, cell, loanUpcoming, upcoming } from '@/lib/dashboard'
import { cardDues } from '@/lib/accountDetails'

const card = 'bg-white rounded-xl border border-slate-200 p-4'
const more = 'text-xs text-emerald-700 hover:text-emerald-900'

const money = (v: string | null, currency: string | null) => (v === null ? '—' : formatMoney(v, currency))

function Missing({ report }: { report?: ReportData }) {
  if (!report || report.complete || !report.missing_rates.length) return null
  const pairs = [...new Set(report.missing_rates.map((m) => `${m.from_currency}→${m.to_currency}`))]
  return (
    <p className="text-xs text-amber-700 mt-1" role="status">
      Some amounts could not be converted. Add an exchange rate for {pairs.join(', ')}.
    </p>
  )
}

export function Dashboard() {
  const k = useOrgKey()
  const today = localToday()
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
  const pl = useQuery({ queryKey: k('dash', 'profit-loss', today), queryFn: () => wwApi.getReport('profit-loss', range) })
  const accounts = useQuery({ queryKey: k('accounts'), queryFn: wwApi.listAccounts })
  const recurring = useQuery({ queryKey: k('recurring'), queryFn: wwApi.listRecurring })
  const budgets = useQuery({ queryKey: k('budgets'), queryFn: wwApi.listBudgets })
  const projects = useQuery({ queryKey: k('projects'), queryFn: wwApi.listProjects })
  const loans = useQuery({ queryKey: k('loans'), queryFn: wwApi.listLoans })
  const orgId = useSession((s) => s.orgId)
  const isOwner = useSession((s) => s.orgRole) === 'owner'
  const startGuide = useOnboarding((s) => s.set)

  const nw = cell(worth.data, 'net_worth', 'total:end')
  const change = cell(worth.data, 'net_worth', 'total:change')
  const income = cell(pl.data, 'total:income', 'total')
  const spent = cell(pl.data, 'total:expense', 'total')
  const net = cell(pl.data, 'net', 'total')
  const cur = worth.data?.currency ?? pl.data?.currency ?? null

  const cash = accounts.data ? cashAccounts(accounts.data) : []
  const coming = [...(recurring.data ? upcoming(recurring.data, today, 30, 20) : []), ...(loans.data ? loanUpcoming(loans.data, today) : [])]
    .sort((a, b) => a.date.localeCompare(b.date) || a.name.localeCompare(b.name))
    .slice(0, 8)
  const flags = budgets.data ? budgetFlags(budgets.data, period) : []
  const draftsDue = coming.filter((u) => u.mode === 'draft').length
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

      <div className="grid gap-4 md:grid-cols-2">
        <section className={card} aria-label="Net worth">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-medium text-slate-600">Net worth</h3>
            <button type="button" className={more} onClick={() => goToTab('reports')}>Reports</button>
          </div>
          {nomineeLoading ? <p className="text-sm text-slate-400 mt-2">Loading…</p> : !seesAllProjects ? (
            <p className="text-sm text-slate-500 mt-2">Net worth adds up every project, so it is shown only to people who can see all of them.</p>
          ) : worth.isLoading ? <p className="text-sm text-slate-400 mt-2">Loading…</p> : worth.isError ? (
            <p className="text-sm text-slate-500 mt-2">Not available to you.</p>
          ) : (
            <>
              <p className="text-3xl font-semibold mt-1">{money(nw, cur)}</p>
              {change !== null && (
                <p className={`text-sm mt-1 ${Number(change) >= 0 ? 'text-emerald-700' : 'text-rose-600'}`}>
                  {Number(change) >= 0 ? '▲' : '▼'} {money(change.replace(/^-/, ''), cur)} this month
                </p>
              )}
              <Missing report={worth.data} />
            </>
          )}
        </section>

        <section className={card} aria-label="This month">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-medium text-slate-600">This month</h3>
            <button type="button" className={more} onClick={() => goToTab('reports')}>Income &amp; expenses</button>
          </div>
          {pl.isLoading ? <p className="text-sm text-slate-400 mt-2">Loading…</p> : pl.isError ? (
            <p className="text-sm text-slate-500 mt-2">Not available to you.</p>
          ) : (
            <>
              <dl className="mt-2 grid grid-cols-3 gap-2 text-sm">
                <div><dt className="text-xs text-slate-500">Income</dt><dd className="font-medium text-emerald-700">{money(income, cur)}</dd></div>
                <div><dt className="text-xs text-slate-500">Spending</dt><dd className="font-medium text-rose-600">{money(spent, cur)}</dd></div>
                <div><dt className="text-xs text-slate-500">Left over</dt><dd className="font-medium">{money(net, cur)}</dd></div>
              </dl>
              <Missing report={pl.data} />
            </>
          )}
        </section>
      </div>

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

        <section className={card} aria-label="Coming up">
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
                    {u.mode === 'draft' && <span className="ml-1 text-[11px] text-slate-500">(you check it)</span>}
                  </span>
                  <span className="font-mono">{u.amount ? formatMoney(u.amount, u.currency) : '—'}</span>
                </li>
              ))}
            </ul>
          )}
          {draftsDue > 0 && <p className="text-xs text-slate-500 mt-1">{draftsDue} of these will wait as drafts for you to enter the amount.</p>}
        </section>
      </div>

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

      <section className={card} aria-label="Budgets">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-medium text-slate-600">Budgets this month</h3>
          <button type="button" className={more} onClick={() => goToTab('budgets')}>Budgets</button>
        </div>
        {budgets.isLoading ? <p className="text-sm text-slate-400 mt-2">Loading…</p> : flags.length === 0 ? (
          <p className="text-sm text-slate-500 mt-2">
            {(budgets.data ?? []).some((b) => b.period === period) ? 'All budgets are within their limits.' : 'No budgets set for this month.'}
          </p>
        ) : (
          <ul className="mt-2 space-y-2 text-sm">
            {flags.map((f) => (
              <li key={f.id}>
                <div className="flex items-center justify-between">
                  <span>{f.name}</span>
                  <span className={f.over ? 'text-rose-600 font-medium' : 'text-amber-700'}>
                    {formatMoney(f.spent, f.currency)} of {formatMoney(f.limit, f.currency)} ({f.percent}%)
                  </span>
                </div>
                <div className="h-1.5 rounded bg-slate-100 mt-1" aria-hidden="true">
                  <div className={`h-1.5 rounded ${f.over ? 'bg-rose-500' : 'bg-amber-400'}`} style={{ width: `${Math.min(100, f.percent)}%` }} />
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}
