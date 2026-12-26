import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Trash2 } from 'lucide-react'
import { useOrgKey, useSession } from '@/lib/store'
import { wwApi } from '@/lib/api'
import { localToday } from '@/lib/dates'
import { plainRate, rateProblem, replacedRate } from '@/lib/rates'
import { CurrencySelect } from '@/components/CurrencySelect'
import { errorText } from '@/components/TransactionForm'
import { InfoButton } from '@/components/InfoButton'

const PAGE = 100
const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white'

export function ExchangeRates() {
  const k = useOrgKey()
  const qc = useQueryClient()
  const { orgRole, productAdmin } = useSession()
  const canChange = orgRole === 'owner' || orgRole === 'admin' || productAdmin
  const [offset, setOffset] = useState(0)
  const [base, setBase] = useState('')
  const [quote, setQuote] = useState('')
  const [rate, setRate] = useState('')
  const [day, setDay] = useState(localToday())
  const [saved, setSaved] = useState<string | null>(null)

  const rates = useQuery({ queryKey: k('rates', offset), queryFn: () => wwApi.listExchangeRates(offset) })
  // a rate changes every converted figure
  const changed = () => {
    for (const key of ['rates', 'report', 'report-entries', 'report-fx', 'accounts', 'budgets']) {
      void qc.invalidateQueries({ queryKey: k(key) })
    }
  }
  const pair = useQuery({
    queryKey: k('rates', 'pair', base, quote),
    queryFn: () => wwApi.listPairRates(base, quote),
    enabled: !!base && !!quote && base !== quote,
  })
  const replaces = pair.data ? replacedRate(pair.data, base, quote, day) : undefined
  const save = useMutation({
    mutationFn: () => wwApi.saveExchangeRate({ base_currency: base, quote_currency: quote, rate: rate.trim(), as_of_date: day }),
    onSuccess: (r) => {
      setSaved(`Saved: 1 ${r.base_currency} = ${plainRate(r.rate)} ${r.quote_currency}, valid from ${r.as_of_date}.`)
      // the next rate is usually another currency into the same one
      setBase('')
      setRate('')
      changed()
    },
  })
  const remove = useMutation({ mutationFn: wwApi.deleteExchangeRate, onSuccess: changed })
  const problem = rateProblem({ base, quote, rate, day })
  const ready = problem === null
  const [feedNote, setFeedNote] = useState<string | null>(null)
  const feed = useMutation({
    mutationFn: wwApi.refreshRates,
    onSuccess: (r) => {
      setFeedNote(r.added ? `${r.added} rates fetched for ${r.as_of}.` : `Already up to date for ${r.as_of}.`)
      changed()
    },
    onError: (e) => setFeedNote(errorText(e, 'Could not reach the rate feed.')),
  })

  return (
    <div>
      <p className="text-sm text-slate-600 mb-3">
        A rate applies from its &ldquo;valid from&rdquo; date until a newer one. Posted entries keep the amount they were
        converted at; changing a rate changes closing balances and converted views.
      </p>
      {canChange && (
        <div className="flex flex-wrap items-center gap-2 mb-3 no-print">
          <button type="button" onClick={() => { setFeedNote(null); feed.mutate() }} disabled={feed.isPending} className="text-sm px-3 py-1.5 border border-slate-300 rounded-lg hover:bg-slate-50 disabled:opacity-50">
            {feed.isPending ? 'Fetching…' : 'Fetch today’s rates'}
          </button>
          <span className="text-xs text-slate-500">Market rates for every currency against the US dollar, used when you have not entered a pair yourself. Rates you enter always win. They count from the day fetched, so entries before that still need your own rate.</span>
          {feedNote && <span className="text-xs text-emerald-700" role="status">{feedNote}</span>}
        </div>
      )}
      {canChange ? (
        <form
          className="flex flex-wrap items-end gap-2 mb-3 no-print"
          onSubmit={(e) => {
            e.preventDefault()
            if (ready) save.mutate()
          }}
        >
          <span className="text-sm pb-1.5">1</span>
          <CurrencySelect value={base} onChange={(c) => { setBase(c); setSaved(null) }} title="From currency" className={`${field} max-w-[11rem]`} />
          <span className="text-sm pb-1.5">=</span>
          <input inputMode="decimal" value={rate} onChange={(e) => { setRate(e.target.value); setSaved(null) }} placeholder="Rate" aria-label="Rate" className={`${field} w-32`} />
          <span className="self-center"><InfoButton id="field.rate" /></span>
          <CurrencySelect value={quote} onChange={setQuote} title="To currency" className={`${field} max-w-[11rem]`} />
          <label className="flex flex-col text-xs text-slate-500">
            Valid from
            <input type="date" value={day} onChange={(e) => setDay(e.target.value)} className={field} />
          </label>
          <button disabled={!ready || save.isPending} className="px-3 py-1.5 bg-emerald-600 text-white text-sm rounded-lg disabled:opacity-50">
            {save.isPending ? 'Saving…' : 'Save rate'}
          </button>
        </form>
      ) : (
        <p className="text-xs text-slate-500 mb-3">Only owners and admins can change rates.</p>
      )}
      {canChange && saved && !save.isError && <p className="text-xs text-emerald-700 mb-2" role="status">{saved}</p>}
      {canChange && !ready && (rate.trim() !== '' || base !== '') && <p className="text-xs text-slate-500 mb-2" role="status">{problem}</p>}
      {canChange && ready && replaces && (
        <p className="text-xs text-amber-700 mb-2" role="status">
          This replaces the {base} to {quote} rate of {plainRate(replaces.rate)} already valid from {day}. For a new rate, change the date or the currencies.
        </p>
      )}
      {save.isError && <p className="text-xs text-rose-600 mb-2">{errorText(save.error, 'Could not save the rate.')}</p>}
      {remove.isError && <p className="text-xs text-rose-600 mb-2">{errorText(remove.error, 'Could not delete the rate.')}</p>}
      {rates.isLoading && <p className="text-sm text-slate-500">Loading…</p>}
      {rates.isError && <p className="text-sm text-rose-600">Could not load the rates.</p>}
      {rates.data && (
        <>
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs text-slate-500 border-b border-slate-200">
                <th className="py-1">Valid from</th>
                <th>From</th>
                <th>To</th>
                <th className="text-right">Rate</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {rates.data.map((r) => (
                <tr key={r.id} className="border-b border-slate-100">
                  <td className="py-1">{r.as_of_date}</td>
                  <td>{r.base_currency}</td>
                  <td>{r.quote_currency}</td>
                  <td className="text-right font-mono">{plainRate(r.rate)}</td>
                  <td className="text-right">
                    {r.is_global ? (
                      <span className="text-xs text-slate-400">shared</span>
                    ) : (
                      canChange && (
                        <button
                          title="Delete this rate"
                          onClick={() => window.confirm('Delete this exchange rate?') && remove.mutate(r.id)}
                          className="text-slate-400 hover:text-rose-600"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      )
                    )}
                  </td>
                </tr>
              ))}
              {rates.data.length === 0 && (
                <tr><td colSpan={5} className="py-3 text-center text-slate-400">No rates yet.</td></tr>
              )}
            </tbody>
          </table>
          <div className="flex gap-2 justify-end mt-2 text-xs no-print">
            <button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))} className="px-2 py-1 border rounded disabled:opacity-40">Newer</button>
            <button disabled={rates.data.length < PAGE} onClick={() => setOffset(offset + PAGE)} className="px-2 py-1 border rounded disabled:opacity-40">Older</button>
          </div>
        </>
      )}
    </div>
  )
}
