import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useOrgKey } from '@/lib/store'
import { wwApi, type DebtorSetup } from '@/lib/api'
import { formatMoney } from '@/lib/money'
import { localToday } from '@/lib/dates'
import { fullDate } from '@/lib/borrower'
import { errorText } from '@/lib/errors'
import {
  LEVEL_NAMES, debtorBody, debtorForm, debtorProblem, historyStatus, levelLine, statusLine, type DebtorForm,
} from '@/lib/debt'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white disabled:bg-slate-100 disabled:text-slate-500'
const primary = 'px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm rounded-lg'
const label = 'w-28 shrink-0 text-xs text-slate-600'

/** The reminders to the person who owes on one receivable account (a loan's account included):
 * who they are, how to reach them, the switch, and where the reminders stand. */
export function DebtorPanel({ accountId, whatsappAvailable, readOnly = false, showHistory = true, onSaved }: {
  accountId: string
  /** CountPanda can send WhatsApp: only then are the WhatsApp controls shown */
  whatsappAvailable: boolean
  readOnly?: boolean
  /** off where the screen lists the reminders itself (a loan also lists the ones you sent yourself) */
  showHistory?: boolean
  onSaved?: () => void
}) {
  const k = useOrgKey()
  const q = useQuery({ queryKey: k('debtor', accountId), queryFn: () => wwApi.accountReminders(accountId) })
  if (q.isError) return <p className="text-xs text-rose-600">{errorText(q.error, 'Could not load the reminders.')}</p>
  if (!q.data) return <p className="text-xs text-slate-500">Loading reminders…</p>
  // a fresh form whenever the saved setup changes
  return <Setup key={JSON.stringify(debtorForm(q.data))} d={q.data} whatsappAvailable={whatsappAvailable} readOnly={readOnly} showHistory={showHistory} onSaved={onSaved} />
}

function Setup({ d, whatsappAvailable, readOnly, showHistory, onSaved }: { d: DebtorSetup; whatsappAvailable: boolean; readOnly: boolean; showHistory: boolean; onSaved?: () => void }) {
  const qc = useQueryClient()
  const k = useOrgKey()
  const accounts = useQuery({ queryKey: k('accounts'), queryFn: wwApi.listAccounts, enabled: !d.is_loan })
  const [f, setF] = useState<DebtorForm>(() => debtorForm(d))
  const set = (patch: Partial<DebtorForm>) => setF((x) => ({ ...x, ...patch }))
  const [error, setError] = useState<string | null>(null)
  const save = useMutation({
    mutationFn: () => wwApi.saveAccountReminders(d.account_id, debtorBody(f)),
    onSuccess: (saved) => { setError(null); qc.setQueryData(k('debtor', d.account_id), saved); onSaved?.() },
    onError: (e) => setError(errorText(e, 'Could not save the reminders.')),
  })
  const opening = Number(accounts.data?.find((a) => a.id === d.account_id)?.opening_balance ?? 0) !== 0
  // a loan keeps a mobile for the owner's own WhatsApp reminder, even while CountPanda can't send WhatsApp
  const showPhone = whatsappAvailable || d.is_loan
  const problem = debtorProblem(f)
  const status = statusLine(d)

  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm space-y-2" role="group" aria-label={d.name ? `Reminders to ${d.name}` : 'Reminders'}>
      <p className="font-medium">Reminders</p>
      <div className="text-xs text-slate-600 space-y-0.5">
        {d.owed !== null && d.currency !== null && <p>Owed: <span className="font-mono">{d.currency} {formatMoney(d.owed, d.currency)}</span></p>}
        <p>{levelLine(d)}</p>
        {status && <p role="status">{status}</p>}
      </div>
      <fieldset disabled={readOnly || save.isPending} className="space-y-2">
        <label className="flex flex-wrap items-center gap-2">
          <span className={label}>Name</span>
          <input aria-label="Name the reminders greet" value={f.name} maxLength={200} onChange={(e) => set({ name: e.target.value })} className={`${field} min-w-0 flex-1`} />
        </label>
        <label className="flex flex-wrap items-center gap-2">
          <span className={label}>Email</span>
          <input aria-label="Email" type="email" value={f.email} onChange={(e) => set({ email: e.target.value })} placeholder="Their email" className={`${field} min-w-0 flex-1`} />
        </label>
        {showPhone && (
          <label className="flex flex-wrap items-center gap-2">
            <span className={label}>{whatsappAvailable ? 'WhatsApp number' : 'Mobile'}</span>
            <input aria-label={whatsappAvailable ? 'WhatsApp number' : 'Mobile'} type="tel" inputMode="tel" value={f.phone} onChange={(e) => set({ phone: e.target.value })} placeholder="+91 98765 43210" className={`${field} min-w-0 flex-1`} />
          </label>
        )}
        {whatsappAvailable && d.phone && (
          <p className="text-xs text-slate-500">{d.whatsapp_agreed ? 'Agreed to WhatsApp reminders' : 'Not agreed to WhatsApp yet: they can agree from the link in an email reminder'}</p>
        )}
        <label className="flex items-center gap-2">
          <input aria-label="Send reminders automatically" type="checkbox" checked={f.enabled} onChange={(e) => set({ enabled: e.target.checked })} />
          CountPanda sends reminders automatically
        </label>
        {!d.is_loan && (
          <label className="flex flex-wrap items-center gap-2">
            <span className={label}>Payment term</span>
            <input aria-label="Payment term in days" inputMode="numeric" value={f.term} onChange={(e) => set({ term: e.target.value })} className={`${field} w-16 text-right`} />
            <span className="text-xs text-slate-500">days after each charge</span>
          </label>
        )}
        {!d.is_loan && (opening || f.owedSince) && (
          <label className="flex flex-wrap items-center gap-2">
            <span className={label}>Owed since</span>
            <input aria-label="Owed since" type="date" value={f.owedSince} max={localToday()} onChange={(e) => set({ owedSince: e.target.value })} className={field} />
            <span className="text-xs text-slate-500">the date of the opening balance; empty: the day the account was made</span>
          </label>
        )}
        <label className="flex items-center gap-2">
          <input aria-label="Hold at this level" type="checkbox" checked={f.hold} onChange={(e) => set({ hold: e.target.checked })} />
          Hold at this level (it doesn't climb)
        </label>
        <label className="flex flex-wrap items-center gap-2">
          <span className={label}>Raise to level</span>
          <select aria-label="Raise to level" value={f.raised} onChange={(e) => set({ raised: e.target.value })} className={field}>
            <option value="">Don't raise</option>
            {[1, 2, 3].map((n) => <option key={n} value={String(n)}>Level {n} ({LEVEL_NAMES[n]})</option>)}
          </select>
        </label>
        <label className="flex flex-wrap items-center gap-2">
          <span className={label}>Pause until</span>
          <input aria-label="Pause until" type="date" value={f.pausedUntil} onChange={(e) => set({ pausedUntil: e.target.value })} className={field} />
          {f.pausedUntil && <button type="button" className="text-xs text-slate-500 underline" onClick={() => set({ pausedUntil: '' })}>clear</button>}
        </label>
      </fieldset>
      {!readOnly && problem && <p className="text-xs text-slate-500" role="status">{problem}</p>}
      {error && <p className="text-xs text-rose-600" role="alert">{error}</p>}
      {!readOnly && (
        <div className="flex justify-end">
          <button type="button" className={primary} disabled={problem !== null || save.isPending} onClick={() => save.mutate()}>Save reminders</button>
        </div>
      )}
      {showHistory && d.history.length > 0 && (
        <div className="space-y-1" aria-label="Reminders sent">
          <p className="text-xs text-slate-600">Sent</p>
          <ul className="text-xs space-y-0.5">
            {d.history.map((h, i) => (
              <li key={`${h.at}-${h.channel}-${i}`} className="flex flex-wrap gap-x-2">
                <span className="text-slate-500">{fullDate(localToday(new Date(h.at)))}</span>
                <span>{h.channel === 'whatsapp' ? 'WhatsApp' : 'Email'}</span>
                <span>{h.label}</span>
                <span className={h.status === 'failed' ? 'text-rose-600' : 'text-slate-600'}>{historyStatus(h.status)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
