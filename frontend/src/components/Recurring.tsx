import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useOrgKey } from '@/lib/store'
import { wwApi, type RecurringEntry, type RecurringUpdate } from '@/lib/api'
import { errorText } from '@/components/TransactionForm'
import { formatMoney } from '@/lib/money'
import { FREQUENCIES, scheduleSummary, type EndKind, type Frequency } from '@/lib/recurring'
import { normalizeAmount, toUnits } from '@/lib/txnForm'
import { Subscriptions } from '@/components/Subscriptions'
import { BillsCalendar } from '@/components/BillsCalendar'
import { accountLabel } from '@/lib/accounts'
import { scrollToRecord, useOpenRecord } from '@/lib/openRecord'
import { InfoButton } from '@/components/InfoButton'
import { AssigneeSelect } from '@/components/AssigneeSelect'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5'
const link = 'text-xs text-emerald-700 hover:text-emerald-900 disabled:opacity-40'

const STATUS: Record<RecurringEntry['status'], { label: string; cls: string }> = {
  active: { label: 'Active', cls: 'bg-emerald-100 text-emerald-800' },
  paused: { label: 'Paused', cls: 'bg-slate-100 text-slate-600' },
  finished: { label: 'Finished', cls: 'bg-slate-100 text-slate-500' },
  attention: { label: 'Needs attention', cls: 'bg-rose-100 text-rose-700' },
}

function RecurringList() {
  const qc = useQueryClient()
  const k = useOrgKey()
  const list = useQuery({ queryKey: k('recurring'), queryFn: wwApi.listRecurring })
  const projects = useQuery({ queryKey: k('projects'), queryFn: wwApi.listProjects })
  const accounts = useQuery({ queryKey: k('accounts'), queryFn: wwApi.listAccounts })
  const [notice, setNotice] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [editing, setEditing] = useState<string | null>(null)
  // a record opened from search: take the request meant for this screen
  const openRequest = useOpenRecord((s) => s.request)
  const takeOpen = useOpenRecord((s) => s.take)
  useEffect(() => {
    const r = takeOpen('recurring')
    if (r) { setEditing(r.id); scrollToRecord(r.id) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [openRequest])

  const refresh = () => {
    void qc.invalidateQueries({ queryKey: k('recurring') })
    void qc.invalidateQueries({ queryKey: k('transactions') })
    void qc.invalidateQueries({ queryKey: k('accounts') })
    void qc.invalidateQueries({ queryKey: k('ledger') })
  }
  const fail = (e: unknown) => setError(errorText(e, 'That did not work.'))

  const due = useMutation({
    mutationFn: wwApi.runDueRecurring,
    onSuccess: (r) => {
      refresh()
      const made = r.created + r.drafted
      if (made) setNotice(`${made} ${made === 1 ? 'entry was' : 'entries were'} made: ${r.created} posted, ${r.drafted} left as drafts to check.`)
      else if (!r.failed) setNotice('Nothing was due.')
      if (r.failed) setError(`${r.failed} could not be made; the reason is shown on the entry.`)
    },
    onError: fail,
  })
  // entries that came due while nobody had the app open are made as soon as this page opens
  const ran = useRef(false)
  useEffect(() => {
    if (ran.current) return
    ran.current = true
    due.mutate()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const act = useMutation({
    mutationFn: (a: () => Promise<unknown>) => a(),
    onSuccess: () => { setError(null); refresh() },
    onError: fail,
  })
  const patch = (e: RecurringEntry, body: RecurringUpdate) => act.mutate(() => wwApi.updateRecurring(e.id, body))

  const projectName = (id: string) => projects.data?.find((p) => p.id === id)?.name ?? ''
  const accountName = (id: string) => {
    const a = accounts.data?.find((x) => x.id === id)
    return a ? accountLabel(a, ' ') : id.slice(0, 6)
  }

  const rows = list.data ?? []
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-semibold">Recurring entries</h2>
          <p className="text-xs text-slate-500">
            Salary, rent, subscriptions, loan instalments, an RD deduction: anything that repeats. To add one, fill in a
            transaction and choose <b>Repeat…</b>.
          </p>
        </div>
        <button type="button" onClick={() => { setNotice(null); setError(null); due.mutate() }} disabled={due.isPending} className="text-sm px-3 py-1.5 border border-slate-300 rounded-lg hover:bg-slate-50 disabled:opacity-50">
          {due.isPending ? 'Checking…' : 'Make entries that are due'}
        </button>
      </div>
      {notice && <p className="text-sm text-emerald-700" role="status">{notice}</p>}
      {error && <p className="text-sm text-rose-600" role="alert">{error}</p>}
      {list.isLoading && <p className="text-sm text-slate-500">Loading…</p>}
      {list.isError && <p className="text-sm text-rose-600">Could not load recurring entries.</p>}
      {list.isSuccess && rows.length === 0 && (
        <p className="text-sm text-slate-500 bg-white border border-slate-200 rounded-xl p-4">
          Nothing is set to repeat yet. Open <b>Transactions</b>, enter the accounts and amounts once, then choose <b>Repeat…</b> next to Save.
        </p>
      )}
      <ul className="space-y-2">
        {rows.map((e) => {
          const st = STATUS[e.status]
          return (
            <li data-record-id={e.id} key={e.id} className="bg-white border border-slate-200 rounded-xl p-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{e.name}</span>
                    <span className={`text-xs px-1.5 py-0.5 rounded ${st.cls}`}>{st.label}</span>
                    <span className="text-xs px-1.5 py-0.5 rounded bg-slate-100 text-slate-600">{e.mode === 'post' ? 'posts automatically' : 'draft for review'}</span>
                  </div>
                  <p className="text-xs text-slate-500">
                    {projectName(e.project_id)} · {scheduleSummary(e.frequency, e.interval)} from {e.start_date}
                    {e.end_date ? `, until ${e.end_date}` : ''}{e.max_count ? `, ${e.max_count} times` : ''} · {e.generated_count} made
                  </p>
                  <p className="text-xs text-slate-700 mt-0.5">
                    {e.next_due ? <>Next: <b>{e.next_due}</b>{e.upcoming.length > 1 ? ` · then ${e.upcoming.slice(1).join(', ')}` : ''}</> : 'No further dates.'}
                  </p>
                  <p className="text-xs text-slate-500 mt-0.5">
                    {e.lines.map((l, i) => (
                      <span key={i}>
                        {i > 0 && ' · '}
                        {l.direction === 'debit' ? 'Dr' : 'Cr'} {accountName(l.account_id)}
                        {l.amount != null ? ` ${formatMoney(l.amount, e.currency)}` : ''}
                      </span>
                    ))}
                  </p>
                  {e.last_error && <p className="text-xs text-rose-600 mt-1" role="alert">Could not be made: {e.last_error}</p>}
                </div>
                <div className="flex flex-wrap items-center gap-3">
                  {e.next_due && <button type="button" className={link} disabled={act.isPending} onClick={() => act.mutate(() => wwApi.runRecurringNow(e.id))} title="Make the next entry now, before its date">Make next now</button>}
                  {e.next_due && <button type="button" className={link} disabled={act.isPending} onClick={() => act.mutate(() => wwApi.skipRecurring(e.id))} title="Leave the next date out">Skip next</button>}
                  {e.status !== 'finished' && (
                    <button type="button" className={link} disabled={act.isPending} onClick={() => patch(e, { active: !e.active })}>{e.active ? 'Pause' : 'Resume'}</button>
                  )}
                  <button type="button" className={link} onClick={() => setEditing(editing === e.id ? null : e.id)}>{editing === e.id ? 'Close' : 'Edit'}</button>
                  <button
                    type="button"
                    className="text-xs text-rose-600 hover:text-rose-800"
                    onClick={() => { if (window.confirm(`Delete "${e.name}"? Entries it already made stay.`)) act.mutate(() => wwApi.deleteRecurring(e.id)) }}
                  >
                    Delete
                  </button>
                </div>
              </div>
              {editing === e.id && (
                <EditPanel
                  e={e}
                  accountName={accountName}
                  busy={act.isPending}
                  onSave={(body) => { act.mutate(() => wwApi.updateRecurring(e.id, body)); setEditing(null) }}
                />
              )}
            </li>
          )
        })}
      </ul>
    </div>
  )
}

function EditPanel({ e, accountName, busy, onSave }: {
  e: RecurringEntry
  accountName: (id: string) => string
  busy: boolean
  onSave: (body: RecurringUpdate) => void
}) {
  const [name, setName] = useState(e.name)
  const [frequency, setFrequency] = useState<Frequency>(e.frequency)
  const [interval, setInterval_] = useState(String(e.interval))
  const [start, setStart] = useState(e.start_date)
  const [endKind, setEndKind] = useState<EndKind>(e.end_date ? 'on' : e.max_count ? 'after' : 'never')
  const [endDate, setEndDate] = useState(e.end_date ?? '')
  const [count, setCount] = useState(e.max_count ? String(e.max_count) : '')
  const [mode, setMode] = useState(e.mode)
  const [amounts, setAmounts] = useState(e.lines.map((l) => l.amount ?? ''))
  const [assignee, setAssignee] = useState(e.assignee_id ?? '')

  const filled = amounts.every((a) => toUnits(a) > 0n)
  const dr = e.lines.reduce((s, l, i) => s + (l.direction === 'debit' ? toUnits(amounts[i]) : 0n), 0n)
  const cr = e.lines.reduce((s, l, i) => s + (l.direction === 'credit' ? toUnits(amounts[i]) : 0n), 0n)
  let problem: string | null = null
  if (!name.trim()) problem = 'Give it a name.'
  else if (!/^[1-9]\d{0,2}$/.test(interval.trim())) problem = 'Repeat every: enter a whole number such as 1 or 3.'
  else if (!start) problem = 'Choose the first date.'
  else if (endKind === 'on' && (!endDate || endDate < start)) problem = 'Choose an end date after the first entry.'
  else if (endKind === 'after' && !/^[1-9]\d{0,3}$/.test(count.trim())) problem = 'Enter how many entries to make.'
  else if (mode === 'post' && !filled) problem = 'Posting automatically needs an amount on every line.'
  else if (mode === 'post' && dr !== cr) problem = 'Debits and credits must be equal.'

  const save = () => {
    const body: RecurringUpdate = {
      name: name.trim(), mode, frequency, interval: Number(interval), start_date: start,
      end_date: endKind === 'on' ? endDate : null, max_count: endKind === 'after' ? Number(count) : null,
    }
    body.lines = e.lines.map((l, i) => ({
      ...l, amount: amounts[i].trim() && toUnits(amounts[i]) > 0n ? normalizeAmount(amounts[i]) ?? amounts[i].trim() : null,
    }))
    // sent only when changed: an assignee who lost access stays until someone picks another
    if (e.kind === 'subscription' && assignee !== (e.assignee_id ?? '')) body.assignee_id = assignee || null
    onSave(body)
  }

  return (
    <div className="mt-3 border-t border-slate-100 pt-3 space-y-2 text-sm">
      <label className="flex flex-wrap items-center gap-2">
        <span className="w-28 text-xs text-slate-600">Name</span>
        <input aria-label="Name" value={name} onChange={(x) => setName(x.target.value)} className={`${field} flex-1 min-w-[12rem]`} />
      </label>
      <div className="flex flex-wrap items-center gap-2">
        <span className="w-28 text-xs text-slate-600">Repeat every</span>
        <input aria-label="Repeat every" inputMode="numeric" value={interval} onChange={(x) => setInterval_(x.target.value)} className={`${field} w-16 text-right`} />
        <select aria-label="Repeat unit" value={frequency} onChange={(x) => setFrequency(x.target.value as Frequency)} className={field}>
          {FREQUENCIES.map((f) => <option key={f.value} value={f.value}>{Number(interval) === 1 ? f.one : f.many}</option>)}
        </select>
        <InfoButton id="field.frequency" />
      </div>
      <label className="flex flex-wrap items-center gap-2">
        <span className="w-28 text-xs text-slate-600">Schedule starts</span>
        <input aria-label="Schedule starts" type="date" value={start} onChange={(x) => setStart(x.target.value)} className={field} />
        <span className="text-xs text-slate-500">Dates already handled are not made again.</span>
      </label>
      <div className="flex flex-wrap items-center gap-2">
        <span className="w-28 text-xs text-slate-600">Ends</span>
        <select aria-label="Ends" value={endKind} onChange={(x) => setEndKind(x.target.value as EndKind)} className={field}>
          <option value="never">Never</option>
          <option value="on">On a date</option>
          <option value="after">After a number of entries</option>
        </select>
        {endKind === 'on' && <input aria-label="End date" type="date" value={endDate} onChange={(x) => setEndDate(x.target.value)} className={field} />}
        {endKind === 'after' && <input aria-label="Number of entries" inputMode="numeric" value={count} onChange={(x) => setCount(x.target.value)} className={`${field} w-20 text-right`} />}
      </div>
      {e.kind === 'subscription' && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="w-28 text-xs text-slate-600">Assigned to</span>
          <AssigneeSelect projectId={e.project_id} value={assignee} onChange={setAssignee}
            stored={{ name: e.assignee_name, hasAccess: e.assignee_has_access }} />
        </div>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <span className="w-28 text-xs text-slate-600">Each time</span>
        <label className="flex items-center gap-1.5"><input type="radio" name={`mode-${e.id}`} checked={mode === 'post'} onChange={() => setMode('post')} />Post automatically</label>
        <label className="flex items-center gap-1.5"><input type="radio" name={`mode-${e.id}`} checked={mode === 'draft'} onChange={() => setMode('draft')} />Draft for me to check</label>
      </div>
      <div className="space-y-1">
        {e.lines.map((l, i) => (
          <label key={i} className="flex flex-wrap items-center gap-2">
            <span className="w-28 text-xs text-slate-600">{l.direction === 'debit' ? 'Dr' : 'Cr'}</span>
            <span className="text-xs flex-1 min-w-[10rem]">{accountName(l.account_id)}</span>
            <input
              aria-label={`Amount for ${accountName(l.account_id)}`}
              inputMode="decimal"
              value={amounts[i]}
              placeholder={mode === 'draft' ? 'amount (optional)' : 'amount'}
              onChange={(x) => { const next = x.target.value; setAmounts((a) => a.map((v, j) => (j === i ? next : v))) }}
              className={`${field} w-32 text-right`}
            />
          </label>
        ))}
      </div>
      {problem && <p className="text-xs text-slate-500" role="status">{problem}</p>}
      <div className="flex justify-end">
        <button type="button" disabled={problem !== null || busy} onClick={save} className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm rounded-lg">Save changes</button>
      </div>
    </div>
  )
}

/** Everything that repeats: the list, what subscriptions cost, and a month calendar of what is due. */
export function Recurring() {
  const [view, setView] = useState<'list' | 'subscriptions' | 'calendar'>('list')
  const views = [['list', 'All'], ['subscriptions', 'Subscriptions'], ['calendar', 'Calendar']] as const
  // an entry opened from search opens in the list, so show the list (it takes the request itself)
  const pendingKind = useOpenRecord((s) => s.request?.kind)
  useEffect(() => { if (pendingKind === 'recurring') setView('list') }, [pendingKind])
  return (
    <div className="space-y-3">
      <div role="tablist" aria-label="Recurring views" className="inline-flex rounded-lg border border-slate-300 overflow-hidden text-sm">
        {views.map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={view === key} onClick={() => setView(key)} className={`px-3 py-1.5 ${view === key ? 'bg-emerald-600 text-white' : 'text-slate-600 hover:bg-slate-100'}`}>
            {label}
          </button>
        ))}
      </div>
      {view === 'list' && <RecurringList />}
      {view === 'subscriptions' && <Subscriptions />}
      {view === 'calendar' && <BillsCalendar />}
    </div>
  )
}
