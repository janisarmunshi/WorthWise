import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AccountPicker } from '@/components/AccountPicker'
import { CurrencySelect } from '@/components/CurrencySelect'
import { useOrgKey } from '@/lib/store'
import { wwApi, type Account, type Project, type Transaction } from '@/lib/api'
import { errorText } from '@/lib/errors'
import { formatMoney } from '@/lib/money'
import { rememberProject, toUnits } from '@/lib/txnForm'
import { transferAccounts } from '@/lib/transfer'
import {
  currencyTransferBody, currencyTransferProblem, rateSummary, totalLeaving, withAccount,
  type CurrencyTransferState, type TransferSideState,
} from '@/lib/currencyTransfer'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5'

interface Props {
  mode: 'new' | 'correct'
  initial: CurrencyTransferState
  /** A receipt already chosen in the ordinary form. */
  initialFile?: File | null
  /** Either half of the transfer being corrected. */
  txnId?: string
  projects: Project[]
  accounts: Account[]
  onSaved: (t: Transaction, warning?: string) => void
  onCancel: (typed: CurrencyTransferState, file: File | null) => void
}

/** Money that leaves in one currency and arrives in another: one form, saved as two linked entries. */
export function CurrencyTransferForm({ mode, initial, initialFile = null, txnId, projects, accounts, onSaved, onCancel }: Props) {
  const qc = useQueryClient()
  const k = useOrgKey()
  const [s, setS] = useState(initial)
  const [file, setFile] = useState<File | null>(initialFile)
  const [error, setError] = useState<string | null>(null)
  const set = (patch: Partial<CurrencyTransferState>) => setS((x) => ({ ...x, ...patch }))
  const setSide = (side: 'sent' | 'arrived', patch: Partial<TransferSideState>) => setS((x) => ({ ...x, [side]: { ...x[side], ...patch } }))

  const payees = useQuery({ queryKey: k('payees'), queryFn: wwApi.listPayees })
  const [from, to] = [s.sent.currency, s.arrived.currency]
  const day = useQuery({
    queryKey: k('day-rate', from, to, s.date),
    queryFn: () => wwApi.dayRate(from, to, s.date),
    enabled: !!from && !!to && from !== to && !!s.date,
    retry: false,
  })

  const save = useMutation({
    mutationFn: async () => {
      const body = currencyTransferBody(s)
      const done = mode === 'correct' && txnId ? await wwApi.correctCurrencyTransfer(txnId, body) : await wwApi.createCurrencyTransfer(body)
      let t = done.sent
      let warning: string | undefined
      if (file) {
        try {
          t = await wwApi.uploadAttachment(t.id, file)
        } catch (e) {
          warning = `Saved, but the attachment was not uploaded: ${errorText(e, 'upload failed')}`
        }
      }
      return { t, warning }
    },
    onSuccess: ({ t, warning }) => {
      if (mode === 'new') rememberProject(s.sent.project_id)
      for (const key of ['transaction', 'transactions', 'accounts', 'ledger']) void qc.invalidateQueries({ queryKey: k(key) })
      onSaved(t, warning)
    },
    onError: (e) => setError(errorText(e, 'Could not save the transfer.')),
  })

  const problem = currencyTransferProblem(s)
  const canSubmit = problem === null && !save.isPending
  const submit = () => { if (canSubmit) { setError(null); save.mutate() } }
  // wait for the day's rate rather than first saying there is none
  const summary = day.isLoading || day.isError ? null : rateSummary(s, day.data ?? null)
  const nameOf = (id: string) => projects.find((p) => p.id === id)?.name ?? 'the other project'

  const side = (key: 'sent' | 'arrived') => {
    const x = s[key]
    const sent = key === 'sent'
    const fixed = !!accounts.find((a) => a.id === x.account_id)?.currency
    return (
      <fieldset className="rounded-lg border border-slate-200 p-3 space-y-2 min-w-0">
        <legend className="px-1 text-sm font-medium">{sent ? 'Money leaves' : 'Money arrives'}</legend>
        <div className="block text-xs text-slate-600">
          Account
          <div className="mt-1">
            <AccountPicker label={sent ? 'Account the money leaves' : 'Account the money arrives in'} value={x.account_id} accounts={transferAccounts(accounts)} onChange={(id) => setS((v) => ({ ...v, [key]: withAccount(v[key], id, accounts) }))} />
          </div>
        </div>
        <div className="block text-xs text-slate-600">
          {sent ? 'Amount sent' : 'Amount that arrived'}
          <span className="mt-1 flex gap-2">
            {fixed ? (
              <span className="self-center text-sm font-medium text-slate-700 w-12">{x.currency}</span>
            ) : (
              <CurrencySelect value={x.currency} onChange={(currency) => setSide(key, { currency })} title={sent ? 'Currency sent' : 'Currency that arrived'} className={`${field} w-24`} />
            )}
            <input aria-label={sent ? 'Amount sent' : 'Amount that arrived'} value={x.amount} inputMode="decimal" onFocus={(e) => e.target.select()} onChange={(e) => setSide(key, { amount: e.target.value })} className={`${field} flex-1 min-w-0 text-right`} />
          </span>
        </div>
        {sent && (
          <label className="block text-xs text-slate-600">
            Fee, if any{from ? ` (${from}, on top)` : ''}
            <input value={s.fee} inputMode="decimal" onFocus={(e) => e.target.select()} onChange={(e) => set({ fee: e.target.value })} className={`${field} mt-1 w-full text-right`} />
          </label>
        )}
        <label className="block text-xs text-slate-600">
          Project
          <select value={x.project_id} onChange={(e) => setSide(key, { project_id: e.target.value })} className={`${field} mt-1 w-full`}>
            {!projects.some((p) => p.id === x.project_id) && <option value={x.project_id}>{x.project_id ? '(archived project)' : 'Project…'}</option>}
            {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
      </fieldset>
    )
  }

  return (
    <form
      data-txn-form
      className="bg-white rounded-xl border border-slate-200 p-4"
      onSubmit={(e) => { e.preventDefault(); submit() }}
      onKeyDown={(e) => {
        // Enter in a box must not post the entry; Ctrl+Enter saves, as in the other forms
        if (e.key !== 'Enter' || (e.target as HTMLElement).tagName === 'TEXTAREA' || (e.target as HTMLElement).tagName === 'BUTTON') return
        e.preventDefault()
        if (e.ctrlKey || e.metaKey) submit()
      }}
    >
      <h2 className="font-semibold">{mode === 'correct' ? 'Correct transfer between currencies' : 'New transfer between currencies'}</h2>
      <p className="text-xs text-slate-500 mt-1 mb-3">
        {mode === 'correct'
          ? 'Saving voids both sides of the original transfer and posts this one in its place.'
          : 'Type what left one account and what arrived in the other. Both sides are saved together, and always as posted.'}
      </p>
      <div className="flex flex-wrap gap-2 mb-2">
        <input type="date" aria-label="Date" value={s.date} onChange={(e) => set({ date: e.target.value })} className={field} />
        <input aria-label="Description" value={s.description} onChange={(e) => set({ description: e.target.value })} placeholder="Description (optional)" className={`${field} flex-1 min-w-[12rem]`} />
      </div>
      {s.sent.project_id !== s.arrived.project_id && s.description.trim() && (
        <p className="text-xs text-amber-800 mb-2" role="note">
          This description is shown in both {nameOf(s.sent.project_id)} and {nameOf(s.arrived.project_id)}. Leave out anything people in only one of them should not see.
        </p>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        {side('sent')}
        {side('arrived')}
      </div>

      <div className="mt-3 space-y-1 text-sm" aria-live="polite">
        {toUnits(s.fee) > 0n && toUnits(s.sent.amount) > 0n && (
          <p>In all, <strong>{from} {formatMoney(totalLeaving(s), from)}</strong> leaves the account. The fee goes to Exchange loss and gain and counts as spending.</p>
        )}
        {summary && <p className="text-slate-600">{summary}</p>}
      </div>

      <details className="mt-3" open={!!(initial.payee_id || initial.reference_no || initial.notes || initialFile) || undefined}>
        <summary className="text-xs text-slate-600 cursor-pointer">Payee, reference, notes and receipt (kept with the money that left)</summary>
        <div className="mt-2 grid gap-2 sm:grid-cols-2">
          <select aria-label="Payee" value={s.payee_id} onChange={(e) => set({ payee_id: e.target.value })} className={field}>
            <option value="">Payee…</option>
            {payees.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <input aria-label="Reference number" value={s.reference_no} onChange={(e) => set({ reference_no: e.target.value })} placeholder="Reference no." maxLength={100} className={field} />
          <textarea aria-label="Notes" value={s.notes} onChange={(e) => set({ notes: e.target.value })} placeholder="Notes" rows={2} className={`${field} sm:col-span-2`} />
          <label className="text-xs text-slate-600 sm:col-span-2 flex items-center gap-2">
            Attachment
            <input type="file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="text-xs min-w-0" />
            {file && file === initialFile && <span className="truncate">{file.name}</span>}
          </label>
        </div>
      </details>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-slate-500" role="status">{problem ?? ''}</p>
        <div className="flex items-center gap-2 ml-auto">
          <button type="button" onClick={() => onCancel(s, file)} className="px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-100 rounded-lg">{mode === 'new' ? 'Back' : 'Cancel'}</button>
          <button type="submit" disabled={!canSubmit} title="Ctrl+Enter" className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm rounded-lg">
            {save.isPending ? 'Saving…' : mode === 'correct' ? 'Post correction' : 'Save transfer'}
          </button>
        </div>
      </div>
      {error && <p className="text-xs text-rose-600 mt-2" role="alert">{error}</p>}
    </form>
  )
}
