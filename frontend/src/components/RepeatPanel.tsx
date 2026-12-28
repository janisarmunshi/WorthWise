import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useOrgKey } from '@/lib/store'
import { wwApi } from '@/lib/api'
import { localToday } from '@/lib/dates'
import { errorText } from '@/components/TransactionForm'
import type { FormState } from '@/lib/txnForm'
import { KINDS } from '@/lib/bills'
import { AssigneeSelect } from '@/components/AssigneeSelect'
import {
  FREQUENCIES, backfillCount, defaultSchedule, recurringBody, scheduleProblem,
  type EndKind, type Frequency, type Schedule,
} from '@/lib/recurring'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5'

/** Turns the entry being typed into a recurring one: every month, week, year and so on. */
export function RepeatPanel({ form, onDone, onClose }: { form: FormState; onDone: (message: string) => void; onClose: () => void }) {
  const qc = useQueryClient()
  const k = useOrgKey()
  const [s, setS] = useState<Schedule>(() => defaultSchedule(form.description.trim(), form.date))
  const set = (patch: Partial<Schedule>) => setS((x) => ({ ...x, ...patch }))
  const [error, setError] = useState<string | null>(null)
  // the people who can see a subscription depend on its project: a move to another project clears the choice
  const [project, setProject] = useState(form.project_id)
  if (project !== form.project_id) {
    setProject(form.project_id)
    if (s.assigneeId) set({ assigneeId: '' })
  }

  const problem = scheduleProblem(s, form)
  const past = problem === null ? backfillCount(s.start, s.frequency, Number(s.interval), localToday()) : 0

  const save = useMutation({
    mutationFn: () => wwApi.createRecurring(recurringBody(s, form)),
    onSuccess: (r) => {
      void qc.invalidateQueries({ queryKey: k('recurring') })
      void qc.invalidateQueries({ queryKey: k('transactions') })
      void qc.invalidateQueries({ queryKey: k('accounts') })
      void qc.invalidateQueries({ queryKey: k('ledger') })
      const made = r.generated_count
      onDone(
        `Saved "${r.name}". ${made ? `${made} ${made === 1 ? 'entry was' : 'entries were'} made now. ` : ''}` +
          (r.next_due ? `The next one is due on ${r.next_due}.` : 'It has no further dates.') +
          (r.last_error ? ` The first one could not be made yet: ${r.last_error}` : ''),
      )
    },
    onError: (e) => setError(errorText(e, 'Could not save the recurring entry.')),
  })

  return (
    <div className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50/40 p-3 text-sm space-y-2" role="group" aria-label="Repeat this entry">
      <div className="flex items-center justify-between">
        <span className="font-medium">Repeat this entry</span>
        <button type="button" onClick={onClose} className="text-xs text-slate-500 hover:text-slate-800">close</button>
      </div>
      <p className="text-xs text-slate-600">
        Saves these accounts and amounts as a schedule. You do not need to save the entry above as well: the first entry is
        made on the date below (straight away when that is today or earlier).
      </p>
      <label className="flex flex-wrap items-center gap-2">
        <span className="w-24 text-xs text-slate-600">Name</span>
        <input aria-label="Recurring entry name" value={s.name} onChange={(e) => set({ name: e.target.value })} placeholder="Monthly rent" className={`${field} flex-1 min-w-[12rem]`} />
      </label>
      <label className="flex flex-wrap items-center gap-2">
        <span className="w-24 text-xs text-slate-600">This is a</span>
        <select aria-label="Kind of recurring entry" value={s.kind}
          onChange={(e) => { const kind = e.target.value as Schedule['kind']; set({ kind, ...(kind === 'subscription' ? {} : { assigneeId: '' }) }) }}
          className={field}>
          {KINDS.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
        </select>
      </label>
      {s.kind === 'subscription' && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="w-24 text-xs text-slate-600">Assigned to</span>
          <AssigneeSelect projectId={form.project_id} value={s.assigneeId} onChange={(assigneeId) => set({ assigneeId })} />
          <span className="text-xs text-slate-500">You and this person are told the day before each charge.</span>
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <span className="w-24 text-xs text-slate-600">Repeat every</span>
        <input aria-label="Repeat every" inputMode="numeric" value={s.interval} onChange={(e) => set({ interval: e.target.value })} className={`${field} w-16 text-right`} />
        <select aria-label="Repeat unit" value={s.frequency} onChange={(e) => set({ frequency: e.target.value as Frequency })} className={field}>
          {FREQUENCIES.map((f) => <option key={f.value} value={f.value}>{Number(s.interval) === 1 ? f.one : f.many}</option>)}
        </select>
      </div>
      <label className="flex flex-wrap items-center gap-2">
        <span className="w-24 text-xs text-slate-600">First entry on</span>
        <input aria-label="First entry on" type="date" value={s.start} onChange={(e) => set({ start: e.target.value })} className={field} />
      </label>
      <div className="flex flex-wrap items-center gap-2">
        <span className="w-24 text-xs text-slate-600">Ends</span>
        <select aria-label="Ends" value={s.endKind} onChange={(e) => set({ endKind: e.target.value as EndKind })} className={field}>
          <option value="never">Never</option>
          <option value="on">On a date</option>
          <option value="after">After a number of entries</option>
        </select>
        {s.endKind === 'on' && <input aria-label="End date" type="date" value={s.endDate} onChange={(e) => set({ endDate: e.target.value })} className={field} />}
        {s.endKind === 'after' && <input aria-label="Number of entries" inputMode="numeric" value={s.count} onChange={(e) => set({ count: e.target.value })} placeholder="12" className={`${field} w-20 text-right`} />}
      </div>
      <fieldset className="flex flex-wrap items-start gap-2">
        <legend className="sr-only">What to do on each date</legend>
        <span className="w-24 text-xs text-slate-600 pt-1">Each time</span>
        <label className="flex items-center gap-1.5">
          <input type="radio" name="repeat-mode" checked={s.mode === 'post'} onChange={() => set({ mode: 'post' })} />
          Post it automatically
        </label>
        <label className="flex items-center gap-1.5">
          <input type="radio" name="repeat-mode" checked={s.mode === 'draft'} onChange={() => set({ mode: 'draft' })} />
          Create a draft for me to check (amounts can change, such as a bill)
        </label>
      </fieldset>
      {past > 0 && (
        <p className="text-xs text-amber-700" role="status">
          The first date is in the past, so {past} {past === 1 ? 'entry' : 'entries'} dated up to today will be made now.
        </p>
      )}
      {problem && <p className="text-xs text-slate-500" role="status">{problem}</p>}
      {error && <p className="text-xs text-rose-600">{error}</p>}
      <div className="flex justify-end">
        <button
          type="button"
          disabled={problem !== null || save.isPending}
          onClick={() => { setError(null); save.mutate() }}
          className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm rounded-lg"
        >
          {save.isPending ? 'Saving…' : 'Save recurring entry'}
        </button>
      </div>
    </div>
  )
}
