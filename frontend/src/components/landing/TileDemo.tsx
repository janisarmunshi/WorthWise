import { useState, type ReactNode } from 'react'
import type { DemoId } from './features'
import { budgetState, holdingGain, monthsToRepay } from './demos'

const inr = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 })
const rupees = (n: number) => `₹${inr.format(n)}`

const LOAN = { principal: 2350000, rate: 8.5, emi: 25000, prepay: 200000 }
const BUDGET = 20000
const BUDGET_WORDS = { under: 'Under budget', near: 'Near the limit', over: 'Over budget' }
const BUDGET_COLOUR = { under: 'text-[#3F5A2A]', near: 'text-[#6B4F10]', over: 'text-[#B3261E]' }
const IMPORTS = {
  CSV: '12/03/2026,Grocer,-1240.00 parsed as 12 Mar, Grocer, ₹1,240',
  OFX: '<STMTTRN> 20260312 -1240.00 Grocer parsed as 12 Mar, Grocer, ₹1,240',
  QIF: 'D12/03/2026 T-1240.00 PGrocer parsed as 12 Mar, Grocer, ₹1,240',
}
const SAMPLE_ENTRIES = [
  { what: 'Rent, March', amount: 18000 },
  { what: 'Rent, advance top-up', amount: 7000 },
]

const box = 'mt-3 rounded-lg bg-[#EFE6D8] p-3 text-sm'
const chip = (on: boolean) =>
  `landing-focus rounded-full border border-[#2B1D16] px-3 py-1 text-xs ${on ? 'bg-[#2B1D16] text-[#EFE6D8]' : 'text-[#2B1D16] hover:bg-[#2B1D16]/10'}`

function Switch({ label, on, onChange }: { label: string; on: boolean; onChange: (v: boolean) => void }) {
  return (
    <button type="button" role="switch" aria-checked={on} onClick={() => onChange(!on)}
      className="landing-focus flex items-center gap-2 rounded text-left text-sm text-[#2B1D16]">
      <span aria-hidden="true" className={`flex h-5 w-9 shrink-0 items-center rounded-full p-0.5 transition-colors motion-reduce:transition-none ${on ? 'bg-[#2B1D16]' : 'bg-[#2B1D16]/30'}`}>
        <span className={`h-4 w-4 rounded-full bg-[#F7F2EA] transition-transform motion-reduce:transition-none ${on ? 'translate-x-4' : ''}`} />
      </span>
      {label}
    </button>
  )
}

const Live = ({ children }: { children: ReactNode }) => <div aria-live="polite" className="mt-2">{children}</div>

const monthsText = (m: number) => (Number.isFinite(m) ? `${m} months` : 'never')

function Loan() {
  const [prepay, setPrepay] = useState(false)
  const before = monthsToRepay(LOAN.principal, LOAN.rate, LOAN.emi)
  const after = monthsToRepay(LOAN.principal - LOAN.prepay, LOAN.rate, LOAN.emi)
  return (
    <div className={box}>
      <p>{rupees(LOAN.principal)} at {LOAN.rate}%, EMI {rupees(LOAN.emi)}</p>
      <div className="mt-2"><Switch label={`Prepay ${rupees(LOAN.prepay)}`} on={prepay} onChange={setPrepay} /></div>
      <Live>
        <p key={String(prepay)} className="landing-total">{prepay ? `Months left: ${monthsText(before)} before, ${monthsText(after)} after` : `Months left: ${monthsText(before)}`}</p>
      </Live>
    </div>
  )
}

function Nominee() {
  const [on, setOn] = useState(false)
  return (
    <div className={box}>
      <Switch label="90 days without signing in" on={on} onChange={setOn} />
      <Live><p key={String(on)} className="landing-total">{on ? 'Handover starts after the waiting period you set' : 'Nothing changes while you keep signing in'}</p></Live>
    </div>
  )
}

function Budget() {
  const [spent, setSpent] = useState(15000)
  const state = budgetState(spent, BUDGET)
  return (
    <div className={box}>
      <label htmlFor="demo-budget" className="block text-xs font-semibold uppercase tracking-wide text-[#5E4A3C]">Spent this month</label>
      <input id="demo-budget" type="range" min={0} max={25000} step={500} value={spent}
        onChange={(e) => setSpent(Number(e.target.value))} className="landing-focus mt-1 w-full accent-[#2B1D16]" />
      <Live>
        <p>{rupees(spent)} of {rupees(BUDGET)}: <span key={state} className={`landing-total font-semibold ${BUDGET_COLOUR[state]}`}>{BUDGET_WORDS[state]}</span></p>
      </Live>
    </div>
  )
}

function Investment() {
  const [now, setNow] = useState(120)
  const g = holdingGain(100, 100, now)
  const sign = g.amount > 0 ? '+' : g.amount < 0 ? '-' : ''
  const gain = `${sign}${rupees(Math.abs(g.amount))} (${sign}${Math.abs(g.pct).toFixed(0)}%)`
  return (
    <div className={box}>
      <div className="flex justify-between text-xs font-semibold uppercase tracking-wide text-[#5E4A3C]">
        <label htmlFor="demo-price">Price now</label><span className="tabular-nums" aria-hidden="true">{rupees(now)}</span>
      </div>
      <input id="demo-price" type="range" min={80} max={160} step={1} value={now} aria-valuetext={rupees(now)}
        onChange={(e) => setNow(Number(e.target.value))} className="landing-focus mt-1 w-full accent-[#2B1D16]" />
      <p className="mt-1 text-xs text-[#5E4A3C]">100 units bought at ₹100</p>
      <Live>
        <p key={Math.sign(g.amount)} className="landing-total">Gain: {gain}</p>
      </Live>
    </div>
  )
}

function Import() {
  const [kind, setKind] = useState<keyof typeof IMPORTS | null>(null)
  return (
    <div className={box}>
      <div role="group" aria-label="Statement format" className="flex gap-1.5">
        {(Object.keys(IMPORTS) as (keyof typeof IMPORTS)[]).map((k) => (
          <button key={k} type="button" aria-pressed={kind === k} onClick={() => setKind(k)} className={chip(kind === k)}>{k}</button>
        ))}
      </div>
      <Live><p key={kind ?? 'none'} className="landing-total">{kind ? IMPORTS[kind] : 'Pick a format to see a sample line.'}</p></Live>
    </div>
  )
}

function Vault() {
  const [shown, setShown] = useState(false)
  return (
    <div className={box}>
      <p>Card number: <span className="font-mono tabular-nums">{shown ? '4111 2222 3333 4444' : '•••• •••• •••• 4444'}</span></p>
      <button type="button" aria-pressed={shown} onClick={() => setShown(!shown)}
        className="landing-focus mt-2 rounded border border-[#2B1D16] px-3 py-1 text-xs text-[#2B1D16] hover:bg-[#2B1D16]/10">{shown ? 'Hide' : 'Reveal'}</button>
      <Live>{shown && <p className="landing-total">Reveal logged: you, just now</p>}</Live>
    </div>
  )
}

function Drill() {
  const [open, setOpen] = useState(false)
  const total = SAMPLE_ENTRIES.reduce((s, e) => s + e.amount, 0)
  return (
    <div className={box}>
      <p>Housing, March:{' '}
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}
          className="landing-focus rounded font-semibold tabular-nums text-[#2B1D16] underline">{rupees(total)}</button>
      </p>
      <Live>
        {open && (
          <ul className="landing-total">
            {SAMPLE_ENTRIES.map((e) => (
              <li key={e.what} className="flex justify-between gap-3"><span>{e.what}</span><span className="tabular-nums">{rupees(e.amount)}</span></li>
            ))}
          </ul>
        )}
      </Live>
    </div>
  )
}

function Reminder() {
  return (
    <div className={box}>
      <p className="text-xs font-semibold uppercase tracking-wide text-[#5E4A3C]">Sample email</p>
      <p className="mt-1 font-medium text-[#2B1D16]">Subject: A gentle reminder from Asha</p>
      <p className="mt-1">Hi Ravi, a small reminder that {rupees(15000)} from February is still open. Whenever you can. Thank you.</p>
    </div>
  )
}

const DEMOS: Record<DemoId, () => ReactNode> = {
  loan: () => <Loan />, nominee: () => <Nominee />, budget: () => <Budget />, investment: () => <Investment />,
  import: () => <Import />, vault: () => <Vault />, drill: () => <Drill />, reminder: () => <Reminder />,
}

/** A small control inside a feature tile. Everything here is sample data and stays in the browser. */
export function TileDemo({ id }: { id: DemoId }) {
  return <>{DEMOS[id]()}</>
}
