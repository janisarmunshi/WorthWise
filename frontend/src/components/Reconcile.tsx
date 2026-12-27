import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useOrgKey } from '@/lib/store'
import { wwApi, type Reconciliation } from '@/lib/api'
import { localToday } from '@/lib/dates'
import { formatMoney } from '@/lib/money'
import { errorText } from '@/components/TransactionForm'
import { CurrencySelect } from '@/components/CurrencySelect'
import { differenceHint, plainBalance } from '@/lib/reconcile'
import { accountLabel } from '@/lib/accounts'
import { InfoButton } from '@/components/InfoButton'
import { useOpenRecord } from '@/lib/openRecord'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5'
const primary = 'px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm rounded-lg'

export function Reconcile() {
  const qc = useQueryClient()
  const k = useOrgKey()
  const accounts = useQuery({ queryKey: k('accounts'), queryFn: wwApi.listAccounts })
  const [accountId, setAccountId] = useState('')
  const [date, setDate] = useState(localToday())
  const [balance, setBalance] = useState('')
  const [currency, setCurrency] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState<string | null>(null)
  const openRecord = useOpenRecord((s) => s.open)

  const choices = (accounts.data ?? []).filter((a) => a.is_active && !a.is_heading && (a.type === 'asset' || a.type === 'liability'))
  const account = choices.find((a) => a.id === accountId)
  const state = useQuery({ queryKey: k('recon', accountId), queryFn: () => wwApi.reconciliationState(accountId), enabled: !!accountId })
  const open = state.data?.open ?? null
  const cur = open?.currency ?? account?.currency ?? currency

  const refresh = () => {
    void qc.invalidateQueries({ queryKey: k('recon', accountId) })
    void qc.invalidateQueries({ queryKey: k('transactions') })
  }
  const fail = (e: unknown) => setError(errorText(e, 'That did not work.'))
  const act = useMutation({
    mutationFn: (fn: () => Promise<unknown>) => fn(),
    onSuccess: () => { setError(null); refresh() },
    onError: fail,
  })

  const money = (v: string) => formatMoney(v, cur || null)
  const start = () => {
    const bal = plainBalance(balance)
    if (bal === null) return setError('Enter the closing balance shown on the statement.')
    setDone(null)
    act.mutate(() => wwApi.startReconciliation(accountId, { statement_date: date, statement_balance: bal, ...(account?.currency ? {} : { currency }) }))
  }
  const finish = (r: Reconciliation) =>
    act.mutate(async () => {
      await wwApi.completeReconciliation(r.id)
      setDone(`Reconciled to the statement of ${r.statement_date}. Those entries are now locked.`)
    })

  const lines = state.data?.lines ?? []
  const allTicked = lines.length > 0 && lines.every((l) => l.cleared)

  return (
    <div className="space-y-3">
      <div>
        <h2 className="font-semibold">Reconcile</h2>
        <p className="text-xs text-slate-500">Check an account against its statement. Tick the entries that appear on the statement until the difference is zero.</p>
      </div>
      <select aria-label="Account to reconcile" value={accountId} onChange={(e) => { setAccountId(e.target.value); setError(null); setDone(null) }} className={`${field} bg-white`}>
        <option value="">Choose a bank, cash or card account…</option>
        {choices.map((a) => <option key={a.id} value={a.id}>{accountLabel(a)}</option>)}
      </select>
      {accountId && (
        <button type="button" className="ml-2 text-sm text-emerald-700 hover:text-emerald-900 underline"
          onClick={() => openRecord({ kind: 'import-statement', accountId })}>Import this statement</button>
      )}
      {done && <p className="text-sm text-emerald-700" role="status">{done}</p>}
      {error && <p className="text-sm text-rose-600" role="alert">{error}</p>}

      {accountId && state.isLoading && <p className="text-sm text-slate-500">Loading…</p>}
      {accountId && state.isError && <p className="text-sm text-rose-600">{errorText(state.error, 'Could not load this account.')}</p>}

      {state.data && !open && (
        <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-3" aria-label="Start a reconciliation">
          {state.data.last_completed ? (
            <p className="text-sm text-slate-600">
              Last reconciled to the statement of <b>{state.data.last_completed.statement_date}</b>, balance <b>{formatMoney(state.data.last_completed.statement_balance, state.data.last_completed.currency)}</b>.
            </p>
          ) : (
            <p className="text-sm text-slate-600">This account has not been reconciled yet.</p>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <label className="text-sm flex items-center gap-2">Statement date
              <input aria-label="Statement date" type="date" value={date} onChange={(e) => setDate(e.target.value)} className={field} />
            </label>
            <label className="text-sm flex items-center gap-2">Closing balance
              <input aria-label="Closing balance" inputMode="decimal" value={balance} onChange={(e) => setBalance(e.target.value)} placeholder="as on the statement" className={`${field} w-40 text-right`} />
            </label>
            <InfoButton id="field.statementBalance" />
            {account && !account.currency && <CurrencySelect value={currency} onChange={setCurrency} title="Statement currency" />}
            <button type="button" className={primary} disabled={act.isPending || !balance.trim() || (!!account && !account.currency && !currency)} onClick={start}>Start</button>
          </div>
          <p className="text-xs text-slate-500">For a credit card, enter what you owe as a positive number.</p>
          {state.data.last_completed && (
            <button type="button" className="text-xs text-slate-600 hover:text-slate-900" onClick={() => act.mutate(() => wwApi.reopenReconciliation(state.data!.last_completed!.id))}>
              Reopen the last reconciliation ({state.data.last_completed.statement_date})
            </button>
          )}
          {state.data.history.length > 1 && (
            <details className="text-xs text-slate-600">
              <summary className="cursor-pointer">Earlier reconciliations</summary>
              <ul className="mt-1 space-y-0.5">{state.data.history.map((h) => <li key={h.id}>{h.statement_date}: {formatMoney(h.statement_balance, h.currency)}</li>)}</ul>
            </details>
          )}
        </section>
      )}

      {state.data && open && (
        <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-3" aria-label="Reconciliation in progress">
          <div className="flex flex-wrap items-end gap-6">
            <div><p className="text-xs text-slate-500">Statement of {open.statement_date}</p><p className="text-lg font-semibold">{money(open.statement_balance)}</p></div>
            <div><p className="text-xs text-slate-500">Ticked entries</p><p className="text-lg font-semibold">{money(open.cleared_balance)}</p></div>
            <div>
              <p className="text-xs text-slate-500">Difference</p>
              <p className={`text-lg font-semibold ${open.balanced ? 'text-gain' : 'text-rose-600'}`} aria-live="polite">{money(open.difference)}</p>
            </div>
          </div>
          <p className="text-xs text-slate-600" role="status">{differenceHint(open.difference)}</p>
          <div className="max-h-96 overflow-y-auto border border-slate-100 rounded-lg">
            <table className="w-full text-xs">
              <thead className="sticky top-0 bg-slate-50">
                <tr className="text-left text-slate-400">
                  <th className="p-1.5 w-8">
                    <input type="checkbox" aria-label="Tick all" checked={allTicked} disabled={lines.length === 0 || act.isPending} onChange={(e) => { const on = e.target.checked; act.mutate(() => wwApi.clearReconLines(open.id, lines.map((l) => l.line_id), on)) }} />
                  </th>
                  <th className="p-1.5">Date</th><th className="p-1.5">Description</th><th className="p-1.5">Ref</th><th className="p-1.5 text-right">Amount</th>
                </tr>
              </thead>
              <tbody>
                {lines.length === 0 && <tr><td colSpan={5} className="p-3 text-slate-500">No entries to tick up to the statement date.</td></tr>}
                {lines.map((l) => (
                  <tr key={l.line_id} className={`border-t border-slate-50 ${l.cleared ? 'bg-emerald-50/40' : ''}`}>
                    <td className="p-1.5"><input type="checkbox" aria-label={`Tick ${l.date} ${l.description ?? ''}`} checked={l.cleared} disabled={act.isPending} onChange={(e) => { const on = e.target.checked; act.mutate(() => wwApi.clearReconLines(open.id, [l.line_id], on)) }} /></td>
                    <td className="p-1.5 whitespace-nowrap">{l.date}</td>
                    <td className="p-1.5">{l.description || '(no description)'}</td>
                    <td className="p-1.5 text-slate-500">{l.reference_no ?? ''}</td>
                    <td className={`p-1.5 text-right font-mono ${Number(l.amount) < 0 ? 'text-rose-600' : ''}`}>{money(l.amount)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex gap-3">
              <button type="button" className="text-xs text-slate-600 hover:text-slate-900" onClick={() => {
                const raw = window.prompt('Closing balance on the statement', open.statement_balance)
                const bal = raw === null ? null : plainBalance(raw)
                if (bal !== null) act.mutate(() => wwApi.updateReconciliation(open.id, { statement_balance: bal }))
              }}>Change statement balance</button>
              <button type="button" className="text-xs text-rose-600 hover:text-rose-800" onClick={() => { if (window.confirm('Cancel this reconciliation? The ticks are cleared.')) act.mutate(() => wwApi.cancelReconciliation(open.id)) }}>Cancel</button>
            </div>
            <button type="button" className={primary} disabled={!open.balanced || act.isPending} onClick={() => finish(open)}>Finish reconciliation</button>
          </div>
        </section>
      )}
    </div>
  )
}
