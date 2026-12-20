import { useRef, useState, type KeyboardEvent } from 'react'
import { startLogin } from '@/lib/auth'
import { AUDIENCES } from './audiences'
import { parseSalary, playgroundBooks, type Viewer } from './playground'

const CURRENCIES = ['INR', 'AED', 'USD', 'GHS']
const VIEWERS: { value: Viewer; label: string }[] = [
  { value: 'owner', label: 'You (owner)' },
  { value: 'member', label: 'Your brother' },
]
const NOTES: Record<Viewer, string> = {
  owner: 'You see both parts. Every column adds up on its own.',
  member: 'Your brother sees the Secondary column as 0. His totals still balance, and nothing hints at what you kept private.',
}

function Segmented<T extends string>({ label, value, options, onChange }: {
  label: string
  value: T
  options: { value: T; label: string }[]
  onChange: (v: T) => void
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([])
  // a radio group: one tab stop, arrows move and choose (the same keys as the feature filters)
  const onKey = (e: KeyboardEvent, i: number) => {
    const last = options.length - 1
    const next = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? (i === last ? 0 : i + 1)
      : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? (i === 0 ? last : i - 1)
      : e.key === 'Home' ? 0 : e.key === 'End' ? last : -1
    if (next < 0) return
    e.preventDefault()
    onChange(options[next].value)
    refs.current[next]?.focus()
  }
  return (
    <div role="radiogroup" aria-label={label} className="flex flex-wrap gap-1.5">
      {options.map((o, i) => {
        const on = o.value === value
        return (
          <button key={o.value} ref={(el) => { refs.current[i] = el }} type="button" role="radio" aria-checked={on} tabIndex={on ? 0 : -1}
            onClick={() => onChange(o.value)} onKeyDown={(e) => onKey(e, i)}
            className={`landing-focus rounded-full border border-[#0E3B39] px-3 py-1.5 text-sm ${on ? 'bg-[#0E3B39] text-white' : 'text-[#0E3B39] hover:bg-[#0E3B39]/10'}`}>
            {o.label}
          </button>
        )
      })}
    </div>
  )
}

/** The opening of the home page: a working sample of primary and secondary parts, entirely in the browser. */
export function Playground() {
  const home = AUDIENCES.home
  const [salary, setSalary] = useState('100000')
  const [pct, setPct] = useState(30)
  const [viewer, setViewer] = useState<Viewer>('owner')
  const [currency, setCurrency] = useState('INR')

  const books = playgroundBooks({ salary, privatePct: pct, viewer, currency })
  const fmt = new Intl.NumberFormat(currency === 'INR' ? 'en-IN' : 'en-US', { maximumFractionDigits: 0 })
  const aed = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 })
  const num = (n: number) => fmt.format(n)
  const secClass = (n: number) => (n === 0 ? 'text-[#9aa8a1]' : 'text-[#8a6118]')

  return (
    <section id="try" className="landing-hero bg-[#0E3B39] text-white">
      <div className="mx-auto grid max-w-6xl items-start gap-10 px-5 pb-20 pt-10 md:px-8 lg:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)] lg:pb-24 lg:pt-16">
        <div className="max-w-xl lg:pt-6">
          <h1 className="landing-display text-[2.6rem] font-bold leading-[1.05] md:text-[3.5rem]">{home.headline}</h1>
          <p className="mt-6 text-lg leading-relaxed text-white/85">{home.intro}</p>
          <div className="mt-8 flex flex-wrap gap-3">
            <button onClick={() => void startLogin({ signup: true })} className="landing-focus-light rounded-md bg-[#E8C47C] px-5 py-3 font-semibold text-[#0E3B39] hover:bg-[#f0d293]">Create free account</button>
            <button onClick={() => void startLogin()} className="landing-focus-light rounded-md border border-white/40 px-5 py-3 font-medium text-white hover:bg-white/10">Sign in</button>
          </div>
          <p className="mt-5 text-sm text-white/65">Free for ever, every feature. No ads, and your data is never sold.</p>
        </div>

        <div className="rounded-2xl bg-[#EEF4F0] p-4 text-[#28322F] shadow-2xl sm:p-6">
          <p className="flex items-center gap-2 text-sm font-medium text-[#0E3B39]">
            <span aria-hidden="true" className="h-2 w-2 rounded-full bg-[#B07D22]" />
            Sample books. Nothing you type leaves this page.
          </p>

          <div className="mt-4 grid gap-6">
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="play-salary" className="text-xs font-semibold uppercase tracking-wide text-[#5b6763]">Salary received, Dubai</label>
                <div className="mt-1 flex items-center rounded-lg border border-[#0E3B39]/30 bg-white focus-within:border-[#B07D22]">
                  <input id="play-salary" value={salary} onChange={(e) => setSalary(e.target.value)} inputMode="decimal" maxLength={12} autoComplete="off"
                    className="landing-focus min-w-0 flex-1 rounded-lg bg-transparent px-3 py-2 text-lg font-semibold tabular-nums text-[#0E3B39]" />
                  <span className="pr-3 text-sm text-[#5b6763]">AED</span>
                </div>
              </div>

              <div>
                <label htmlFor="play-pct" className="text-xs font-semibold uppercase tracking-wide text-[#5b6763]">How much is secondary?</label>
                <p className="mt-0.5 text-xs text-[#5b6763]">Secondary is a private part only you and the people you choose can see.</p>
                <input id="play-pct" type="range" min={0} max={60} step={5} value={pct} onChange={(e) => setPct(Number(e.target.value))}
                  aria-valuetext={`${pct} percent secondary`}
                  className="landing-focus mt-2 w-full accent-[#0E3B39]" />
                {viewer === 'member' && <p className="mt-1 text-xs font-medium text-[#5b6763]">Your split (only you see this)</p>}
                <div className="mt-1 flex flex-wrap justify-between gap-x-3 text-sm">
                  <span>Primary <b className="tabular-nums">{aed.format(books.salaryPrimary)}</b> AED</span>
                  <span className="text-[#8a6118]">Secondary <b className="tabular-nums">{aed.format(books.salarySecondary)}</b> AED</span>
                </div>
              </div>

              <div>
                <p id="play-who" className="text-xs font-semibold uppercase tracking-wide text-[#5b6763]">Who is looking?</p>
                <div className="mt-1.5"><Segmented label="Who is looking" value={viewer} options={VIEWERS} onChange={setViewer} /></div>
                <p className="mt-2 min-h-[2.5rem] text-xs leading-snug text-[#5b6763]" aria-live="polite">{NOTES[viewer]}</p>
              </div>

              <div>
                <p className="text-xs font-semibold uppercase tracking-wide text-[#5b6763]">Show totals in</p>
                <div className="mt-1.5"><Segmented label="Show totals in" value={currency} options={CURRENCIES.map((c) => ({ value: c, label: c }))} onChange={setCurrency} /></div>
              </div>
            </div>

            <div className="min-w-0">
              <div className="overflow-x-auto">
              <table className="w-full whitespace-nowrap text-[13px] tabular-nums sm:text-sm">
                <caption className="sr-only">Sample accounts in {currency}</caption>
                <thead>
                  <tr className="text-xs font-medium text-[#5b6763]">
                    <th scope="col" className="py-1 pr-2 text-left font-medium">Account</th>
                    <th scope="col" className="px-1.5 py-1 text-right font-medium">Primary</th>
                    <th scope="col" className="px-1.5 py-1 text-right font-medium">Secondary</th>
                    <th scope="col" className="py-1 pl-1.5 text-right font-medium">Total</th>
                  </tr>
                </thead>
                <tbody className="tabular-nums">
                  {books.rows.map((r) => (
                    <tr key={r.name} className="border-t border-[#0E3B39]/15">
                      <th scope="row" className="whitespace-normal py-2 pr-2 text-left font-normal">{r.name}</th>
                      <td className="px-1.5 py-2 text-right">{num(r.primary)}</td>
                      <td className={`px-1.5 py-2 text-right ${secClass(r.secondary)}`}>{num(r.secondary)}</td>
                      <td className="py-2 pl-1.5 text-right">{num(r.total)}</td>
                    </tr>
                  ))}
                  <tr className="border-t-2 border-[#0E3B39] font-bold text-[#0E3B39]">
                    <th scope="row" className="whitespace-normal py-2 pr-2 text-left font-bold">Net worth</th>
                    <td className="px-1.5 py-2 text-right">{num(books.netWorth.primary)}</td>
                    <td className={`px-1.5 py-2 text-right ${books.netWorth.secondary === 0 ? 'text-[#9aa8a1]' : 'text-[#8a6118]'}`}>{num(books.netWorth.secondary)}</td>
                    <td className="py-2 pl-1.5 text-right">{num(books.netWorth.total)}</td>
                  </tr>
                </tbody>
              </table>
              </div>
              <div className="landing-networth-card mt-4 flex flex-wrap items-end justify-between gap-x-3 gap-y-1 rounded-xl bg-[#0E3B39] px-4 py-3">
                <div className="min-w-0 max-w-full">
                  <p className="text-xs text-white/70">Net worth</p>
                  <p key={`${currency}-${viewer}-${books.netWorth.total}`} className="landing-total landing-display landing-networth whitespace-nowrap font-extrabold text-[#E8C47C]" aria-live="polite">
                    {currency} {num(books.netWorth.total)}
                  </p>
                </div>
                <p className="text-right text-xs text-white/70">{viewer === 'owner' ? 'Primary + Secondary' : 'What your brother sees'}</p>
              </div>
              {parseSalary(salary) === 0 && <p className="mt-2 text-xs text-[#5b6763]">Type a salary to see it split.</p>}
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}
