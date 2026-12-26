import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useOrgKey, useSession } from '@/lib/store'
import { wwApi, type Account, type MissingRate, type OrgPlanView, type PlanRow, type PlanView } from '@/lib/api'
import { localToday } from '@/lib/dates'
import { formatMoney, plainDecimal } from '@/lib/money'
import { isEditable, limitLeft, overPlan, shiftPeriod, standing, type Standing } from '@/lib/budgetPlan'
import { InfoButton } from '@/components/InfoButton'

const ORG = '__organization'
const SOURCE: Record<PlanRow['source'], string> = { yours: 'Yours', recurring: 'Recurring', average: 'Average', none: '' }

const money = (v: string | null | undefined, currency: string) => (v == null ? '—' : formatMoney(plainDecimal(v), currency))
const monthLabel = (period: string) => {
  const [y, m] = period.split('-').map(Number)
  return new Date(y, m - 1, 1).toLocaleDateString(undefined, { month: 'long', year: 'numeric' })
}
const ratesNote = (rates: MissingRate[]) => rates.map((m) => `${m.from_currency} to ${m.to_currency} from ${m.on_date}`).join('; ')

/** The Budget screen: each month's plan by category for a project, or every project added up for the organization. */
export function Budgets() {
  const k = useOrgKey()
  const { permissions } = useSession()
  const canManage = permissions.includes('budget.manage')
  const today = localToday()
  const [period, setPeriod] = useState(today.slice(0, 7))
  const [scope, setScope] = useState('')

  const projects = useQuery({ queryKey: k('projects'), queryFn: wwApi.listProjects })
  const accounts = useQuery({ queryKey: k('accounts'), queryFn: wwApi.listAccounts })
  // offered only when the server answers: people limited to some projects get a refusal
  const org = useQuery({ queryKey: k('plan-org', period), queryFn: () => wwApi.getOrgPlan(period), retry: false, placeholderData: (prev) => prev })

  const projectList = useMemo(() => (projects.data ?? []).filter((p) => !p.is_archived), [projects.data])
  const orgAllowed = org.data !== undefined
  const current = scope === ORG && orgAllowed ? ORG : (projectList.find((p) => p.id === scope)?.id ?? projectList[0]?.id ?? '')
  const names = useMemo(() => new Map((accounts.data ?? []).map((a) => [a.id, a])), [accounts.data])

  return (
    <div className="space-y-4">
      <section className="rounded-xl border border-slate-200 bg-white p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="flex items-center gap-2 text-lg font-semibold">Budget <InfoButton id="budgets.screen" /></h2>
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Budget for"
              value={current}
              onChange={(e) => setScope(e.target.value)}
              className="rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
            >
              {projectList.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              {orgAllowed && <option value={ORG}>Whole organization</option>}
            </select>
            {orgAllowed && <InfoButton id="budget.organization" />}
            <div className="flex items-center gap-1">
              <button type="button" aria-label="Previous month" onClick={() => setPeriod(shiftPeriod(period, -1))} className="rounded-lg px-2 py-1 text-slate-600 hover:bg-slate-100">‹</button>
              <span className="min-w-[9rem] text-center text-sm font-medium">{monthLabel(period)}</span>
              <button type="button" aria-label="Next month" onClick={() => setPeriod(shiftPeriod(period, 1))} className="rounded-lg px-2 py-1 text-slate-600 hover:bg-slate-100">›</button>
            </div>
          </div>
        </div>
      </section>

      {current === ORG && org.data
        ? <OrganizationPlan data={org.data} period={period} today={today} canManage={canManage} names={names} />
        : current
          ? <ProjectPlan projectId={current} period={period} today={today} canManage={canManage} names={names} accounts={accounts.data ?? []} />
          : projects.isSuccess && <p className="text-sm text-slate-500">Create a project first; its budget appears here.</p>}
    </div>
  )
}

function stateNote(plan: Pick<PlanView, 'state' | 'planning_since'>): string | null {
  if (plan.state === 'estimate') return 'Estimate until the month starts. The plan is saved on the first day of the month.'
  if (plan.state === 'actual_only') {
    return plan.planning_since
      ? `Planning started in ${monthLabel(plan.planning_since)}; earlier months show actual only.`
      : 'This month has no saved plan; it shows actual only.'
  }
  return null
}

function ProjectPlan({ projectId, period, today, canManage, names, accounts, readOnly = false }: {
  projectId: string; period: string; today: string; canManage: boolean; names: Map<string, Account>; accounts: Account[]; readOnly?: boolean
}) {
  const k = useOrgKey()
  const plan = useQuery({ queryKey: k('plan', projectId, period), queryFn: () => wwApi.getPlan(projectId, period) })
  const canEdit = canManage && !readOnly && isEditable(period, today)
  if (plan.isError) return <p className="text-sm text-rose-700">This plan could not be loaded.</p>
  if (!plan.data) return <p className="text-sm text-slate-500">Loading…</p>
  const p = plan.data
  const note = stateNote(p)
  const income = p.rows.filter((r) => r.kind === 'income')
  const spending = p.rows.filter((r) => r.kind === 'expense')
  const used = new Set(p.rows.map((r) => r.account_id))
  return (
    <div className="space-y-4">
      {note && <p className="rounded-lg bg-slate-50 px-3 py-2 text-sm text-slate-600">{note}</p>}
      {p.missing_rates.length > 0 && (
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800">Add exchange rates to count every entry: {ratesNote(p.missing_rates)}</p>
      )}
      {!readOnly && (
        <SpendingLimit
          projectId={projectId} period={period} currency={p.currency} canEdit={canEdit}
          limit={p.limit} planned={p.totals.spending.projected}
        />
      )}
      <PlanTable title="Income" rows={income} total={p.totals.income} plan={p} canEdit={canEdit} names={names} />
      <PlanTable title="Spending" rows={spending} total={p.totals.spending} plan={p} canEdit={canEdit} names={names} />
      {canEdit && <AddCategory projectId={projectId} period={period} accounts={accounts.filter((a) => !used.has(a.id))} />}
    </div>
  )
}

function useInvalidatePlans() {
  const qc = useQueryClient()
  const k = useOrgKey()
  return () => {
    qc.invalidateQueries({ queryKey: k('plan') })
    qc.invalidateQueries({ queryKey: k('plan-org') })
    qc.invalidateQueries({ queryKey: k('budgets') })
  }
}

function inWords(s: Standing | null, currency: string): string {
  if (!s) return '—'
  return s.word === 'on plan' ? 'on plan' : `${money(s.amount, currency)} ${s.word}`
}

function PlanTable({ title, rows, total, plan, canEdit, names }: {
  title: string; rows: PlanRow[]; total: PlanView['totals']['income']; plan: PlanView; canEdit: boolean; names: Map<string, Account>
}) {
  const ended = !isEditable(plan.period, localToday())
  return (
    <section className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
      <table className="w-full text-sm">
        <caption className="px-4 pt-3 text-left font-semibold">{title}</caption>
        <thead>
          <tr className="border-b border-slate-200 text-left text-xs text-slate-500">
            <th className="px-4 py-2 font-medium">Category</th>
            <th className="px-4 py-2 text-right font-medium"><span className="inline-flex items-center gap-1">Projected <InfoButton id="budget.projected" /></span></th>
            <th className="px-4 py-2 font-medium"><span className="inline-flex items-center gap-1">From <InfoButton id="budget.source" /></span></th>
            <th className="px-4 py-2 text-right font-medium"><span className="inline-flex items-center gap-1">Actual <InfoButton id="budget.actual" /></span></th>
            <th className="px-4 py-2 text-right font-medium"><span className="inline-flex items-center gap-1">Against plan <InfoButton id="budget.difference" /></span></th>
            {canEdit && <th className="px-4 py-2" />}
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 && (
            <tr><td colSpan={canEdit ? 6 : 5} className="px-4 py-3 text-slate-500">Nothing planned or recorded this month.</td></tr>
          )}
          {rows.map((r) => <PlanRowView key={r.account_id} row={r} plan={plan} canEdit={canEdit} name={names.get(r.account_id)?.name} />)}
        </tbody>
        <tfoot>
          <tr className="border-t border-slate-200 font-semibold">
            <td className="px-4 py-2">Total</td>
            <td className="px-4 py-2 text-right">{money(total.projected, plan.currency)}</td>
            <td />
            <td className="px-4 py-2 text-right">{money(total.actual, plan.currency)}</td>
            <td className="px-4 py-2 text-right">{inWords(standing(title === 'Income' ? 'income' : 'expense', total.difference, ended), plan.currency)}</td>
            {canEdit && <td />}
          </tr>
        </tfoot>
      </table>
    </section>
  )
}

function PlanRowView({ row, plan, canEdit, name }: { row: PlanRow; plan: PlanView; canEdit: boolean; name: string | undefined }) {
  const label = name ?? 'Category not shown'
  const [editing, setEditing] = useState(false)
  const [value, setValue] = useState('')
  const [thisMonthOnly, setThisMonthOnly] = useState(false)
  const invalidate = useInvalidatePlans()
  const save = useMutation({
    mutationFn: () => wwApi.setPlanFigure(plan.project_id, row.account_id, { period: plan.period, amount: Number(value), this_month_only: thisMonthOnly }),
    onSuccess: () => { setEditing(false); invalidate() },
  })
  const reset = useMutation({
    mutationFn: () => wwApi.resetToSuggestion(plan.project_id, row.account_id, plan.period),
    onSuccess: () => { setEditing(false); invalidate() },
  })
  const over = overPlan(row)
  const valid = value.trim() !== '' && Number.isFinite(Number(value)) && Number(value) >= 0
  return (
    <tr className={`border-b border-slate-100 ${over ? 'bg-rose-50' : ''}`}>
      <td className="px-4 py-2">{label}{row.archived && <span className="ml-1 text-xs text-slate-500">(archived)</span>}</td>
      <td className="px-4 py-2 text-right">
        {editing ? (
          <div className="flex flex-col items-end gap-1">
            <input
              aria-label={`Projected for ${label}`}
              inputMode="decimal"
              value={value}
              onChange={(e) => setValue(e.target.value)}
              className="w-28 rounded-lg border border-slate-300 px-2 py-1 text-right"
            />
            <label className="flex items-center gap-1 text-xs text-slate-600">
              <input type="checkbox" aria-label="This month only" checked={thisMonthOnly} onChange={(e) => setThisMonthOnly(e.target.checked)} />
              This month only <InfoButton id="budget.thisMonthOnly" />
            </label>
            {save.isError && <span className="text-xs text-rose-700">Not saved. Check the figure and try again.</span>}
          </div>
        ) : (
          <>
            <div>{money(row.projected, plan.currency)}</div>
            {row.edited && row.original != null && row.original !== row.projected && (
              <div className="text-xs text-slate-500">originally {money(row.original, plan.currency)}</div>
            )}
          </>
        )}
      </td>
      <td className="px-4 py-2 text-xs text-slate-500">{SOURCE[row.source]}</td>
      <td className="px-4 py-2 text-right">{money(row.actual, plan.currency)}</td>
      <td className={`px-4 py-2 text-right ${over ? 'font-medium text-rose-700' : ''}`}>{inWords(standing(row.kind, row.difference, !isEditable(plan.period, localToday())), plan.currency)}</td>
      {canEdit && (
        <td className="whitespace-nowrap px-4 py-2 text-right">
          {editing ? (
            <span className="inline-flex gap-1">
              <button type="button" disabled={!valid || save.isPending} onClick={() => save.mutate()} className="rounded-lg bg-emerald-600 px-2 py-1 text-xs text-white disabled:opacity-50">Save</button>
              {row.source === 'yours' && (
                <button type="button" disabled={reset.isPending} onClick={() => reset.mutate()} className="rounded-lg px-2 py-1 text-xs text-emerald-700 hover:bg-emerald-50">Use suggestion</button>
              )}
              <button type="button" onClick={() => setEditing(false)} className="rounded-lg px-2 py-1 text-xs text-slate-600 hover:bg-slate-100">Cancel</button>
            </span>
          ) : (
            <button
              type="button"
              aria-label={`Change ${label}`}
              onClick={() => { setValue(row.projected ?? ''); setThisMonthOnly(false); setEditing(true) }}
              className="rounded-lg px-2 py-1 text-xs text-emerald-700 hover:bg-emerald-50"
            >
              Change
            </button>
          )}
        </td>
      )}
    </tr>
  )
}

function AddCategory({ projectId, period, accounts }: { projectId: string; period: string; accounts: Account[] }) {
  const [open, setOpen] = useState(false)
  const [accountId, setAccountId] = useState('')
  const [value, setValue] = useState('')
  const invalidate = useInvalidatePlans()
  const choices = accounts.filter((a) => a.is_active && !a.is_heading && (a.type === 'expense' || a.type === 'income'))
  const add = useMutation({
    mutationFn: () => wwApi.setPlanFigure(projectId, accountId, { period, amount: Number(value), this_month_only: false }),
    onSuccess: () => { setOpen(false); setAccountId(''); setValue(''); invalidate() },
  })
  if (choices.length === 0) return null
  if (!open) {
    return <button type="button" onClick={() => setOpen(true)} className="rounded-lg px-3 py-1.5 text-sm text-emerald-700 hover:bg-emerald-50">Add a category</button>
  }
  const valid = accountId !== '' && value.trim() !== '' && Number(value) >= 0
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-200 bg-white p-3 text-sm">
      <select aria-label="Category to add" value={accountId} onChange={(e) => setAccountId(e.target.value)} className="rounded-lg border border-slate-300 px-2 py-1.5">
        <option value="">Choose a category</option>
        {choices.map((a) => <option key={a.id} value={a.id}>{a.name} ({a.type === 'income' ? 'income' : 'spending'})</option>)}
      </select>
      <input aria-label="Projected amount" inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} placeholder="Amount" className="w-28 rounded-lg border border-slate-300 px-2 py-1.5 text-right" />
      <button type="button" disabled={!valid || add.isPending} onClick={() => add.mutate()} className="rounded-lg bg-emerald-600 px-3 py-1.5 text-white disabled:opacity-50">Add</button>
      <button type="button" onClick={() => setOpen(false)} className="rounded-lg px-3 py-1.5 text-slate-600 hover:bg-slate-100">Cancel</button>
      {add.isError && <span className="text-xs text-rose-700">Not added. Try again.</span>}
    </div>
  )
}

function SpendingLimit({ projectId, period, currency, canEdit, limit, planned, name = 'Spending limit' }: {
  projectId: string | null; period: string; currency: string; canEdit: boolean
  limit: { budget_id: string; amount: string; carry_forward: boolean; spent: string | null } | null
  planned: string | null; name?: string
}) {
  const [editing, setEditing] = useState(false)
  const [value, setValue] = useState('')
  const invalidate = useInvalidatePlans()
  const done = () => { setEditing(false); invalidate() }
  const create = useMutation({
    mutationFn: () => wwApi.createBudget({ project_id: projectId, name, kind: projectId ? 'project' : 'household', period, limit_amount: Number(value), notes: null, carry_forward: true }),
    onSuccess: done,
  })
  const update = useMutation({ mutationFn: (body: { limit_amount?: number; carry_forward?: boolean }) => wwApi.updateBudget(limit!.budget_id, body), onSuccess: done })
  const remove = useMutation({ mutationFn: () => wwApi.deleteBudget(limit!.budget_id), onSuccess: done })
  const valid = value.trim() !== '' && Number(value) >= 0

  if (!limit && !canEdit) return null
  const editor = (
    <span className="inline-flex items-center gap-1">
      <input aria-label="Spending limit amount" inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} className="w-28 rounded-lg border border-slate-300 px-2 py-1 text-right text-sm" />
      <button type="button" disabled={!valid} onClick={() => (limit ? update.mutate({ limit_amount: Number(value) }) : create.mutate())} className="rounded-lg bg-emerald-600 px-2 py-1 text-xs text-white disabled:opacity-50">Save</button>
      <button type="button" onClick={() => setEditing(false)} className="rounded-lg px-2 py-1 text-xs text-slate-600 hover:bg-slate-100">Cancel</button>
    </span>
  )
  if (!limit) {
    return (
      <div className="flex flex-wrap items-center gap-2 text-sm">
        {editing ? editor : <button type="button" onClick={() => { setValue(''); setEditing(true) }} className="rounded-lg px-3 py-1.5 text-emerald-700 hover:bg-emerald-50">Set a spending limit</button>}
        <InfoButton id="budget.limit" />
      </div>
    )
  }
  const amount = Number(limit.amount)
  const spentPct = amount > 0 && limit.spent != null ? Math.min(100, (Number(limit.spent) / amount) * 100) : 0
  const plannedPct = amount > 0 && planned != null ? Math.min(100, (Number(planned) / amount) * 100) : 0
  const over = limit.spent != null && Number(limit.spent) > amount
  const left = limitLeft(limit.amount, limit.spent)
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="flex items-center gap-2">
          <span>{name} {money(limit.amount, currency)} · planned {money(planned, currency)} · spent {money(limit.spent, currency)}{left && <> · <strong className={left.word === 'over' ? 'text-rose-700' : ''}>{money(left.amount, currency)} {left.word}</strong></>}</span>
          <InfoButton id="budget.limit" />
        </p>
        {canEdit && !editing && (
          <span className="inline-flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-1 text-xs text-slate-600">
              <input type="checkbox" checked={limit.carry_forward} onChange={(e) => update.mutate({ carry_forward: e.target.checked })} />
              Carry forward
            </label>
            <button type="button" onClick={() => { setValue(limit.amount); setEditing(true) }} className="rounded-lg px-2 py-1 text-xs text-emerald-700 hover:bg-emerald-50">Edit</button>
            <button type="button" onClick={() => remove.mutate()} className="rounded-lg px-2 py-1 text-xs text-rose-700 hover:bg-rose-50">Remove</button>
          </span>
        )}
        {editing && editor}
      </div>
      <div className="relative mt-2 h-2 overflow-hidden rounded-full bg-slate-100" aria-hidden="true">
        <div className="absolute inset-y-0 left-0 bg-slate-300" style={{ width: `${plannedPct}%` }} />
        <div className={`absolute inset-y-0 left-0 ${over ? 'bg-rose-500' : 'bg-emerald-500'}`} style={{ width: `${spentPct}%` }} />
      </div>
      {over && <p className="mt-1 text-xs font-medium text-rose-700">Spending is over the limit.</p>}
    </section>
  )
}

function OrganizationPlan({ data, period, today, canManage, names }: {
  data: OrgPlanView; period: string; today: string; canManage: boolean; names: Map<string, Account>
}) {
  const [open, setOpen] = useState<string | null>(null)
  const canEdit = canManage && isEditable(period, today)
  const cur = data.currency
  const missing = data.projects.filter((p) => p.income == null || p.spending == null)
  return (
    <div className="space-y-4">
      {data.limits.map((l) => (
        <SpendingLimit key={l.budget_id} projectId={null} period={period} currency={cur} canEdit={canEdit} name={l.name}
          limit={l} planned={data.totals.spending.projected} />
      ))}
      {data.limits.length === 0 && <SpendingLimit projectId={null} period={period} currency={cur} canEdit={canEdit} limit={null} planned={data.totals.spending.projected} />}
      {missing.length > 0 && (
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800">
          Left out of the total until a rate is added: {missing.map((p) => `${p.name} (${ratesNote(p.missing_rates)})`).join('; ')}
        </p>
      )}
      <section className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
        <table className="w-full text-sm">
          <caption className="px-4 pt-3 text-left font-semibold">Every project, in {cur}</caption>
          <thead>
            <tr className="border-b border-slate-200 text-left text-xs text-slate-500">
              <th className="px-4 py-2 font-medium">Project</th>
              <th className="px-4 py-2 text-right font-medium">Income planned</th>
              <th className="px-4 py-2 text-right font-medium">Income actual</th>
              <th className="px-4 py-2 text-right font-medium">Spending planned</th>
              <th className="px-4 py-2 text-right font-medium">Spending actual</th>
              <th className="px-4 py-2" />
            </tr>
          </thead>
          <tbody>
            {data.projects.map((p) => (
              <tr key={p.project_id} className="border-b border-slate-100 align-top">
                <td className="px-4 py-2">
                  {p.name}
                  {open === p.project_id && (
                    <div className="mt-3">
                      <ProjectPlan projectId={p.project_id} period={period} today={today} canManage={false} names={names} accounts={[]} readOnly />
                    </div>
                  )}
                </td>
                <td className="px-4 py-2 text-right">{money(p.income?.projected, cur)}</td>
                <td className="px-4 py-2 text-right">{money(p.income?.actual, cur)}</td>
                <td className="px-4 py-2 text-right">{money(p.spending?.projected, cur)}</td>
                <td className="px-4 py-2 text-right">{money(p.spending?.actual, cur)}</td>
                <td className="px-4 py-2 text-right">
                  <button type="button" aria-expanded={open === p.project_id} onClick={() => setOpen(open === p.project_id ? null : p.project_id)} className="rounded-lg px-2 py-1 text-xs text-emerald-700 hover:bg-emerald-50">
                    {open === p.project_id ? 'Hide categories' : 'Show categories'}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="border-t border-slate-200 font-semibold">
              <td className="px-4 py-2">Total</td>
              <td className="px-4 py-2 text-right">{money(data.totals.income.projected, cur)}</td>
              <td className="px-4 py-2 text-right">{money(data.totals.income.actual, cur)}</td>
              <td className="px-4 py-2 text-right">{money(data.totals.spending.projected, cur)}</td>
              <td className="px-4 py-2 text-right">{money(data.totals.spending.actual, cur)}</td>
              <td />
            </tr>
          </tfoot>
        </table>
      </section>
    </div>
  )
}
