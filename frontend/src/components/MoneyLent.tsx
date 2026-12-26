import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useOrgKey, useSession } from '@/lib/store'
import { recordAccess } from '@/lib/permissions'
import { wwApi, type LendingDetail, type LendingEntryKind } from '@/lib/api'
import { formatMoney } from '@/lib/money'
import { localToday } from '@/lib/dates'
import { CurrencySelect } from '@/components/CurrencySelect'
import { DocumentList, openDocument } from '@/components/DocumentList'
import { errorText } from '@/components/TransactionForm'
import { normalizeAmount } from '@/lib/txnForm'
import { METHOD_HELP, METHOD_LABEL, dayMonth, mailtoLink, reminderLabel, statusLines, waLink, type ReminderMode } from '@/lib/lending'
import { accountLabel } from '@/lib/accounts'
import { scrollToRecord, useOpenRecord } from '@/lib/openRecord'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5'
const primary = 'px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm rounded-lg'
const card = 'bg-white rounded-xl border border-slate-200 p-4'
const ENTRY_LABELS: Record<LendingEntryKind, string> = { lend: 'Lent more', repay: 'Repaid', write_off: 'Written off' }
const MODES: ReminderMode[] = ['manual', 'auto', 'off']
const PROOF_HINT = 'Proof: promissory note, transfer receipt, messages (PDF, JPEG or PNG)'

/** Money you lent to people: what is still owed, what is overdue, and the entries behind it. */
export function MoneyLent() {
  const qc = useQueryClient()
  const k = useOrgKey()
  const list = useQuery({ queryKey: k('lendings'), queryFn: wwApi.listLendings })
  const projects = useQuery({ queryKey: k('projects'), queryFn: wwApi.listProjects })
  const accounts = useQuery({ queryKey: k('accounts'), queryFn: wwApi.listAccounts })
  const { canRecord } = recordAccess(useSession((s) => s.permissions))
  const [adding, setAdding] = useState(false)
  const [open, setOpen] = useState<string | null>(null)
  // a record opened from search: take the request meant for this screen
  const openRequest = useOpenRecord((s) => s.request)
  const takeOpen = useOpenRecord((s) => s.take)
  useEffect(() => {
    const r = takeOpen('lending')
    if (r) { setOpen(r.id); scrollToRecord(r.id) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [openRequest])
  const [error, setError] = useState<string | null>(null)
  const [f, setF] = useState({ person: '', projectId: '', currency: '', lentOn: localToday(), amount: '', payAccountId: '', dueOn: '', rate: '', notes: '', phone: '', email: '', mode: 'manual' as ReminderMode })
  const set = (patch: Partial<typeof f>) => setF((x) => ({ ...x, ...patch }))
  const refresh = () => { for (const key of ['lendings', 'lending', 'accounts', 'transactions']) void qc.invalidateQueries({ queryKey: k(key) }) }
  const fail = (e: unknown) => setError(errorText(e, 'That did not work.'))
  const pay = (accounts.data ?? []).filter((a) => a.is_active && !a.is_heading && (a.type === 'asset' || a.type === 'liability'))
  const amount = normalizeAmount(f.amount)
  const create = useMutation({
    mutationFn: () => wwApi.createLending({
      person: f.person.trim(), project_id: f.projectId, currency: f.currency, lent_on: f.lentOn, amount: amount!, pay_account_id: f.payAccountId,
      due_on: f.dueOn || null, interest_rate: normalizeAmount(f.rate) || null, notes: f.notes.trim() || null,
      contact_phone: f.phone.trim() || null, contact_email: f.email.trim() || null, reminder_mode: f.mode,
    }),
    onSuccess: (d) => { setError(null); setAdding(false); setF((x) => ({ ...x, person: '', amount: '', dueOn: '', rate: '', notes: '', phone: '', email: '', mode: 'manual' })); setOpen(d.id); refresh() },
    onError: fail,
  })
  const rows = list.data ?? []
  const open_ = rows.filter((r) => !r.closed)
  const owedBy: Record<string, number> = {}
  for (const r of open_) owedBy[r.currency] = (owedBy[r.currency] ?? 0) + Number(r.outstanding)

  return (
    <section className="space-y-3 pt-4" aria-label="Money you lent">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-semibold">Money you lent</h2>
          <p className="text-xs text-slate-500">To family, friends or anyone else. Lending and repayments post to your books, and what is still owed shows under Receivables.</p>
        </div>
        {canRecord && !adding && <button type="button" className={primary} onClick={() => { setAdding(true); setError(null) }}>Record money lent</button>}
      </div>
      {error && <p className="text-sm text-rose-600" role="alert">{error}</p>}
      {open_.length > 0 && (
        <p className="text-sm">Still owed to you: {Object.entries(owedBy).map(([cur, v]) => formatMoney(v.toFixed(2), cur)).join(' + ')}
          {open_.some((r) => r.overdue) && <span className="text-rose-700"> · {open_.filter((r) => r.overdue).length} overdue</span>}</p>
      )}

      {canRecord && adding && (
        <div className={`${card} space-y-2`} aria-label="New money lent">
          <div className="grid gap-2 sm:grid-cols-2 [&>*]:min-w-0">
            <input aria-label="Lent to" value={f.person} onChange={(e) => set({ person: e.target.value })} placeholder="Who you lent to" className={field} />
            <select aria-label="Project" value={f.projectId} onChange={(e) => set({ projectId: e.target.value, currency: f.currency || projects.data?.find((x) => x.id === e.target.value)?.base_currency || '' })} className={`${field} bg-white`}>
              <option value="">Project…</option>{(projects.data ?? []).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </select>
            <label className="text-xs text-slate-600 flex items-center gap-2">Lent on <input type="date" value={f.lentOn} onChange={(e) => set({ lentOn: e.target.value })} className={`${field} min-w-0 flex-1`} /></label>
            <div className="flex gap-2">
              <input aria-label="Amount lent" inputMode="decimal" value={f.amount} onChange={(e) => set({ amount: e.target.value })} placeholder="Amount" className={`${field} flex-1 min-w-0 text-right`} />
              <CurrencySelect value={f.currency} onChange={(c) => set({ currency: c })} title="Currency" className="text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white min-w-0 max-w-[55%]" />
            </div>
            <select aria-label="Paid from" value={f.payAccountId} onChange={(e) => set({ payAccountId: e.target.value })} className={`${field} bg-white`}>
              <option value="">Paid from…</option>{pay.map((a) => <option key={a.id} value={a.id}>{accountLabel(a)}</option>)}
            </select>
            <label className="text-xs text-slate-600 flex items-center gap-2">Due back (optional) <input type="date" value={f.dueOn} onChange={(e) => set({ dueOn: e.target.value })} className={`${field} min-w-0 flex-1`} /></label>
            <label className="text-xs text-slate-600 flex items-center gap-2">Agreed interest (optional) <input inputMode="decimal" value={f.rate} onChange={(e) => set({ rate: e.target.value })} className={`${field} w-16 text-right`} />% a year</label>
            <input aria-label="Notes" value={f.notes} onChange={(e) => set({ notes: e.target.value })} placeholder="What it was for" className={field} />
            <input aria-label="Mobile" type="tel" inputMode="tel" value={f.phone} onChange={(e) => set({ phone: e.target.value })} placeholder="+91 98765 43210" className={field} />
            <input aria-label="Email" type="email" value={f.email} onChange={(e) => set({ email: e.target.value })} placeholder="Their email (optional)" className={field} />
            <MethodChoice name="new-lending-method" value={f.mode} onChange={(mode) => set({ mode })} className="sm:col-span-2" />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" className="text-sm px-3 py-1.5 text-slate-500" onClick={() => setAdding(false)}>Cancel</button>
            <button type="button" className={primary} disabled={!f.person.trim() || !f.projectId || !f.currency || !amount || Number(amount) <= 0 || !f.payAccountId || create.isPending} onClick={() => create.mutate()}>Save</button>
          </div>
        </div>
      )}

      {list.isSuccess && rows.length === 0 && !adding && <p className="text-sm text-slate-500 bg-white border border-slate-200 rounded-xl p-4">{canRecord ? <>No money lent recorded. Choose <b>Record money lent</b> when you lend to someone, so you both remember.</> : 'No money lent recorded.'}</p>}
      <ul className="space-y-2">
        {rows.map((r) => (
          <li data-record-id={r.id} key={r.id} className={`${card} ${r.closed ? 'opacity-70' : ''}`}>
            <button type="button" className="w-full text-left" aria-expanded={open === r.id} onClick={() => setOpen(open === r.id ? null : r.id)}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-medium">{r.person}</span>
                <span className="font-mono">{r.closed ? <span className="text-xs font-sans text-slate-500">settled</span> : formatMoney(r.outstanding, r.currency)}</span>
              </div>
              <p className="text-xs text-slate-500">
                lent {formatMoney(r.lent, r.currency)} on {r.lent_on} · repaid {formatMoney(r.repaid, r.currency)}
                {Number(r.interest_received) > 0 && <> · interest {formatMoney(r.interest_received, r.currency)}</>}
                {Number(r.written_off) > 0 && <> · written off {formatMoney(r.written_off, r.currency)}</>}
                {r.due_on && !r.closed && <> · {r.overdue ? <span className="text-rose-700 font-medium">overdue since {r.due_on}</span> : <>due {r.due_on}</>}</>}
              </p>
            </button>
            {open === r.id && <LendingPanel id={r.id} pay={pay} canRecord={canRecord} onChanged={refresh} onError={fail} />}
          </li>
        ))}
      </ul>
    </section>
  )
}

function LendingPanel({ id, pay, canRecord, onChanged, onError }: { id: string; pay: { id: string; code: string; name: string }[]; canRecord: boolean; onChanged: () => void; onError: (e: unknown) => void }) {
  const k = useOrgKey()
  const detail = useQuery({ queryKey: k('lending', id), queryFn: () => wwApi.getLending(id) })
  const [kind, setKind] = useState<LendingEntryKind>('repay')
  const [on, setOn] = useState(localToday())
  const [principal, setPrincipal] = useState('')
  const [interest, setInterest] = useState('')
  const [account, setAccount] = useState('')
  const act = useMutation({ mutationFn: (fn: () => Promise<unknown>) => fn(), onSuccess: () => { setPrincipal(''); setInterest(''); onChanged() }, onError })
  const docs = useMutation({ mutationFn: (fn: () => Promise<unknown>) => fn(), onSuccess: onChanged, onError })
  const save = useMutation({ mutationFn: (body: Parameters<typeof wwApi.updateLending>[1]) => wwApi.updateLending(id, body), onSuccess: onChanged, onError })
  const d = detail.data
  if (!d) return <p className="text-sm text-slate-500 mt-2">Loading…</p>
  const p = normalizeAmount(principal) ?? '0'
  const i = kind === 'repay' ? normalizeAmount(interest) ?? '0' : '0'
  const ready = Number(p) + Number(i) > 0 && (kind === 'write_off' || !!account)
  return (
    <div className="mt-3 border-t border-slate-100 pt-3 space-y-3 text-sm">
      {canRecord && <div className="flex flex-wrap items-center gap-2">
        <select aria-label="What happened" value={kind} onChange={(e) => setKind(e.target.value as LendingEntryKind)} className={`${field} bg-white`}>
          <option value="repay">They repaid</option><option value="lend">I lent more</option><option value="write_off">It will not come back</option>
        </select>
        <input aria-label="Date" type="date" value={on} onChange={(e) => setOn(e.target.value)} className={field} />
        <input aria-label="Amount" inputMode="decimal" value={principal} onChange={(e) => setPrincipal(e.target.value)} placeholder={kind === 'write_off' ? `up to ${d.outstanding}` : 'amount'} className={`${field} w-32 text-right`} />
        {kind === 'repay' && <input aria-label="Interest" inputMode="decimal" value={interest} onChange={(e) => setInterest(e.target.value)} placeholder="+ interest" className={`${field} w-28 text-right`} />}
        {kind !== 'write_off' && (
          <select aria-label={kind === 'lend' ? 'Paid from' : 'Money went into'} value={account} onChange={(e) => setAccount(e.target.value)} className={`${field} bg-white`}>
            <option value="">{kind === 'lend' ? 'Paid from…' : 'Money went into…'}</option>{pay.filter((a) => a.id !== d.account_id).map((a) => <option key={a.id} value={a.id}>{accountLabel(a)}</option>)}
          </select>
        )}
        <button type="button" className={primary} disabled={!ready || act.isPending}
          onClick={() => act.mutate(() => wwApi.addLendingEntry(id, { kind, on, principal: p, interest: i, pay_account_id: kind === 'write_off' ? null : account }))}>Record</button>
      </div>}
      {canRecord && kind === 'write_off' && <p className="text-xs text-slate-500">Writing off moves what will not be repaid to an expense, so your books stop counting it as owed.</p>}
      {(d.interest_rate || d.notes) && <p className="text-xs text-slate-500">{d.interest_rate && <>Agreed interest {Number(d.interest_rate)}% a year. </>}{d.notes}</p>}
      {canRecord
        ? <ContactForm key={`${d.contact_phone ?? ''}|${d.contact_email ?? ''}`} d={d} saving={save.isPending} onSave={(body) => save.mutate(body)} />
        : <p className="text-xs text-slate-600">{d.contact_phone || d.contact_email ? [d.contact_phone && `Mobile ${d.contact_phone}`, d.contact_email && `Email ${d.contact_email}`].filter(Boolean).join(' · ') : 'No contact details.'}</p>}
      {canRecord
        ? <MethodChoice name={`method-${id}`} value={d.reminder_mode} disabled={save.isPending} onChange={(mode) => save.mutate({ reminder_mode: mode })} />
        : <p className="text-xs text-slate-600">Reminders: {METHOD_LABEL[d.reminder_mode]}</p>}
      {statusLines(d).map((line) => <p key={line} className="text-xs text-slate-600">{line}</p>)}
      <DocumentList docs={d.documents} canRecord={canRecord} hint={PROOF_HINT}
        onOpen={(docId) => void openDocument(() => wwApi.lendingDocumentUrl(id, docId), onError)}
        onAdd={(file) => docs.mutate(() => wwApi.addLendingDocument(id, file))}
        onRemove={(docId) => docs.mutate(() => wwApi.deleteLendingDocument(id, docId))} />
      <Reminders d={d} canRecord={canRecord} onChanged={onChanged} onError={onError} />
      <table className="w-full text-xs">
        <thead><tr className="text-left text-slate-400"><th className="p-1">Date</th><th className="p-1">What</th><th className="p-1 text-right">Amount</th><th className="p-1 text-right">Interest</th></tr></thead>
        <tbody>{d.entries.map((e) => (
          <tr key={e.id} className="border-t border-slate-50"><td className="p-1">{e.on}</td><td className="p-1">{ENTRY_LABELS[e.kind]}</td><td className="p-1 text-right font-mono">{formatMoney(e.principal, d.currency)}</td><td className="p-1 text-right font-mono">{Number(e.interest) ? formatMoney(e.interest, d.currency) : ''}</td></tr>
        ))}</tbody>
      </table>
    </div>
  )
}

/** The three ways a loan's borrower can be reminded, each with what it means. */
function MethodChoice({ name, value, onChange, disabled, className = '' }: { name: string; value: ReminderMode; onChange: (m: ReminderMode) => void; disabled?: boolean; className?: string }) {
  return (
    <fieldset className={`space-y-1 ${className}`} disabled={disabled}>
      <legend className="text-xs text-slate-600 mb-1">Reminders</legend>
      {MODES.map((m) => (
        <label key={m} className="flex items-start gap-2 text-sm cursor-pointer">
          <input type="radio" name={name} value={m} checked={value === m} onChange={() => onChange(m)} className="mt-1" />
          <span><span className="block">{METHOD_LABEL[m]}</span><span className="block text-xs text-slate-500">{METHOD_HELP[m]}</span></span>
        </label>
      ))}
    </fieldset>
  )
}

/** The borrower's mobile and email; only what changed is sent, so an untouched email keeps its stop choice and links. */
function ContactForm({ d, saving, onSave }: { d: LendingDetail; saving: boolean; onSave: (body: { contact_phone?: string | null; contact_email?: string | null }) => void }) {
  const [phone, setPhone] = useState(d.contact_phone ?? '')
  const [email, setEmail] = useState(d.contact_email ?? '')
  const body: { contact_phone?: string | null; contact_email?: string | null } = {}
  if (phone.trim() !== (d.contact_phone ?? '')) body.contact_phone = phone.trim() || null
  if (email.trim() !== (d.contact_email ?? '')) body.contact_email = email.trim() || null
  return (
    <div className="flex flex-wrap items-center gap-2" aria-label="Borrower contacts">
      <input aria-label="Mobile" type="tel" inputMode="tel" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="+91 98765 43210" className={`${field} min-w-0 flex-1 basis-40`} />
      <input aria-label="Email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Their email" className={`${field} min-w-0 flex-1 basis-40`} />
      <button type="button" className={primary} disabled={saving || Object.keys(body).length === 0} onClick={() => onSave(body)}>Save</button>
    </div>
  )
}

/** Remind buttons (they open WhatsApp or the mail app with the message filled in) and the history of reminders. */
function Reminders({ d, canRecord, onChanged, onError }: { d: LendingDetail; canRecord: boolean; onChanged: () => void; onError: (e: unknown) => void }) {
  const [busy, setBusy] = useState(false)
  // the wa.me link, when the browser blocked the new tab, so the owner can tap it instead
  const [blocked, setBlocked] = useState<string | null>(null)
  const show = canRecord && !d.closed && d.reminder_mode !== 'off'
  const whatsapp = async (phone: string) => {
    // open the tab inside the click, before awaiting, or the browser blocks it as a popup
    const w = window.open('', '_blank')
    setBusy(true)
    setBlocked(null)
    try {
      const m = await wwApi.prepareReminder(d.id, 'whatsapp')
      if (w) { w.opener = null; w.location.href = waLink(phone, m.text) }
      else setBlocked(waLink(phone, m.text))
      onChanged()
    } catch (e) { w?.close(); onError(e) } finally { setBusy(false) }
  }
  const email = async (to: string) => {
    setBusy(true)
    try {
      const m = await wwApi.prepareReminder(d.id, 'email')
      window.location.href = mailtoLink(to, m.subject, m.text)
      onChanged()
    } catch (e) { onError(e) } finally { setBusy(false) }
  }
  return (
    <>
      {show && (d.contact_phone || d.contact_email) && (
        <div className="flex flex-wrap gap-2">
          {d.contact_phone && <button type="button" className={primary} disabled={busy} onClick={() => void whatsapp(d.contact_phone!)}>Remind on WhatsApp</button>}
          {d.contact_email && <button type="button" className={primary} disabled={busy} onClick={() => void email(d.contact_email!)}>Remind by email</button>}
        </div>
      )}
      {show && blocked && (
        <p className="text-xs text-slate-600" role="status">Your browser did not open WhatsApp. <a href={blocked} target="_blank" rel="noopener noreferrer" className="text-emerald-700 underline" onClick={() => setBlocked(null)}>Open the message in WhatsApp</a></p>
      )}
      {d.reminders.length > 0 && (
        <div className="space-y-1" aria-label="Reminders sent">
          <p className="text-xs text-slate-600">Reminders</p>
          <ul className="text-xs space-y-0.5">
            {d.reminders.map((r) => (
              <li key={r.id} className="flex flex-wrap gap-x-2">
                <span className="text-slate-500">{dayMonth(localToday(new Date(r.created_at)))}</span>
                <span>{r.channel === 'whatsapp' ? 'WhatsApp' : 'Email'}</span>
                <span className={r.status === 'failed' ? 'text-rose-600' : 'text-slate-600'}>{reminderLabel(r)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  )
}
