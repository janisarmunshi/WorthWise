import { InfoButton } from '@/components/InfoButton'
import { useMemo, useState, type KeyboardEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus, Trash2 } from 'lucide-react'
import { useOrgKey } from '@/lib/store'
import { wwApi, type Account, type Project, type Transaction } from '@/lib/api'
import { AccountPicker } from '@/components/AccountPicker'
import { formatMoney } from '@/lib/money'
import { errorText } from '@/lib/errors'
import { CurrencySelect } from '@/components/CurrencySelect'
import { RepeatPanel } from '@/components/RepeatPanel'
import { CurrencyTransferForm } from '@/components/CurrencyTransferForm'
import { transferAccounts, transferCurrency, transferDescription, transferProblem } from '@/lib/transfer'
import { changesCurrency, newCurrencyTransfer, type CurrencyTransferState } from '@/lib/currencyTransfer'
import {
  advanceAllowed, advanceMonths, clearSecondary, emptyForm, keepAdvanceMonth, emptyRow, formFromTemplate, formTotals, nextDirection, rebalance, rememberProject, rowTotal, secondaryTotals,
  secondaryAllowed, secondaryAtRisk, secondaryInvalid, sendableForm, secondaryUneven, startProject, templateLines, toBody, toUnits, unitsToString,
  type FormState,
} from '@/lib/txnForm'

export type FormMode = 'new' | 'edit' | 'correct'

// kept here so the existing imports keep working; it lives in lib/errors
export { errorText }

/** Moves focus to the next field in the same form (document order). */
export function focusNext(current: HTMLElement) {
  const root = current.closest('[data-txn-form]') ?? document
  const fields = Array.from(root.querySelectorAll<HTMLInputElement | HTMLSelectElement>('input, select')).filter(
    (node) => !node.disabled && node.type !== 'file',
  )
  const idx = fields.indexOf(current as HTMLInputElement)
  if (idx >= 0 && idx < fields.length - 1) fields[idx + 1].focus()
}

/** Enter acts as Tab; Ctrl+Enter is left for the form's save shortcut. */
function enterAsTab(e: KeyboardEvent<HTMLInputElement | HTMLSelectElement>) {
  if (e.key !== 'Enter' || e.ctrlKey || e.metaKey) return
  e.preventDefault()
  focusNext(e.currentTarget)
}

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5'
const cell = 'text-xs border border-slate-300 rounded px-1 py-1'

interface Props {
  mode: FormMode
  initial?: FormState
  /** The entry being edited or corrected. */
  txnId?: string
  projects: Project[]
  accounts: Account[]
  onSaved: (t: Transaction, warning?: string) => void
  onCancel?: () => void
  /** Auditor: journal entries only (the accounts passed in leave out cash and bank). */
  journalOnly?: boolean
}

export function TransactionForm({ mode, initial, txnId, projects, accounts, onSaved, onCancel, journalOnly = false }: Props) {
  const qc = useQueryClient()
  const k = useOrgKey()
  const [f, setF] = useState<FormState>(
    () => {
      if (initial) return initial
      const p = startProject(projects)
      return emptyForm(p?.id ?? '', p?.base_currency ?? '')
    },
  )
  const [error, setError] = useState<string | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [newPayee, setNewPayee] = useState('')
  const [templateName, setTemplateName] = useState<string | null>(null)
  const [repeating, setRepeating] = useState(false)
  const [kind, setKind] = useState<'entry' | 'transfer'>('entry')
  const [repeated, setRepeated] = useState<string | null>(null)
  // set while money is moving between two currencies: that has its own form
  const [carried, setCarried] = useState<File | null>(null)
  const [exchange, setExchange] = useState<CurrencyTransferState | null>(null)

  const payees = useQuery({ queryKey: k('payees'), queryFn: wwApi.listPayees })
  const templates = useQuery({ queryKey: k('templates'), queryFn: wwApi.listTemplates })

  // only members with access to the project's full amounts may enter a secondary part; the list
  // with archived projects is used so an entry in an archived project keeps its access
  const allProjects = useQuery({ queryKey: k('projects', 'all'), queryFn: wwApi.listAllProjects })
  const secondaryOn = secondaryAllowed(f.project_id, projects, allProjects.data)
  // an edit or correction that would lose the entry's secondary part is blocked, never cleared
  const secondaryLost = secondaryAtRisk(mode, initial, secondaryOn)
  const totals = useMemo(() => formTotals(f.lines), [f.lines])
  const secondary = useMemo(() => secondaryTotals(f.lines), [f.lines])
  const uneven = secondaryOn && secondaryUneven(f.lines)
  const badSecondary = secondaryOn && secondaryInvalid(f.lines)
  const set = (patch: Partial<FormState>) => setF((s) => ({ ...s, ...patch }))
  const setRow = (i: number, patch: Partial<FormState['lines'][number]>) =>
    setF((s) => ({ ...s, lines: s.lines.map((x, j) => (j === i ? { ...x, ...patch } : x)) }))
  /** A typed amount is the user's own; whatever is left over moves to another line. */
  const setPrimary = (key: string, primary: string) =>
    setF((s) => ({ ...s, lines: rebalance(s.lines.map((x) => (x.key === key ? { ...x, primary, auto: false } : x)), key) }))
  const setSecondary = (key: string, secondary: string) =>
    setF((s) => ({ ...s, lines: rebalance(s.lines.map((x) => (x.key === key ? { ...x, secondary, autoSecondary: false } : x)), key) }))
  const setDirection = (key: string, direction: 'debit' | 'credit') =>
    setF((s) => ({ ...s, lines: rebalance(s.lines.map((x) => (x.key === key ? { ...x, direction } : x))) }))

  const addPayee = useMutation({
    mutationFn: () => wwApi.createPayee(newPayee.trim()),
    onSuccess: (p) => {
      void qc.invalidateQueries({ queryKey: k('payees') })
      set({ payee_id: p.id })
      setNewPayee('')
    },
    onError: (e) => setError(errorText(e, 'Could not add the payee.')),
  })

  const saveTemplate = useMutation({
    mutationFn: (name: string) => {
      const lines = templateLines(f.lines)
      if (!lines.length) return Promise.reject(new Error('no account'))
      return wwApi.createTemplate({
        name,
        project_id: f.project_id || null,
        description: f.description.trim() || null,
        payee_id: f.payee_id || null,
        lines,
      })
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: k('templates') })
      setTemplateName(null)
    },
    onError: (e) => setError(e instanceof Error && e.message === 'no account' ? 'Pick at least one account before saving a template.' : errorText(e, 'Could not save the template.')),
  })

  const save = useMutation({
    mutationFn: async (status: 'draft' | 'posted') => {
      const body = { ...toBody(eff, status), ...(showAdvance ? {} : { advance_month: null }) }
      let t: Transaction
      if (mode === 'correct' && txnId) t = await wwApi.correctTransaction(txnId, body)
      else if (mode === 'edit' && txnId) {
        t = await wwApi.updateTransaction(txnId, body)
        if (status === 'posted') t = await wwApi.postTransaction(txnId)
      } else t = await wwApi.createTransaction(body)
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
      setError(null)
      setFile(null)
      if (mode === 'new') {
        rememberProject(f.project_id)
        setF(emptyForm(f.project_id, f.currency))
      }
      void qc.invalidateQueries({ queryKey: k('transactions') })
      void qc.invalidateQueries({ queryKey: k('accounts') })
      void qc.invalidateQueries({ queryKey: k('ledger') })
      onSaved(t, warning)
    },
    onError: (e) => setError(errorText(e, 'Failed to save the transaction.')),
  })

  // a transfer is a two-line entry: the money leaves one account (credit) and arrives in another (debit)
  const toRow = f.lines.find((r) => r.direction === 'debit')
  const fromRow = f.lines.find((r) => r.direction === 'credit')
  const transferIn = { fromId: fromRow?.account_id ?? '', toId: toRow?.account_id ?? '', amount: toRow?.primary ?? '' }
  const transferIssue = kind === 'transfer' ? transferProblem(transferIn, accounts) : null
  const nameOf = (id: string) => accounts.find((a) => a.id === id)?.name ?? ''
  // without access nothing secondary is ever sent (the server would refuse it with 403)
  const sendable: FormState = sendableForm(f, secondaryOn, secondaryLost)
  const eff: FormState =
    kind === 'transfer' && !f.description.trim()
      ? { ...sendable, description: transferDescription(nameOf(transferIn.fromId), nameOf(transferIn.toId)) }
      : sendable
  // only an entry with an income or spending line can be in advance for a later month
  const showAdvance = kind === 'entry' && advanceAllowed(f.lines, accounts)
  const startTransfer = () => {
    setKind('transfer')
    setF((s) => {
      const d = s.lines.find((r) => r.direction === 'debit')
      const c = s.lines.find((r) => r.direction === 'credit')
      const primary = d?.primary || c?.primary || ''
      return { ...s, lines: [{ ...emptyRow('debit'), account_id: d?.account_id ?? '', primary }, { ...emptyRow('credit'), account_id: c?.account_id ?? '', primary }] }
    })
  }
  const startExchange = (fromId: string, toId: string) =>
    setExchange(newCurrencyTransfer(accounts, { ...f, fromId, toId, amount: transferIn.amount }))
  const pickTransfer = (side: 'from' | 'to', id: string) => {
    const [fromId, toId] = side === 'from' ? [id, transferIn.toId] : [transferIn.fromId, id]
    if (changesCurrency(accounts, fromId, toId)) return startExchange(fromId, toId)
    setF((s) => {
      const lines = s.lines.map((r) => (r.direction === (side === 'to' ? 'debit' : 'credit') ? { ...r, account_id: id } : r))
      const to = lines.find((r) => r.direction === 'debit')?.account_id ?? ''
      const from = lines.find((r) => r.direction === 'credit')?.account_id ?? ''
      return { ...s, lines, currency: transferCurrency(accounts, from, to) ?? s.currency }
    })
  }
  const setTransferAmount = (primary: string) => setF((s) => ({ ...s, lines: s.lines.map((r) => ({ ...r, primary, auto: false, secondary: '', autoSecondary: false })) }))

  const wantPosted = mode === 'correct' || f.status === 'posted'
  const canSubmit = !save.isPending && !!f.currency && !(wantPosted && !totals.balanced) && !uneven && !badSecondary && !secondaryLost && transferIssue === null
  const projectCurrency = projects.find((p) => p.id === f.project_id)?.base_currency ?? ''
  const submit = () => {
    if (canSubmit) save.mutate(wantPosted ? 'posted' : 'draft')
  }

  if (exchange) {
    return (
      <CurrencyTransferForm
        mode="new"
        initial={exchange}
        initialFile={file}
        projects={projects}
        accounts={accounts}
        onCancel={(typed, receipt) => {
          // keep what still fits an entry in one currency
          setExchange(null)
          setFile(receipt)
          setCarried(receipt)
          set({ date: typed.date, description: typed.description, notes: typed.notes, payee_id: typed.payee_id, reference_no: typed.reference_no })
          setTransferAmount(typed.sent.amount)
        }}
        onSaved={(t, warning) => {
          setExchange(null)
          setFile(null)
          setKind('entry')
          setF(emptyForm(f.project_id, f.currency))
          onSaved(t, warning)
        }}
      />
    )
  }

  const title = mode === 'new' ? 'New transaction' : mode === 'edit' ? 'Edit draft' : 'Correct transaction'
  const money = (u: bigint) => formatMoney(unitsToString(u), f.currency)

  return (
    <div
      data-txn-form
      className="bg-white rounded-xl border border-slate-200 p-4"
      onKeyDown={(e) => {
        if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); submit() }
      }}
    >
      {journalOnly && (
        <p className="mb-3 text-xs text-slate-500">You post journal entries only, so cash and bank accounts are not offered.</p>
      )}
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-3">
          <h2 className="font-semibold">{kind === 'transfer' ? 'New transfer' : title}</h2>
          {mode === 'new' && !journalOnly && (
            <div role="group" aria-label="Kind of entry" className="inline-flex rounded-lg border border-slate-300 overflow-hidden text-xs">
              <button type="button" aria-pressed={kind === 'entry'} onClick={() => setKind('entry')} className={`px-2.5 py-1 ${kind === 'entry' ? 'bg-emerald-600 text-white' : 'text-slate-600 hover:bg-slate-100'}`}>Transaction</button>
              <button type="button" aria-pressed={kind === 'transfer'} onClick={startTransfer} className={`px-2.5 py-1 ${kind === 'transfer' ? 'bg-emerald-600 text-white' : 'text-slate-600 hover:bg-slate-100'}`}>Transfer</button>
            </div>
          )}
        </div>
        {mode === 'new' && (templates.data?.length ?? 0) > 0 && (
          <select
            value=""
            onChange={(e) => {
              const t = templates.data?.find((x) => x.id === e.target.value)
              if (t) {
                setF((s) => {
                  const pid = t.project_id ?? s.project_id
                  return { ...formFromTemplate(t), project_id: pid, currency: projects.find((p) => p.id === pid)?.base_currency ?? s.currency }
                })
              }
            }}
            className={field}
          >
            <option value="">Use template…</option>
            {templates.data?.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
          </select>
        )}
      </div>
      {mode === 'correct' && (
        <p className="text-xs text-slate-500 mb-3">
          Saving voids the original entry and posts this one in its place.
        </p>
      )}

      <div className="flex flex-wrap gap-2 mb-3">
        <select
          value={f.project_id}
          disabled={mode !== 'new'}
          onKeyDown={enterAsTab}
          onChange={(e) => {
            rememberProject(e.target.value)
            const p = projects.find((x) => x.id === e.target.value)
            setF((s) => ({
              ...s,
              project_id: e.target.value,
              currency: p?.base_currency ?? s.currency,
              // a project without access keeps Secondary at 0
              lines: p?.full_amounts === true ? s.lines : rebalance(clearSecondary(s.lines)),
            }))
          }}
          className={field}
        >
          {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
        <InfoButton id="field.project" className="self-center" />
        <input type="date" value={f.date} onKeyDown={enterAsTab} onChange={(e) => set({ date: e.target.value, advance_month: keepAdvanceMonth(f.advance_month, e.target.value) })} className={field} />
        <CurrencySelect value={f.currency} onKeyDown={enterAsTab} onChange={(currency) => set({ currency })} title="Transaction currency" className={`${field} max-w-[10rem]`} />
        {mode !== 'correct' && (
          <select value={f.status} onKeyDown={enterAsTab} onChange={(e) => set({ status: e.target.value as 'draft' | 'posted' })} className={field}>
            <option value="posted">posted</option>
            <option value="draft">draft</option>
          </select>
        )}
      </div>

      {showAdvance && (
        <div className="flex flex-wrap items-center gap-2 mb-2 text-sm">
          <label className="flex items-center gap-2">
            <span className="text-slate-600">In advance for</span>
            <select aria-label="In advance for" value={f.advance_month} onKeyDown={enterAsTab} onChange={(e) => set({ advance_month: e.target.value })} className={field}>
              <option value="">Not in advance</option>
              {advanceMonths(f.date).map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
            </select>
          </label>
          <InfoButton id="txn.advance" className="self-center" />
          {f.advance_month && <span className="text-xs text-slate-500">On the 1st of that month the app moves it into the income or spending account.</span>}
        </div>
      )}

      {projectCurrency && f.currency && f.currency !== projectCurrency && (
        <p className="text-xs text-slate-500 mb-2">
          Converted to {projectCurrency} with the exchange rate valid on the entry date, and kept when posted.
        </p>
      )}

      <input value={f.description} onKeyDown={enterAsTab} onChange={(e) => set({ description: e.target.value })} placeholder="Description" className={`w-full ${field} mb-2`} />

      <div className="grid gap-2 sm:grid-cols-2 mb-2">
        <div className="flex gap-1">
          <select value={f.payee_id} onKeyDown={enterAsTab} onChange={(e) => set({ payee_id: e.target.value })} className={`${field} flex-1 min-w-0`}>
            <option value="">Payee…</option>
            {payees.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <input
            value={newPayee}
            onChange={(e) => setNewPayee(e.target.value)}
            onKeyDown={(e) => {
              if (e.key !== 'Enter' || e.ctrlKey || e.metaKey) return
              e.preventDefault()
              if (newPayee.trim()) addPayee.mutate()
              else focusNext(e.currentTarget)
            }}
            placeholder="new payee"
            className={`${field} w-28`}
          />
          <button type="button" disabled={!newPayee.trim() || addPayee.isPending} onClick={() => addPayee.mutate()} className="text-xs text-emerald-700 disabled:opacity-40">add</button>
        </div>
        <input value={f.reference_no} onKeyDown={enterAsTab} onChange={(e) => set({ reference_no: e.target.value })} placeholder="Reference no." maxLength={100} className={field} />
      </div>
      <textarea value={f.notes} onChange={(e) => set({ notes: e.target.value })} placeholder="Notes" rows={2} className={`w-full ${field} mb-3`} />

      {kind === 'transfer' ? (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="w-14 text-xs text-slate-600">From</span>
            <div className="flex-1 min-w-[12rem]">
              <AccountPicker label="From account" value={transferIn.fromId} accounts={transferAccounts(accounts)} onChange={(id) => pickTransfer('from', id)} onEnter={focusNext} />
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="w-14 text-xs text-slate-600">To</span>
            <div className="flex-1 min-w-[12rem]">
              <AccountPicker label="To account" value={transferIn.toId} accounts={transferAccounts(accounts)} onChange={(id) => pickTransfer('to', id)} onEnter={focusNext} />
            </div>
          </div>
          <label className="flex flex-wrap items-center gap-2 text-sm">
            <span className="w-14 text-xs text-slate-600">Amount</span>
            <input aria-label="Transfer amount" value={transferIn.amount} inputMode="decimal" onKeyDown={enterAsTab} onFocus={(e) => e.target.select()} onChange={(e) => setTransferAmount(e.target.value)} placeholder="amount" className={`${field} w-40 text-right`} />
          </label>
          <button type="button" onClick={() => startExchange(transferIn.fromId, transferIn.toId)} className="text-xs text-emerald-700 hover:underline">It arrives in another currency</button>
          {transferIssue && (transferIn.fromId || transferIn.toId) && <p className="text-xs text-slate-500" role="status">{transferIssue}</p>}
        </div>
      ) : (
      <div className="space-y-2">
        {/* column names for wider screens; on a phone the placeholders name the boxes */}
        <div aria-hidden="true" className="hidden sm:flex gap-1.5 text-[11px] uppercase tracking-wide text-slate-400">
          <span className="flex-1" />
          <span className="w-12" />
          <span className="w-24 text-right">Primary</span>
          <span className="inline-flex w-24 items-center justify-end gap-1">Secondary <InfoButton id="field.secondary" align="right" /></span>
          <span className="w-24 text-right">Total</span>
          <span className="w-24 xl:w-36" />
          <span className="w-6" />
        </div>
        {f.lines.map((r, i) => (
          // on a phone the account takes its own row and the figures wrap beneath it
          <div key={r.key} className="flex flex-wrap sm:flex-nowrap gap-1.5 items-center pb-2 sm:pb-0 border-b border-slate-100 sm:border-0 last:border-0">
            <div className="basis-full sm:basis-auto sm:flex-1 min-w-0">
              <AccountPicker label={`Account, line ${i + 1}`} value={r.account_id} accounts={accounts} onChange={(id) => setRow(i, { account_id: id })} onEnter={focusNext} />
            </div>
            <select aria-label={`Debit or credit, line ${i + 1}`} value={r.direction} onKeyDown={enterAsTab} onChange={(e) => setDirection(r.key, e.target.value as 'debit' | 'credit')} className={`${cell} w-12`}>
              <option value="debit">Dr</option>
              <option value="credit">Cr</option>
            </select>
            <input aria-label={`Primary amount, line ${i + 1}`} value={r.primary} inputMode="decimal" onKeyDown={enterAsTab} onFocus={(e) => e.target.select()} onChange={(e) => setPrimary(r.key, e.target.value)} placeholder="primary" className={`${cell} w-[4.5rem] sm:w-24 text-right`} />
            <input
              aria-label={`Secondary amount, line ${i + 1}`}
              value={secondaryOn || secondaryLost ? r.secondary : '0'}
              disabled={!secondaryOn}
              title={secondaryOn ? undefined : 'You cannot enter secondary amounts in this project'}
              inputMode="decimal"
              onKeyDown={enterAsTab}
              onFocus={(e) => e.target.select()}
              onChange={(e) => setSecondary(r.key, e.target.value)}
              placeholder="secondary"
              className={`${cell} w-[4.5rem] sm:w-24 text-right disabled:bg-slate-100 disabled:text-slate-400 disabled:border-slate-200 disabled:cursor-not-allowed`}
            />
            <span className="w-[4.5rem] sm:w-24 text-right text-xs font-mono text-slate-600 truncate" title="Line total: primary + secondary">
              <span className="sr-only">Total, line {i + 1}: </span>
              {/* on a phone there are no column names: the = marks the line total */}
              <span aria-hidden="true" className="sm:hidden text-slate-400">= </span>
              {formatMoney(secondaryOn || secondaryLost ? rowTotal(r) : unitsToString(toUnits(r.primary)), f.currency)}
            </span>
            <input aria-label={`Memo, line ${i + 1}`} value={r.memo} onKeyDown={enterAsTab} onChange={(e) => setRow(i, { memo: e.target.value })} placeholder="memo" maxLength={500} className={`${cell} flex-1 min-w-[8rem] sm:min-w-0 sm:flex-none sm:w-24 xl:w-36`} />
            <button type="button" onClick={() => setF((s) => ({ ...s, lines: rebalance(s.lines.filter((_, j) => j !== i)) }))} aria-label={`Remove line ${i + 1}`} title="Remove line" className="p-2 -m-1 text-slate-400 hover:text-rose-500"><Trash2 className="h-4 w-4" /></button>
          </div>
        ))}
      </div>
      )}
      {kind === 'entry' && (
        <button type="button" onClick={() => setF((s) => ({ ...s, lines: rebalance([...s.lines, emptyRow(nextDirection(s.lines))]) }))} className="mt-2 text-xs text-emerald-700 flex items-center gap-1"><Plus className="h-3 w-3" />add line</button>
      )}

      {secondaryLost && (
        <p className="mt-2 text-xs text-rose-600" role="alert">
          This entry has a secondary part, but your access to its project could not be confirmed. It cannot be saved here, so the secondary part is not lost.
        </p>
      )}
      {kind === 'entry' && badSecondary && (
        <p className="mt-2 text-xs text-rose-600" role="status">Enter a valid secondary amount.</p>
      )}
      {kind === 'entry' && uneven && (
        <p className="mt-2 text-xs text-rose-600" role="status">Secondary amounts must be the same on both sides.</p>
      )}

      <div className="mt-3 flex items-center gap-2 text-xs text-slate-600">
        <label className="flex items-center gap-2">
          Attachment
          <input type="file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="text-xs" />
          {/* a receipt carried back from the two-currency form: the box itself cannot show it */}
          {file && carried === file && <span className="truncate">{file.name}</span>}
        </label>
      </div>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-sm">
        <div className="text-xs">
          <table className="font-mono text-slate-600">
            <thead className="font-sans text-[11px] uppercase tracking-wide text-slate-400">
              <tr><th className="pr-3 text-left font-normal"><span className="sr-only">Side</span></th><th className="pr-3 text-right font-normal">Primary</th><th className="pr-3 text-right font-normal">Secondary</th><th className="text-right font-normal">Total</th></tr>
            </thead>
            <tbody>
              {(['debit', 'credit'] as const).map((side) => (
                <tr key={side}>
                  <th scope="row" className="pr-3 text-left font-sans font-normal">{side === 'debit' ? 'Dr' : 'Cr'}</th>
                  <td className="pr-3 text-right">{money(totals[side])}</td>
                  <td className="pr-3 text-right">{money(secondaryOn ? secondary[side] : 0n)}</td>
                  <td className="text-right">{money(totals[side] + (secondaryOn ? secondary[side] : 0n))}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <span className={totals.balanced && !uneven ? 'text-emerald-600' : 'text-slate-500'}>
            {totals.balanced && !uneven ? 'balanced' : wantPosted && !totals.balanced ? '(must balance)' : ''}
          </span>
        </div>
        <div className="flex items-center gap-2">
          {onCancel && <button type="button" onClick={onCancel} className="px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-100 rounded-lg">Cancel</button>}
          {mode === 'new' && !repeating && (
            <button type="button" onClick={() => { setRepeated(null); setRepeating(true) }} className="text-xs text-slate-600 hover:text-slate-900">Repeat…</button>
          )}
          {templateName === null ? (
            <button type="button" onClick={() => setTemplateName(f.description)} className="text-xs text-slate-600 hover:text-slate-900">Save as template</button>
          ) : (
            <span className="flex items-center gap-1">
              <input
                autoFocus
                value={templateName}
                onChange={(e) => setTemplateName(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); if (templateName.trim()) saveTemplate.mutate(templateName.trim()) }
                  if (e.key === 'Escape') setTemplateName(null)
                }}
                placeholder="Template name"
                className={`${cell} w-32`}
              />
              <button type="button" disabled={!templateName.trim() || saveTemplate.isPending} onClick={() => saveTemplate.mutate(templateName.trim())} className="text-xs text-emerald-700 disabled:opacity-40">save</button>
            </span>
          )}
          <button
            type="button"
            disabled={!canSubmit}
            onClick={submit}
            title="Ctrl+Enter"
            className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm rounded-lg"
          >
            {save.isPending ? 'Saving…' : mode === 'correct' ? 'Post correction' : 'Save'}
          </button>
        </div>
      </div>
      {error && <p className="text-xs text-rose-600 mt-2">{error}</p>}
      {repeated && <p className="text-xs text-emerald-700 mt-2" role="status">{repeated}</p>}
      {mode === 'new' && repeating && (
        <RepeatPanel
          form={eff}
          onClose={() => setRepeating(false)}
          onDone={(message) => {
            setRepeating(false)
            setRepeated(message)
            setF(emptyForm(f.project_id, f.currency))
          }}
        />
      )}
    </div>
  )
}
