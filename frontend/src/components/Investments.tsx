import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useOrgKey, useSession } from '@/lib/store'
import { recordAccess } from '@/lib/permissions'
import { wwApi, type HoldingDetail, type HoldingKind, type PriceSource } from '@/lib/api'
import { PerformanceChart } from '@/components/reports/Charts'
import { formatMoney } from '@/lib/money'
import { localToday } from '@/lib/dates'
import { CurrencySelect } from '@/components/CurrencySelect'
import { DocumentList, openDocument } from '@/components/DocumentList'
import { errorText } from '@/components/TransactionForm'
import { HOLDING_KINDS, TRADE_LABELS, financialYear, gainClass, gainPercent, kindLabel, percentText, tradeProblem, type TradeForm } from '@/lib/investments'
import { trendPoints } from '@/lib/reportLook'
import { Sparkline } from '@/components/reports/Sparkline'
import { normalizeAmount, toUnits } from '@/lib/txnForm'
import { AddDepositDetails, DepositFields, DepositPanel } from '@/components/Deposits'
import { emptyDeposit, holdingValue, isDepositKind, showsUnits, toDepositIn, validateDeposit } from '@/lib/deposits'
import { accountLabel } from '@/lib/accounts'
import { scrollToRecord, useOpenRecord } from '@/lib/openRecord'
import { HoldingZakatCard, ZakatCardFields, emptyZakatDraft, toCardSave, useZakatOn } from '@/components/zakat/ZakatCardFields'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5'
const primary = 'px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm rounded-lg'
const card = 'bg-white rounded-xl border border-slate-200 p-4'

export function Investments() {
  const qc = useQueryClient()
  const k = useOrgKey()
  const holdings = useQuery({ queryKey: k('holdings'), queryFn: wwApi.listHoldings })
  const pf = useQuery({ queryKey: k('portfolio'), queryFn: wwApi.portfolio })
  const projects = useQuery({ queryKey: k('projects'), queryFn: wwApi.listProjects })
  const { canRecord } = recordAccess(useSession((s) => s.permissions))
  const [adding, setAdding] = useState(false)
  const [open, setOpen] = useState<string | null>(null)
  const [name, setName] = useState('')
  const [kind, setKind] = useState<HoldingKind>('stock')
  const [projectId, setProjectId] = useState('')
  // a record opened from search: take the request meant for this screen
  const openRequest = useOpenRecord((s) => s.request)
  const takeOpen = useOpenRecord((s) => s.take)
  useEffect(() => {
    const r = takeOpen('holding')
    if (r) { setOpen(r.id); scrollToRecord(r.id) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [openRequest])
  const [currency, setCurrency] = useState('')
  const [error, setError] = useState<string | null>(null)
  const accounts = useQuery({ queryKey: k('accounts'), queryFn: wwApi.listAccounts, enabled: adding })
  const [dep, setDep] = useState(() => emptyDeposit(localToday()))
  const isDeposit = isDepositKind(kind)
  const depositReady = !isDeposit || (validateDeposit(kind, dep) === null && Number(normalizeAmount(dep.rate) ?? 0) > 0 && (kind === 'recurring_deposit' && !dep.running ? true : toUnits(dep.amount) > 0n))

  const refresh = () => { for (const key of ['holdings', 'holding', 'portfolio', 'portfolio-history', 'gains', 'accounts', 'transactions', 'deposits']) void qc.invalidateQueries({ queryKey: k(key) }) }
  const fail = (e: unknown) => setError(errorText(e, 'That did not work.'))
  // your private Zakat details: only while Zakat Manager is on, saved after the holding, only if filled in
  const zakatOn = useZakatOn()
  const [zakat, setZakat] = useState(() => emptyZakatDraft('stock'))
  const [zakatTouched, setZakatTouched] = useState(false)
  const [zakatError, setZakatError] = useState<string | null>(null)
  const create = useMutation({
    mutationFn: () => wwApi.createHolding({ name: name.trim(), kind, project_id: projectId, currency: currency || projects.data?.find((p) => p.id === projectId)?.base_currency || '', ...(isDeposit ? { deposit: toDepositIn(kind, dep) } : {}) }),
    onSuccess: (h) => {
      setError(null); setAdding(false); setName(''); setDep(emptyDeposit(localToday())); setOpen(h.id); refresh()
      setZakatError(null)
      if (zakatOn && zakatTouched) {
        wwApi.saveZakatCard(toCardSave(zakat, kind, h.id)).catch((e: unknown) =>
          setZakatError(`The holding was saved. Your Zakat details were not: ${errorText(e, 'please try again')}. Open the holding to add them.`))
      }
      setZakat(emptyZakatDraft('stock')); setZakatTouched(false)
    },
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
        {canRecord && !adding && <button type="button" className={primary} onClick={() => { setAdding(true); setError(null) }}>Add a holding</button>}
      </div>
      {error && <p className="text-sm text-rose-600" role="alert">{error}</p>}
      {zakatError && <p className="text-sm text-rose-600" role="alert">{zakatError}</p>}

      {p && (
        <section className={`${card} space-y-3`} aria-label="Portfolio">
          <div className="grid gap-3 grid-cols-2 md:grid-cols-5 text-sm">
            <div><p className="text-xs text-slate-500">Value now</p><p className="text-2xl font-semibold tabular-nums">{money(p.value)}</p></div>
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

      {p && <Performance />}

      {canRecord && adding && (
        <section className={`${card} space-y-2`} aria-label="New holding">
          <div className="grid gap-2 sm:grid-cols-2">
            <input aria-label="Holding name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Name, e.g. Infosys or Gold coins" className={field} />
            <select aria-label="Kind of holding" value={kind} onChange={(e) => setKind(e.target.value as HoldingKind)} className={`${field} bg-white`}>{HOLDING_KINDS.map((x) => <option key={x.value} value={x.value}>{x.label}</option>)}</select>
            <select aria-label="Project" value={projectId} onChange={(e) => { setProjectId(e.target.value); setCurrency(projects.data?.find((x) => x.id === e.target.value)?.base_currency ?? currency) }} className={`${field} bg-white`}>
              <option value="">Project…</option>{(projects.data ?? []).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </select>
            <CurrencySelect value={currency} onChange={setCurrency} title="Holding currency" />
          </div>
          {isDeposit && <DepositFields kind={kind} value={dep} onChange={setDep} accounts={accounts.data ?? []} today={localToday()} />}
          {zakatOn && (
            <details className="border-t border-slate-100 pt-2">
              <summary className="cursor-pointer text-xs text-slate-600">Zakat details (only you see this)</summary>
              <ZakatCardFields kind={kind} value={zakat} onChange={(d) => { setZakat(d); setZakatTouched(true) }} />
            </details>
          )}
          <div className="flex justify-end gap-2">
            <button type="button" className="text-sm px-3 py-1.5 text-slate-500" onClick={() => setAdding(false)}>Cancel</button>
            <button type="button" className={primary} disabled={!name.trim() || !projectId || !currency || !depositReady || create.isPending} onClick={() => create.mutate()}>Save</button>
          </div>
        </section>
      )}

      {holdings.isSuccess && (holdings.data ?? []).length === 0 && !adding && <p className="text-sm text-slate-500 bg-white border border-slate-200 rounded-xl p-4">{canRecord ? <>Nothing here yet. Choose <b>Add a holding</b>, then record what you bought.</> : 'No holdings.'}</p>}
      <ul className="space-y-2">
        {(holdings.data ?? []).map((h) => (
          <li data-record-id={h.id} key={h.id} className={card}>
            <button type="button" className="w-full text-left" aria-expanded={open === h.id} onClick={() => setOpen(open === h.id ? null : h.id)}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span><span className="font-medium">{h.name}</span> <span className="text-xs text-slate-500">{kindLabel(h.kind)}{showsUnits(h) && ` · ${Number(h.units)} units`}</span></span>
                <span className="flex items-center gap-3"><HoldingTrend id={h.id} name={h.name} /><span className="tabular-nums font-medium">{(() => {
                  const v = holdingValue(h)
                  return v.amount ? <>{formatMoney(v.amount, h.currency)}{v.note && <span className="ml-1 text-xs font-sans text-slate-500">{v.note}</span>}</> : <span className="text-xs text-slate-500">{v.note ?? 'no price yet'}</span>
                })()}</span></span>
              </div>
              <p className="text-xs text-slate-500">
                cost {formatMoney(h.cost, h.currency)}{h.unrealised !== null && <> · <span className={`font-medium ${gainClass(h.unrealised)}`}>{formatMoney(h.unrealised, h.currency)}{gainPercent(h.unrealised, h.cost) && ` (${gainPercent(h.unrealised, h.cost)})`} unrealised</span></>} · realised <span className={gainClass(h.realised)}>{formatMoney(h.realised, h.currency)}</span> · return {percentText(h.xirr)}
              </p>
            </button>
            {open === h.id && <HoldingPanel id={h.id} currency={h.currency} canRecord={canRecord} onChanged={refresh} onError={fail} />}
          </li>
        ))}
      </ul>
      <Gains />
    </div>
  )
}

/** The price line of one holding, once it has at least three prices. */
function HoldingTrend({ id, name }: { id: string; name: string }) {
  const k = useOrgKey()
  const detail = useQuery({ queryKey: k('holding', id), queryFn: () => wwApi.getHolding(id), staleTime: 5 * 60_000 })
  const points = trendPoints(detail.data?.prices ?? [])
  return points ? <Sparkline points={points} label={`${name} price trend`} /> : null
}

function HoldingPanel({ id, currency, canRecord, onChanged, onError }: { id: string; currency: string; canRecord: boolean; onChanged: () => void; onError: (e: unknown) => void }) {
  const k = useOrgKey()
  const detail = useQuery({ queryKey: k('holding', id), queryFn: () => wwApi.getHolding(id) })
  const accounts = useQuery({ queryKey: k('accounts'), queryFn: wwApi.listAccounts })
  const zakatOn = useZakatOn()
  const [t, setT] = useState<TradeForm>({ kind: 'buy', on: localToday(), units: '', amount: '', payAccountId: '' })
  const [priceDate, setPriceDate] = useState(localToday())
  const [price, setPrice] = useState('')
  const act = useMutation({ mutationFn: (fn: () => Promise<unknown>) => fn(), onSuccess: () => { setT((x) => ({ ...x, units: '', amount: '' })); setPrice(''); onChanged() }, onError })
  const problem = tradeProblem(t)
  const pay = (accounts.data ?? []).filter((a) => a.is_active && !a.is_heading && (a.type === 'asset' || a.type === 'liability') && a.id !== detail.data?.account_id)
  const d = detail.data
  if (!d) return <p className="text-sm text-slate-500 mt-2">Loading…</p>
  if (d.deposit) {
    return (
      <div className="mt-3 border-t border-slate-100 pt-3 space-y-3 text-sm">
        <DepositPanel d={d} accounts={accounts.data ?? []} canRecord={canRecord} onChanged={onChanged} onError={onError} />
        {canRecord ? <HoldingSettingsForm d={d} onSaved={onChanged} onError={onError} /> : <HoldingFacts d={d} />}
        {zakatOn && <HoldingZakatCard holdingId={d.id} kind={d.kind} />}
        <Documents d={d} canRecord={canRecord} onChanged={onChanged} onError={onError} />
      </div>
    )
  }
  const set = (patch: Partial<TradeForm>) => setT((x) => ({ ...x, ...patch }))
  const px = normalizeAmount(price)
  return (
    <div className="mt-3 border-t border-slate-100 pt-3 space-y-3 text-sm">
      {canRecord && isDepositKind(d.kind) && <AddDepositDetails d={d} accounts={accounts.data ?? []} onSaved={onChanged} onError={onError} />}
      {canRecord ? <>
      <div className="flex flex-wrap items-center gap-2">
        <select aria-label="Kind of trade" value={t.kind} onChange={(e) => set({ kind: e.target.value as TradeForm['kind'] })} className={`${field} bg-white`}>{Object.entries(TRADE_LABELS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        <input aria-label="Trade date" type="date" value={t.on} onChange={(e) => set({ on: e.target.value })} className={field} />
        {t.kind !== 'dividend' && <input aria-label="Units" inputMode="decimal" value={t.units} onChange={(e) => set({ units: e.target.value })} placeholder="units" className={`${field} w-24 text-right`} />}
        {t.kind !== 'bonus' && <input aria-label="Trade amount" inputMode="decimal" value={t.amount} onChange={(e) => set({ amount: e.target.value })} placeholder={t.kind === 'buy' ? 'total cost' : t.kind === 'sell' ? 'total proceeds' : 'amount received'} className={`${field} w-36 text-right`} />}
        {t.kind !== 'bonus' && (
          <select aria-label={t.kind === 'buy' ? 'Paid from' : 'Money went into'} value={t.payAccountId} onChange={(e) => set({ payAccountId: e.target.value })} className={`${field} bg-white`}>
            <option value="">{t.kind === 'buy' ? 'Paid from…' : 'Money went into…'}</option>{pay.map((a) => <option key={a.id} value={a.id}>{accountLabel(a)}</option>)}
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
        {d.price_date && <span className="text-xs text-slate-500">{d.estimated ? `estimated ${Number(d.price).toFixed(2)} today, from ${d.depreciation_rate}% a year` : `latest ${d.price} on ${d.price_date}${d.prices[0]?.source === 'feed' ? ' (fetched)' : ''}`}</span>}
      </div>
      <HoldingSettingsForm d={d} onSaved={onChanged} onError={onError} />
      </> : <HoldingFacts d={d} />}
      {zakatOn && <HoldingZakatCard holdingId={d.id} kind={d.kind} />}
      <Documents d={d} canRecord={canRecord} onChanged={onChanged} onError={onError} />
      <table className="w-full text-xs">
        <thead><tr className="text-left text-slate-400"><th className="p-1">Date</th><th className="p-1">What</th><th className="p-1 text-right">Units</th><th className="p-1 text-right">Amount</th><th className="p-1 text-right">Gain</th></tr></thead>
        <tbody>
          {d.trades.length === 0 && <tr><td colSpan={5} className="p-2 text-slate-500">No trades yet.</td></tr>}
          {d.trades.map((x) => (
            <tr key={x.id} className="border-t border-slate-50"><td className="p-1">{x.on}</td><td className="p-1">{TRADE_LABELS[x.kind]}</td><td className="p-1 text-right font-mono">{Number(x.units) || ''}</td><td className="p-1 text-right font-mono">{Number(x.amount) ? formatMoney(x.amount, currency) : ''}</td><td className={`p-1 text-right font-mono ${gainClass(x.gain)}`}>{x.gain === null ? '' : formatMoney(x.gain, currency)}</td></tr>
          ))}
        </tbody>
      </table>
      {canRecord && d.trades.length === 0 && <button type="button" className="text-xs text-rose-600" onClick={() => { if (window.confirm(`Remove "${d.name}"?`)) act.mutate(() => wwApi.deleteHolding(id)) }}>Remove this holding</button>}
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

/** Month by month value against cost, and against what the same money would have earned at a fixed rate. */
function Performance() {
  const k = useOrgKey()
  const [months, setMonths] = useState(24)
  const [rate, setRate] = useState('7')
  const r = normalizeAmount(rate) ?? '0'
  const q = useQuery({ queryKey: k('portfolio-history', months, r), queryFn: () => wwApi.portfolioHistory({ months, benchmark_rate: r }) })
  const h = q.data
  if (!h || h.points.length < 2) return null
  const last = h.points[h.points.length - 1]
  const ahead = Number(last.value) - Number(last.benchmark)
  return (
    <section className={`${card} space-y-2`} aria-label="Performance">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-medium">How it has done</h3>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <select aria-label="Period" value={months} onChange={(e) => setMonths(Number(e.target.value))} className={`${field} bg-white`}>
            {[12, 24, 36, 60, 120].map((m) => <option key={m} value={m}>last {m / 12 === 1 ? 'year' : `${m / 12} years`}</option>)}
          </select>
          <label className="flex items-center gap-1">compare with <input aria-label="Benchmark rate" inputMode="decimal" value={rate} onChange={(e) => setRate(e.target.value)} className={`${field} w-14 text-right`} />% a year</label>
        </div>
      </div>
      <PerformanceChart points={h.points} currency={h.currency} rate={r} />
      <p className="text-xs text-slate-600">
        {ahead >= 0 ? 'Ahead of' : 'Behind'} {r}% a year by <span className={gainClass(String(ahead))}>{formatMoney(Math.abs(ahead).toFixed(2), h.currency)}</span>. The dashed line is what the same money, put in and taken out on the same days, would be worth at that rate, such as a deposit or inflation.
      </p>
      {h.points.some((x) => !x.all_priced) && <p className="text-xs text-amber-700" role="status">Some months count a holding at what it cost, because it had no price yet.</p>}
      {h.missing_rates.length > 0 && <p className="text-xs text-amber-700" role="status">Left out for want of an exchange rate: {h.missing_rates.join(', ')}.</p>}
      <details className="text-xs"><summary className="cursor-pointer text-slate-500">Figures</summary>
        <table className="w-full mt-1">
          <thead><tr className="text-left text-slate-400"><th className="p-1">Month end</th><th className="p-1 text-right">Value</th><th className="p-1 text-right">Cost</th><th className="p-1 text-right">At {r}%</th></tr></thead>
          <tbody>{h.points.map((x) => <tr key={x.on} className="border-t border-slate-50"><td className="p-1">{x.on}</td><td className="p-1 text-right font-mono">{formatMoney(x.value, h.currency)}</td><td className="p-1 text-right font-mono">{formatMoney(x.cost, h.currency)}</td><td className="p-1 text-right font-mono">{formatMoney(x.benchmark, h.currency)}</td></tr>)}</tbody>
        </table>
      </details>
    </section>
  )
}

const SOURCES: Record<PriceSource, { label: string; kinds: HoldingKind[]; code: string }> = {
  amfi: { label: 'Mutual fund NAV from AMFI', kinds: ['mutual_fund'], code: 'AMFI scheme code, e.g. 120716' },
  coingecko: { label: 'Coin price from CoinGecko', kinds: ['crypto'], code: 'CoinGecko coin id, e.g. bitcoin' },
}
const KEEP_KINDS: HoldingKind[] = ['vehicle', 'property', 'gold', 'other']

function HoldingSettingsForm({ d, onSaved, onError }: { d: HoldingDetail; onSaved: () => void; onError: (e: unknown) => void }) {
  const sources = (Object.keys(SOURCES) as PriceSource[]).filter((s) => SOURCES[s].kinds.includes(d.kind))
  const [source, setSource] = useState<PriceSource | ''>(d.price_source ?? '')
  const [code, setCode] = useState(d.symbol ?? '')
  const [rate, setRate] = useState(d.depreciation_rate ? String(Number(d.depreciation_rate)) : '')
  const [nominee, setNominee] = useState(d.nominee_name ?? '')
  const [notes, setNotes] = useState(d.notes ?? '')
  const save = useMutation({
    mutationFn: () => wwApi.updateHolding(d.id, {
      price_source: source || null, symbol: code.trim() || null, depreciation_rate: normalizeAmount(rate) || null,
      nominee_name: nominee.trim() || null, notes: notes.trim() || null,
    }),
    onSuccess: onSaved, onError,
  })
  return (
    <details className="border-t border-slate-100 pt-2" open={!!(d.nominee_name || d.price_source || d.depreciation_rate)}>
      <summary className="cursor-pointer text-xs text-slate-600">Prices, value and who receives it</summary>
      <div className="grid gap-2 sm:grid-cols-2 mt-2">
        {sources.length > 0 && (
          <label className="text-xs text-slate-600 space-y-1">Automatic daily price
            <select value={source} onChange={(e) => setSource(e.target.value as PriceSource | '')} className={`${field} bg-white w-full`}>
              <option value="">Off: I enter prices</option>{sources.map((s) => <option key={s} value={s}>{SOURCES[s].label}</option>)}
            </select>
          </label>
        )}
        {(source || d.symbol) && (
          <label className="text-xs text-slate-600 space-y-1">Code to look up
            <input value={code} onChange={(e) => setCode(e.target.value)} placeholder={source ? SOURCES[source].code : 'code'} className={`${field} w-full`} />
          </label>
        )}
        {KEEP_KINDS.includes(d.kind) && (
          <label className="text-xs text-slate-600 space-y-1">Loses value each year (optional)
            <span className="flex items-center gap-1"><input inputMode="decimal" value={rate} onChange={(e) => setRate(e.target.value)} placeholder="e.g. 15" className={`${field} w-20 text-right`} />%
              <span className="text-slate-400">estimated from the last valuation until you enter a new one</span></span>
          </label>
        )}
        <label className="text-xs text-slate-600 space-y-1">Who should receive this
          <input value={nominee} onChange={(e) => setNominee(e.target.value)} placeholder="e.g. Asha, my daughter" className={`${field} w-full`} />
          <span className="block text-slate-400">A note for the people you leave. It is not a will or a legal nomination.</span>
        </label>
        <label className="text-xs text-slate-600 space-y-1 sm:col-span-2">Notes
          <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={2} placeholder="Where the papers are, folio number, who to call" className={`${field} w-full`} />
        </label>
      </div>
      <div className="flex justify-end mt-2"><button type="button" className={primary} disabled={save.isPending} onClick={() => save.mutate()}>Save details</button></div>
      {save.isSuccess && <p className="text-xs text-emerald-700 text-right" role="status">Saved</p>}
    </details>
  )
}

/** What a holding's details say, for people who can read but not change it (a nominee, a viewer). */
function HoldingFacts({ d }: { d: HoldingDetail }) {
  const facts: [string, string][] = []
  if (d.price_date) facts.push(['Latest price', d.estimated ? `estimated ${Number(d.price).toFixed(2)} today, from ${d.depreciation_rate}% a year` : `${d.price} on ${d.price_date}`])
  if (d.nominee_name) facts.push(['Who should receive this', d.nominee_name])
  if (d.notes) facts.push(['Notes', d.notes])
  if (!facts.length) return null
  return (
    <dl className="grid gap-x-3 gap-y-1 text-xs sm:grid-cols-[auto_1fr]">
      {facts.map(([k, v]) => <div key={k} className="contents"><dt className="text-slate-500">{k}</dt><dd className="whitespace-pre-wrap">{v}</dd></div>)}
    </dl>
  )
}

function Documents({ d, canRecord, onChanged, onError }: { d: HoldingDetail; canRecord: boolean; onChanged: () => void; onError: (e: unknown) => void }) {
  const act = useMutation({ mutationFn: (fn: () => Promise<unknown>) => fn(), onSuccess: onChanged, onError })
  return (
    <DocumentList docs={d.documents} canRecord={canRecord} hint="Documents: deeds, certificates, policies (PDF, JPEG or PNG)"
      onOpen={(docId) => void openDocument(() => wwApi.holdingDocumentUrl(d.id, docId), onError)}
      onAdd={(f) => act.mutate(() => wwApi.addHoldingDocument(d.id, f))}
      onRemove={(docId) => act.mutate(() => wwApi.deleteHoldingDocument(d.id, docId))} />
  )
}
