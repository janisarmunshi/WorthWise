import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useOrgKey } from '@/lib/store'
import { wwApi } from '@/lib/api'
import { formatMoney } from '@/lib/money'
import { localToday } from '@/lib/dates'
import { CurrencySelect } from '@/components/CurrencySelect'
import { errorText } from '@/components/TransactionForm'
import { goalProgress } from '@/lib/plan'
import { CashFlow } from '@/components/CashFlow'
import { InfoButton } from '@/components/InfoButton'
import { normalizeAmount } from '@/lib/txnForm'
import { accountLabel } from '@/lib/accounts'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5'
const primary = 'px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm rounded-lg'
const card = 'bg-white rounded-xl border border-slate-200 p-4'

/** Looking ahead: savings goals, and the cash you can expect month by month. */
export function Plan() {
  return (
    <div className="space-y-4">
      <h2 className="flex items-center gap-2 text-lg font-semibold">Plan <InfoButton id="plan.screen" /></h2>
      <Goals />
      <CashFlow />
    </div>
  )
}

function Goals() {
  const qc = useQueryClient()
  const k = useOrgKey()
  const today = localToday()
  const goals = useQuery({ queryKey: k('goals'), queryFn: wwApi.listGoals })
  const accounts = useQuery({ queryKey: k('accounts'), queryFn: wwApi.listAccounts })
  const [adding, setAdding] = useState(false)
  const [name, setName] = useState('')
  const [target, setTarget] = useState('')
  const [currency, setCurrency] = useState('')
  const [date, setDate] = useState('')
  const [accountId, setAccountId] = useState('')
  const [error, setError] = useState<string | null>(null)
  const refresh = () => void qc.invalidateQueries({ queryKey: k('goals') })
  const amount = normalizeAmount(target)
  const create = useMutation({
    mutationFn: () => wwApi.createGoal({ name: name.trim(), target_amount: amount!, currency, target_date: date || null, account_id: accountId || null }),
    onSuccess: () => { setAdding(false); setName(''); setTarget(''); setDate(''); setAccountId(''); setError(null); refresh() },
    onError: (e) => setError(errorText(e, 'Could not save the goal.')),
  })
  const remove = useMutation({ mutationFn: (id: string) => wwApi.deleteGoal(id), onSuccess: refresh })
  const accs = (accounts.data ?? []).filter((a) => a.is_active && !a.is_heading && a.type === 'asset')

  return (
    <section className={`${card} space-y-3`} aria-label="Goals">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="flex items-center gap-2 font-semibold">Goals <InfoButton id="plan.goals" /></h2>
          <p className="text-xs text-slate-500">An amount to reach by a date. Link an account and its balance is your progress.</p>
        </div>
        {!adding && <button type="button" className={primary} onClick={() => setAdding(true)}>Add a goal</button>}
      </div>
      {adding && (
        <div className="grid gap-2 sm:grid-cols-2">
          <input aria-label="Goal name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Emergency fund, new car…" className={field} />
          <input aria-label="Target amount" inputMode="decimal" value={target} onChange={(e) => setTarget(e.target.value)} placeholder="Target amount" className={`${field} text-right`} />
          <CurrencySelect value={currency} onChange={setCurrency} title="Goal currency" />
          <input aria-label="Target date" type="date" value={date} onChange={(e) => setDate(e.target.value)} className={field} />
          <select aria-label="Account that holds it" value={accountId} onChange={(e) => { setAccountId(e.target.value); const a = accs.find((x) => x.id === e.target.value); if (a?.balance_currency && !currency) setCurrency(a.balance_currency) }} className={`${field} bg-white sm:col-span-2`}>
            <option value="">Account holding the savings (optional)…</option>{accs.map((a) => <option key={a.id} value={a.id}>{accountLabel(a)}</option>)}
          </select>
          {error && <p className="text-xs text-rose-600 sm:col-span-2" role="alert">{error}</p>}
          <div className="flex justify-end gap-2 sm:col-span-2">
            <button type="button" className="text-sm px-3 py-1.5 text-slate-500" onClick={() => setAdding(false)}>Cancel</button>
            <button type="button" className={primary} disabled={!name.trim() || !amount || Number(amount) <= 0 || !currency || create.isPending} onClick={() => create.mutate()}>Save goal</button>
          </div>
        </div>
      )}
      {goals.isSuccess && (goals.data ?? []).length === 0 && !adding && <p className="text-sm text-slate-500">No goals yet.</p>}
      <ul className="space-y-3">
        {(goals.data ?? []).map((g) => {
          const p = goalProgress(g, accounts.data ?? [], today)
          return (
            <li key={g.id}>
              <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                <span className="font-medium">{g.name} {p.reached && <span className="text-xs text-gain">reached</span>}</span>
                <span className="font-mono">{p.saved !== null ? formatMoney(p.saved, g.currency) : '—'} <span className="text-xs text-slate-500">of {formatMoney(g.target_amount, g.currency)}</span></span>
              </div>
              <div className="h-2 rounded bg-slate-100 mt-1" role="progressbar" aria-valuenow={p.percent} aria-valuemin={0} aria-valuemax={100} aria-label={`${g.name} progress`}><div className="h-2 rounded bg-emerald-500" style={{ width: `${p.percent}%` }} /></div>
              <p className="text-xs text-slate-500 mt-1">
                {p.mismatch ? 'The linked account holds another currency, so progress cannot be shown.' : !g.account_id ? 'No account linked: link one to track progress.' : p.reached ? 'Target met.' : `${formatMoney(p.remaining, g.currency)} to go`}
                {g.target_date && ` · by ${g.target_date}`}
                {p.perMonth && ` · put aside about ${formatMoney(p.perMonth, g.currency)} a month`}
                {g.target_date && p.monthsLeft === 0 && !p.reached && ' · the date has arrived'}
                {' '}<button type="button" className="text-rose-600" onClick={() => { if (window.confirm(`Remove the goal "${g.name}"?`)) remove.mutate(g.id) }}>remove</button>
              </p>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
