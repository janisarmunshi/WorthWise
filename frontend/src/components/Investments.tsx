import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useOrgKey } from '@/lib/store'
import { wwApi, type HoldingKind } from '@/lib/api'
import { formatMoney } from '@/lib/money'
import { localToday } from '@/lib/dates'
import { CurrencySelect } from '@/components/CurrencySelect'
import { errorText } from '@/components/TransactionForm'
import { HOLDING_KINDS, TRADE_LABELS, financialYear, gainClass, kindLabel, percentText, tradeProblem, type TradeForm } from '@/lib/investments'
import { normalizeAmount } from '@/lib/txnForm'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5'
const primary = 'px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm rounded-lg'
const card = 'bg-white rounded-xl border border-slate-200 p-4'

export function Investments() {
  const qc = useQueryClient()
  const k = useOrgKey()
  const holdings = useQuery({ queryKey: k('holdings'), queryFn: wwApi.listHoldings })
  const pf = useQuery({ queryKey: k('portfolio'), queryFn: wwApi.portfolio })
  const projects = useQuery({ queryKey: k('projects'), queryFn: wwApi.listProjects })
  const [adding, setAdding] = useState(false)
  const [open, setOpen] = useState<string | null>(null)
  const [name, setName] = useState('')
  const [kind, setKind] = useState<HoldingKind>('stock')
  const [projectId, setProjectId] = useState('')
  const [currency, setCurrency] = useState('')
  const [error, setError] = useState<string | null>(null)

  const refresh = () => { for (const key of ['holdings', 'holding', 'portfolio', 'gains', 'accounts', 'transactions']) void qc.invalidateQueries({ queryKey: k(key) }) }
  const fail = (e: unknown) => setError(errorText(e, 'That did not work.'))
  const create = useMutation({
    mutationFn: () => wwApi.createHolding({ name: name.trim(), kind, project_id: projectId, currency: currency || projects.data?.find((p) => p.id === projectId)?.base_currency || '' }),
    onSuccess: (h) => { setError(null); setAdding(false); setName(''); setOpen(h.id); refresh() },
    onError: fail,
  })
  const p = pf.data
  const money = (v: string, cur?: string) => formatMoney(v, cur ?? p?.currency ?? null)

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-semibold">Investments and assets</h2>
          <p className="text-xs text-slate-500">Shares, funds, deposits, gold, property and more. Buying and selling post to your books; values come from the prices you enter.</p>
        </div>
        {!adding && <button type="button" className={primary} onClick={() => { setAdding(true); setError(null) }}>Add a holding</button>}
      </div>
      {error && <p className="text-sm text-rose-600" role="alert">{error}</p>}

      {p && (
        <section className={`${card} space-y-3`} aria-label="Portfolio">
          <div className="grid gap-3 grid-cols-2 md:grid-cols-5 text-sm">
            <div><p className="text-xs text-slate-500">Value now</p><p className="text-xl font-semibold">{money(p.value)}</p></div>
            <div><p className="text-xs text-slate-500">Cost</p><p className="font-medium">{money(p.cost)}</p></div>
            <div><p className="text-xs text-slate-500">Unrealised gain</p><p className={`font-medium ${gainClass(p.unrealised)}`}>{money(p.unrealised)}</p></div>
            <div><p className="text-xs text-slate-500">Realised gain</p><p className={`font-medium ${gainClass(p.realised)}`}>{money(p.realised)}</p></div>
            <div><p className="text-xs text-slate-500">Yearly return (XIRR)</p><p className="font-medium">{percentText(p.xirr)}</p></div>
          </div>
          {p.allocation.length > 0 && (
            <div aria-label="Allocation">
              <p className="text-xs text-slate-500 mb-1">Where it is</p>
              <div className="flex h-2 rounded overflow-hidden bg-slate-100">
                {p.allocation.map((a, i) => <div key={a.kind} title={`${kindLabel(a.kind)} ${a.percent.toFixed(0)}%`} style={{ width: `${a.percent}%`, opacity: 1 - i * 0.15 }} className="bg-emerald-600" />)}
              </div>
              <ul className="flex flex-wrap gap-x-4 text-xs text-slate-600 mt-1">{p.allocation.map((a) => <li key={a.kind}>{kindLabel(a.kind)} {a.percent.toFixed(0)}% ({money(a.value)})</li>)}</ul>
            </div>
          )}
          {p.missing_rates.length > 0 && <p className="text-xs text-amber-700" role="status">Left out for want of an exchange rate: {p.missing_rates.join(', ')}. Add it under Reports → Exchange rates.</p>}
          {p.unpriced.length > 0 && <p className="text-xs text-amber-700" role="status">No price yet for {p.unpriced.join(', ')}: enter one so it counts.</p>}
        </section>
      )}

      {adding && (
        <section className={`${card} space-y-2`} aria-label="New holding">
          <div className="grid gap-2 sm:grid-cols-2">
            <input aria-label="Holding name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Name, e.g. Infosys or Gold coins" className={field} />
            <select aria-label="Kind of holding" value={kind} onChange={(e) => setKind(e.target.value as HoldingKind)} className={`${field} bg-white`}>{HOLDING_KINDS.map((x) => <option key={x.value} value={x.value}>{x.label}</option>)}</select>
            <select aria-label="Project" value={projectId} onChange={(e) => { setProjectId(e.target.value); setCurrency(projects.data?.find((x) => x.id === e.target.value)?.base_currency ?? currency) }} className={`${field} bg-white`}>
              <option value="">Project…</option>{(projects.data ?? []).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </select>
            <CurrencySelect value={currency} onChange={setCurrency} title="Holding currency" />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" className="text-sm px-3 py-1.5 text-slate-500" onClick={() => setAdding(false)}>Cancel</button>
            <button type="button" className={primary} disabled={!name.trim() || !projectId || !currency || create.isPending} onClick={() => create.mutate()}>Save</button>
          </div>
        </section>
      )}

      {holdings.isSuccess && (holdings.data ?? []).length === 0 && !adding && <p className="text-sm text-slate-500 bg-white border border-slate-200 rounded-xl p-4">Nothing here yet. Choose <b>Add a holding</b>, then record what you bought.</p>}
      <ul className="space-y-2">
        {(holdings.data ?? []).map((h) => (
          <li key={h.id} className={card}>
            <button type="button" className="w-full text-left" aria-expanded={open === h.id} onClick={() => setOpen(open === h.id ? null : h.id)}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span><span className="font-medium">{h.name}</span> <span className="text-xs text-slate-500">{kindLabel(h.kind)} · {Number(h.units)} units</span></span>
                <span className="font-mono">{h.market_value ? formatMoney(h.market_value, h.currency) : <span className="text-xs text-slate-500">no price yet</span>}</span>
              </div>
              <p className="text-xs text-slate-500">
                cost {formatMoney(h.cost, h.currency)}{h.unrealised !== null && <> · <span className={gainClass(h.unrealised)}>{formatMoney(h.unrealised, h.currency)} unrealised</span></>} · realised <span className={gainClass(h.realised)}>{formatMoney(h.realised, h.currency)}</span> · return {percentText(h.xirr)}
              </p>
            </button>
            {open === h.id && <HoldingPanel id={h.id} currency={h.currency} onChanged={refresh} onError={fail} />}
          </li>
        ))}
      </ul>
      <Gains />
    </div>
  )
}

function HoldingPanel({ id, currency, onChanged, onError }: { id: string; currency: string; onChanged: () => void; onError: (e: unknown) => void }) {
  const k = useOrgKey()
  const detail = useQuery({ queryKey: k('holding', id), queryFn: () => wwApi.getHolding(id) })
  const accounts = useQuery({ queryKey: k('accounts'), queryFn: wwApi.listAccounts })
  const [t, setT] = useState<TradeForm>({ kind: 'buy', on: localToday(), units: '', amount: '', payAccountId: '' })
  const [priceDate, setPriceDate] = useState(localToday())
  const [price, setPrice] = useState('')
  const act = useMutation({ mutationFn: (fn: () => Promise<unknown>) => fn(), onSuccess: () => { setT((x) => ({ ...x, units: '', amount: '' })); setPrice(''); onChanged() }, onError })
  const problem = tradeProblem(t)
  const pay = (accounts.data ?? []).filter((a) => a.is_active && !a.is_heading && (a.type === 'asset' || a.type === 'liability') && a.id !== detail.data?.account_id)
  const d = detail.data
  if (!d) return <p className="text-sm text-slate-500 mt-2">Loading…</p>
  const set = (patch: Partial<TradeForm>) => setT((x) => ({ ...x, ...patch }))
  const px = normalizeAmount(price)
  return (
    <div className="mt-3 border-t border-slate-100 pt-3 space-y-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <select aria-label="Kind of trade" value={t.kind} onChange={(e) => set({ kind: e.target.value as TradeForm['kind'] })} className={`${field} bg-white`}>{Object.entries(TRADE_LABELS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        <input aria-label="Trade date" type="date" value={t.on} onChange={(e) => set({ on: e.target.value })} className={field} />
        {t.kind !== 'dividend' && <input aria-label="Units" inputMode="decimal" value={t.units} onChange={(e) => set({ units: e.target.value })} placeholder="units" className={`${field} w-24 text-right`} />}
        {t.kind !== 'bonus' && <input aria-label="Trade amount" inputMode="decimal" value={t.amount} onChange={(e) => set({ amount: e.target.value })} placeholder={t.kind === 'buy' ? 'total cost' : t.kind === 'sell' ? 'total proceeds' : 'amount received'} className={`${field} w-36 text-right`} />}
        {t.kind !== 'bonus' && (
          <select aria-label={t.kind === 'buy' ? 'Paid from' : 'Money went into'} value={t.payAccountId} onChange={(e) => set({ payAccountId: e.target.value })} className={`${field} bg-white`}>
            <option value="">{t.kind === 'buy' ? 'Paid from…' : 'Money went into…'}</option>{pay.map((a) => <option key={a.id} value={a.id}>{a.code} — {a.name}</option>)}
          </select>
        )}
        <button type="button" className={primary} disabled={problem !== null || act.isPending} onClick={() => act.mutate(() => wwApi.addTrade(id, { kind: t.kind, on: t.on, units: normalizeAmount(t.units) ?? '0', amount: normalizeAmount(t.amount) ?? '0', pay_account_id: t.kind === 'bonus' ? null : t.payAccountId }))}>Record</button>
      </div>
      {problem && <p className="text-xs text-slate-500" role="status">{problem}</p>}
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-slate-600">Price of one unit</span>
        <input aria-label="Price date" type="date" value={priceDate} onChange={(e) => setPriceDate(e.target.value)} className={field} />
        <input aria-label="Price" inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)} placeholder={d.price ?? 'price'} className={`${field} w-32 text-right`} />
        <button type="button" className={primary} disabled={!px || Number(px) <= 0 || act.isPending} onClick={() => act.mutate(() => wwApi.addPrice(id, { as_of: priceDate, price: px! }))}>Save price</button>
        {d.price_date && <span className="text-xs text-slate-500">latest {d.price} on {d.price_date}</span>}
      </div>
      <table className="w-full text-xs">
        <thead><tr className="text-left text-slate-400"><th className="p-1">Date</th><th className="p-1">What</th><th className="p-1 text-right">Units</th><th className="p-1 text-right">Amount</th><th className="p-1 text-right">Gain</th></tr></thead>
        <tbody>
          {d.trades.length === 0 && <tr><td colSpan={5} className="p-2 text-slate-500">No trades yet.</td></tr>}
          {d.trades.map((x) => (
            <tr key={x.id} className="border-t border-slate-50"><td className="p-1">{x.on}</td><td className="p-1">{TRADE_LABELS[x.kind]}</td><td className="p-1 text-right font-mono">{Number(x.units) || ''}</td><td className="p-1 text-right font-mono">{Number(x.amount) ? formatMoney(x.amount, currency) : ''}</td><td className={`p-1 text-right font-mono ${gainClass(x.gain)}`}>{x.gain === null ? '' : formatMoney(x.gain, currency)}</td></tr>
          ))}
        </tbody>
      </table>
      {d.trades.length === 0 && <button type="button" className="text-xs text-rose-600" onClick={() => { if (window.confirm(`Remove "${d.name}"?`)) act.mutate(() => wwApi.deleteHolding(id)) }}>Remove this holding</button>}
    </div>
  )
}

function Gains() {
  const k = useOrgKey()
  const settings = useQuery({ queryKey: k('settings'), queryFn: wwApi.orgSettings })
  const fy = financialYear(localToday(), settings.data?.fiscal_year_start_month ?? 1)
  const [picked, setPicked] = useState<{ from?: string; to?: string }>({})
  const from = picked.from ?? fy.from
  const to = picked.to ?? fy.to
  const setFrom = (v: string) => setPicked((p) => ({ ...p, from: v }))
  const setTo = (v: string) => setPicked((p) => ({ ...p, to: v }))
  const [days, setDays] = useState('365')
  const q = useQuery({ queryKey: k('gains', from, to, days), queryFn: () => wwApi.gains({ date_from: from || undefined, date_to: to || undefined, long_term_days: Number(days) || 365 }) })
  const r = q.data
  return (
    <section className={`${card} space-y-2`} aria-label="Capital gains">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-medium">Capital gains</h3>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <input aria-label="Gains from" type="date" value={from} onChange={(e) => setFrom(e.target.value)} className={field} />
          <input aria-label="Gains to" type="date" value={to} onChange={(e) => setTo(e.target.value)} className={field} />
          <label className="flex items-center gap-1">long term from <input aria-label="Long term days" inputMode="numeric" value={days} onChange={(e) => setDays(e.target.value.replace(/\D/g, ''))} className={`${field} w-16 text-right`} /> days</label>
        </div>
      </div>
      <p className="text-xs text-slate-500">Sales in the period, with the cost taken from the oldest units first. The long-term limit differs by asset and country: check yours.</p>
      {r && r.rows.length === 0 && <p className="text-sm text-slate-500">No sales in this period.</p>}
      {r && r.rows.length > 0 && (
        <>
          <table className="w-full text-xs">
            <thead><tr className="text-left text-slate-400"><th className="p-1">Sold</th><th className="p-1">Holding</th><th className="p-1 text-right">Proceeds</th><th className="p-1 text-right">Cost</th><th className="p-1 text-right">Gain</th><th className="p-1">Term</th></tr></thead>
            <tbody>{r.rows.map((g, i) => <tr key={i} className="border-t border-slate-50"><td className="p-1">{g.sold}</td><td className="p-1">{g.holding}</td><td className="p-1 text-right font-mono">{formatMoney(g.proceeds, g.currency)}</td><td className="p-1 text-right font-mono">{formatMoney(g.cost, g.currency)}</td><td className={`p-1 text-right font-mono ${gainClass(g.gain)}`}>{formatMoney(g.gain, g.currency)}</td><td className="p-1">{g.term} ({g.days_held} days)</td></tr>)}</tbody>
          </table>
          <p className="text-xs text-slate-600">Short term {r.short_total} · long term {r.long_total} (amounts in each holding's own currency)</p>
        </>
      )}
    </section>
  )
}
