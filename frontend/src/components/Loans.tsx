import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useOrgKey, useSession } from '@/lib/store'
import { recordAccess } from '@/lib/permissions'
import { wwApi, type LoanDetail } from '@/lib/api'
import { formatMoney } from '@/lib/money'
import { localToday } from '@/lib/dates'
import { CurrencySelect } from '@/components/CurrencySelect'
import { errorText } from '@/components/TransactionForm'
import { loanBody, loanProblem, repaidPercent, type LoanForm } from '@/lib/loans'
import { normalizeAmount } from '@/lib/txnForm'
import { MoneyLent } from '@/components/MoneyLent'
import { accountLabel } from '@/lib/accounts'
import { scrollToRecord, useOpenRecord } from '@/lib/openRecord'
import { InfoButton } from '@/components/InfoButton'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5'
const primary = 'px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm rounded-lg'
const BLANK: LoanForm = { name: '', lender: '', projectId: '', currency: '', principal: '', rate: '', months: '', firstDue: '', emi: '', loanAccountId: '', interestAccountId: '', payAccountId: '', disbursedOn: '' }

export function Loans() {
  const qc = useQueryClient()
  const k = useOrgKey()
  const loans = useQuery({ queryKey: k('loans'), queryFn: wwApi.listLoans })
  const accounts = useQuery({ queryKey: k('accounts'), queryFn: wwApi.listAccounts })
  const projects = useQuery({ queryKey: k('projects'), queryFn: wwApi.listProjects })
  const { canRecord } = recordAccess(useSession((s) => s.permissions))
  const [adding, setAdding] = useState(false)
  const [open, setOpen] = useState<string | null>(null)
  // a record opened from search: take the request meant for this screen
  const openRequest = useOpenRecord((s) => s.request)
  const takeOpen = useOpenRecord((s) => s.take)
  useEffect(() => {
    const r = takeOpen('loan')
    if (r) { setOpen(r.id); scrollToRecord(r.id) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [openRequest])
  const [form, setForm] = useState<LoanForm>(BLANK)
  const [error, setError] = useState<string | null>(null)
  const set = (patch: Partial<LoanForm>) => setForm((f) => ({ ...f, ...patch }))

  const refresh = () => {
    for (const key of ['loans', 'loan', 'accounts', 'transactions', 'recurring']) void qc.invalidateQueries({ queryKey: k(key) })
  }
  const fail = (e: unknown) => setError(errorText(e, 'That did not work.'))

  const accs = accounts.data ?? []
  const liabilities = accs.filter((a) => a.is_active && !a.is_heading && a.type === 'liability')
  const interests = accs.filter((a) => a.is_active && !a.is_heading && a.type === 'expense')
  const payFrom = accs.filter((a) => a.is_active && !a.is_heading && (a.type === 'asset' || a.type === 'liability'))
  const problem = loanProblem(form)

  const create = useMutation({
    mutationFn: async () => {
      let loanAcc = form.loanAccountId
      let interestAcc = form.interestAccountId
      if (!loanAcc) {
        // the server files it under the Loans heading (codes are hidden from some members)
        loanAcc = (await wwApi.createAccount({ name: form.name.trim(), under: 'loans', currency: form.currency })).id
      }
      if (!interestAcc) {
        interestAcc = (await wwApi.createAccount({ name: `${form.name.trim()} interest`, under: 'loan_interest' })).id
      }
      return wwApi.createLoan(loanBody(form, loanAcc, interestAcc))
    },
    onSuccess: (l) => { setError(null); setAdding(false); setForm(BLANK); setOpen(l.id); refresh() },
    onError: fail,
  })

  const rows = loans.data ?? []
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-semibold">Loans</h2>
          <p className="text-xs text-slate-500">Loans you are repaying. Each installment is posted on its date as principal plus interest.</p>
        </div>
        {canRecord && !adding && <button type="button" className={primary} onClick={() => { setAdding(true); setError(null) }}>Add a loan</button>}
      </div>
      {error && <p className="text-sm text-rose-600" role="alert">{error}</p>}

      {canRecord && adding && (
        <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-2" aria-label="New loan">
          <div className="grid gap-2 sm:grid-cols-2">
            <input aria-label="Loan name" value={form.name} onChange={(e) => set({ name: e.target.value })} placeholder="Name, e.g. Car loan" className={field} />
            <input aria-label="Lender" value={form.lender} onChange={(e) => set({ lender: e.target.value })} placeholder="Lender (optional)" className={field} />
            <select aria-label="Project" value={form.projectId} onChange={(e) => { const p = projects.data?.find((x) => x.id === e.target.value); set({ projectId: e.target.value, currency: form.currency || p?.base_currency || '' }) }} className={`${field} bg-white`}>
              <option value="">Project…</option>
              {(projects.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
            <CurrencySelect value={form.currency} onChange={(c) => set({ currency: c })} title="Loan currency" />
            <input aria-label="Amount still owed" inputMode="decimal" value={form.principal} onChange={(e) => set({ principal: e.target.value })} placeholder="Amount still owed" className={`${field} text-right`} />
            <input aria-label="Yearly interest rate" inputMode="decimal" value={form.rate} onChange={(e) => set({ rate: e.target.value })} placeholder="Interest % a year" className={`${field} text-right`} />
            <input aria-label="Months left" inputMode="numeric" value={form.months} onChange={(e) => set({ months: e.target.value })} placeholder="Monthly installments left" className={`${field} text-right`} />
            <label className="flex items-center gap-2 text-sm">Next installment
              <input aria-label="Next installment date" type="date" value={form.firstDue} onChange={(e) => set({ firstDue: e.target.value })} className={field} />
            </label>
            <input aria-label="EMI" inputMode="decimal" value={form.emi} onChange={(e) => set({ emi: e.target.value })} placeholder="EMI (blank: worked out for you)" className={`${field} text-right`} />
            <select aria-label="Pay from" value={form.payAccountId} onChange={(e) => set({ payAccountId: e.target.value })} className={`${field} bg-white`}>
              <option value="">Paid from…</option>
              {payFrom.map((a) => <option key={a.id} value={a.id}>{accountLabel(a)}</option>)}
            </select>
            <select aria-label="Loan account" value={form.loanAccountId} onChange={(e) => set({ loanAccountId: e.target.value })} className={`${field} bg-white`}>
              <option value="">Loan account: create one for me</option>
              {liabilities.map((a) => <option key={a.id} value={a.id}>{accountLabel(a)}</option>)}
            </select>
            <select aria-label="Interest account" value={form.interestAccountId} onChange={(e) => set({ interestAccountId: e.target.value })} className={`${field} bg-white`}>
              <option value="">Interest account: create one for me</option>
              {interests.map((a) => <option key={a.id} value={a.id}>{accountLabel(a)}</option>)}
            </select>
            <label className="flex items-center gap-2 text-sm sm:col-span-2">Money received on
              <input aria-label="Money received on" type="date" value={form.disbursedOn} onChange={(e) => set({ disbursedOn: e.target.value })} className={field} />
              <span className="text-xs text-slate-500">Fill in for a loan taken now. Leave blank if it is already in your books.</span>
            </label>
          </div>
          {problem && <p className="text-xs text-slate-500" role="status">{problem}</p>}
          <div className="flex justify-end gap-2">
            <button type="button" className="text-sm px-3 py-1.5 text-slate-500" onClick={() => setAdding(false)}>Cancel</button>
            <button type="button" className={primary} disabled={problem !== null || create.isPending} onClick={() => { setError(null); create.mutate() }}>{create.isPending ? 'Saving…' : 'Save loan'}</button>
          </div>
        </section>
      )}

      {loans.isSuccess && rows.length === 0 && !adding && (
        <p className="text-sm text-slate-500 bg-white border border-slate-200 rounded-xl p-4">{canRecord ? <>No loans yet. Choose <b>Add a loan</b> to set up its schedule.</> : 'No loans.'}</p>
      )}
      <ul className="space-y-2">
        {rows.map((l) => (
          <li data-record-id={l.id} key={l.id} className="bg-white rounded-xl border border-slate-200 p-3">
            <button type="button" className="w-full text-left" onClick={() => setOpen(open === l.id ? null : l.id)} aria-expanded={open === l.id}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="font-medium">{l.name}</span>
                  <span className="ml-2 text-xs text-slate-500">{l.lender ? `${l.lender} · ` : ''}{Number(l.annual_rate)}% · EMI {formatMoney(l.emi, l.currency)}</span>
                </div>
                <span className="font-mono">{formatMoney(l.outstanding, l.currency)} <span className="text-xs text-slate-500">owed</span></span>
              </div>
              <div className="h-1.5 rounded bg-slate-100 mt-2" aria-hidden="true"><div className="h-1.5 rounded bg-emerald-500" style={{ width: `${repaidPercent(l.principal, l.outstanding)}%` }} /></div>
              <p className="text-xs text-slate-500 mt-1">
                {l.paid_installments} paid, {l.remaining_installments} to go{l.next_due ? ` · next ${l.next_due}` : ' · paid off'} · interest still to pay {formatMoney(l.total_interest_left, l.currency)}
              </p>
            </button>
            {open === l.id && <LoanPanel id={l.id} canRecord={canRecord} onChanged={refresh} onError={fail} />}
          </li>
        ))}
      </ul>
      <MoneyLent />
    </div>
  )
}

function LoanPanel({ id, canRecord, onChanged, onError }: { id: string; canRecord: boolean; onChanged: () => void; onError: (e: unknown) => void }) {
  const k = useOrgKey()
  const detail = useQuery({ queryKey: k('loan', id), queryFn: () => wwApi.getLoan(id) })
  const [amount, setAmount] = useState('')
  const [on, setOn] = useState(localToday())
  const [mode, setMode] = useState<'reduce_tenure' | 'reduce_emi'>('reduce_tenure')
  const act = useMutation({ mutationFn: (fn: () => Promise<unknown>) => fn(), onSuccess: () => { setAmount(''); onChanged() }, onError })
  const d: LoanDetail | undefined = detail.data
  if (!d) return <p className="text-sm text-slate-500 mt-2">Loading…</p>
  const next = d.installments.find((i) => i.status === 'scheduled')
  const amt = normalizeAmount(amount)
  return (
    <div className="mt-3 border-t border-slate-100 pt-3 space-y-3">
      {canRecord && d.remaining_installments > 0 && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-xs text-slate-600">Pay some principal early</span>
          <input aria-label="Prepayment amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="amount" className={`${field} w-32 text-right`} />
          <input aria-label="Prepayment date" type="date" value={on} onChange={(e) => setOn(e.target.value)} className={field} />
          <select aria-label="After a prepayment" value={mode} onChange={(e) => setMode(e.target.value as typeof mode)} className={`${field} bg-white`}>
            <option value="reduce_tenure">keep the EMI, finish sooner</option>
            <option value="reduce_emi">keep the end date, lower the EMI</option>
          </select>
          <button type="button" className={primary} disabled={!amt || Number(amt) <= 0 || act.isPending} onClick={() => act.mutate(() => wwApi.prepayLoan(id, { amount: amt!, on, mode }))}>Prepay</button>
          {next && <button type="button" className="text-xs text-slate-600 hover:text-slate-900" onClick={() => act.mutate(() => wwApi.skipLoanInstallment(id, next.id))} title="Already handled outside CountPanda">Skip next installment</button>}
        </div>
      )}
      <p className="flex items-center gap-1 text-xs font-medium text-slate-600">Schedule <InfoButton id="field.loanSchedule" /></p>
      <div className="max-h-80 overflow-y-auto border border-slate-100 rounded-lg">
        <table className="w-full text-xs">
          <thead className="sticky top-0 bg-slate-50"><tr className="text-left text-slate-400"><th className="p-1.5">#</th><th className="p-1.5">Due</th><th className="p-1.5 text-right">Principal</th><th className="p-1.5 text-right">Interest</th><th className="p-1.5 text-right">Instalment</th><th className="p-1.5 text-right">Balance</th><th className="p-1.5">Status</th></tr></thead>
          <tbody>
            {d.installments.map((i) => (
              <tr key={i.id} className={`border-t border-slate-50 ${i.status === 'scheduled' ? '' : 'text-slate-400'}`}>
                <td className="p-1.5">{i.number}</td><td className="p-1.5 whitespace-nowrap">{i.due_date}</td>
                <td className="p-1.5 text-right font-mono">{formatMoney(i.principal, d.currency)}</td>
                <td className="p-1.5 text-right font-mono">{formatMoney(i.interest, d.currency)}</td>
                <td className="p-1.5 text-right font-mono">{formatMoney(i.total, d.currency)}</td>
                <td className="p-1.5 text-right font-mono">{formatMoney(i.balance_after, d.currency)}</td>
                <td className="p-1.5">{i.status}{i.last_error && <span className="block text-rose-600" title={i.last_error}>could not be posted: {i.last_error}</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {canRecord && <button type="button" className="text-xs text-rose-600 hover:text-rose-800" onClick={() => { if (window.confirm(`Remove "${d.name}" and its schedule? Entries already posted stay in your books.`)) act.mutate(() => wwApi.deleteLoan(id)) }}>Remove this loan</button>}
    </div>
  )
}
