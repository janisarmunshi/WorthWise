import { useState } from 'react'
import { Lock } from 'lucide-react'
import { startLogin } from '@/lib/auth'
import type { CountrySet } from './countries'
import { formatMoney, passbookView, type Viewer } from './passbook'
import { Segmented } from './Segmented'

/** the currency chips on the family book: bamboo, mango and coral tints */
const CHIP_TINTS = ['bg-[#DDF5E8]', 'bg-[#FFF0CC]', 'bg-[#FFE1DE]']

const NOTES: Record<Viewer, (s: CountrySet) => string> = {
  you: () => 'You see every line, including the part only you can see.',
  mum: () => 'Mum sees the House Fund she shares, and her total adds up from that alone. Nothing hints at what else is there.',
  nominee: (s) => `${s.nominee} sees nothing until she asks and the waiting period you chose runs out. Then she sees everything, read only.`,
}

/** The opening of the public pages: the promise on the left, a sample family passbook on the right that
 * changes with who is looking. Everything is worked out in the browser from the country's sample set. */
export function PassbookHero({ set }: { set: CountrySet }) {
  const [viewer, setViewer] = useState<Viewer>('you')
  const [currency, setCurrency] = useState(set.home)
  const [waitOver, setWaitOver] = useState(false)
  const shownCurrency = [set.home, 'GBP', 'USD', 'AED'].includes(currency) ? currency : set.home
  const page = passbookView(set, viewer, shownCurrency, waitOver)
  const currencies = Array.from(new Set([set.home, ...(set.country === 'in' ? ['AED'] : ['GBP']), 'USD']))
  const viewers: { value: Viewer; label: string }[] = [
    { value: 'you', label: `You (${set.you})` },
    { value: 'mum', label: 'Mum' },
    { value: 'nominee', label: `${set.nominee} (nominee)` },
  ]

  return (
    <section className="relative overflow-hidden bg-[#F4FBF6] text-[#1A1A1A]">
      <span aria-hidden="true" className="landing-blob -right-24 -top-24 h-80 w-80 bg-[#FFB627]/25" />
      <span aria-hidden="true" className="landing-blob bottom-[-5rem] left-[38%] h-56 w-56 bg-[#FF6B5E]/15" />
      <div className="relative mx-auto grid max-w-6xl gap-12 px-5 py-14 md:px-8 md:py-20 lg:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)] lg:items-center lg:gap-16">
        <div>
          <h1 className="landing-display max-w-xl text-[2.6rem] leading-[1.06] sm:text-5xl lg:text-[3.6rem]">{set.headline}</h1>
          <p className="mt-6 max-w-lg text-lg leading-relaxed text-[#4A5550]">{set.sub}</p>
          <div className="mt-8 flex flex-wrap gap-3">
            <button onClick={() => void startLogin({ signup: true })}
              className="landing-focus rounded-full bg-[#0E8250] px-6 py-3 font-semibold text-white hover:bg-[#0B6E43]">
              Create free account
            </button>
            <a href="#sharing" className="landing-focus rounded-full border-2 border-[#1A1A1A] bg-white px-6 py-3 font-semibold hover:bg-[#1A1A1A]/5">
              See how sharing works
            </a>
          </div>
          <p className="mt-5 text-sm text-[#4A5550]">Free for ever, every feature. No ads. Your data is never sold.</p>
          <p className="mt-2 text-sm text-[#4A5550]">A Fusion Corporation product. Sign-in secured by authYantra, MarketYantra&apos;s own identity service.</p>
          <p className="mt-2 text-sm text-[#4A5550]">By creating an account you agree to the <a href="/terms/" className="underline">Terms of service</a> and the <a href="/privacy/" className="underline">Privacy notice</a>.</p>
        </div>

        <div className="min-w-0">
          <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
            <div>
              <p className="mb-2 text-sm text-[#4A5550]">Who is looking?</p>
              <Segmented label="Who is looking?" value={viewer} options={viewers} onChange={setViewer} />
            </div>
            <label className="text-sm text-[#4A5550]">
              <span className="mr-2">Total in</span>
              <select value={shownCurrency} onChange={(e) => setCurrency(e.target.value)}
                className="landing-focus min-h-[44px] rounded-full border-2 border-[#1A1A1A] bg-white px-3 py-1.5 text-[#1A1A1A] sm:min-h-0">
                {currencies.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            </label>
          </div>

          {viewer === 'nominee' && (
            <label className="mb-4 flex min-h-[44px] items-center gap-2.5 text-sm text-[#1A1A1A]">
              <input type="checkbox" checked={waitOver} onChange={(e) => setWaitOver(e.target.checked)}
                className="landing-focus h-5 w-5 accent-[#0E8250]" />
              The waiting period is over
            </label>
          )}
          <div className="landing-book relative px-5 py-5 text-[#1A1A1A] sm:px-7 sm:py-6">
            {viewer === 'nominee' && !page.locked && <span className="landing-stamp landing-stamp-corner">Read only</span>}
            <p className="landing-display pr-24 text-lg">The {set.family} family book</p>
            <p className="mt-2 flex flex-wrap gap-1.5" aria-hidden="true">
              {currencies.map((c, i) => <span key={c} className={`landing-chip ${CHIP_TINTS[i % CHIP_TINTS.length]}`}>{c}</span>)}
            </p>
            <ul className="mt-3">
              {page.lines.filter((l) => l.visible).map((l) => {
                const isPrivate = set.rows.find((r) => r.label === l.label)?.scope === 'private'
                return (
                  <li key={l.label} className="landing-book-row flex items-baseline justify-between gap-4 py-2.5">
                    <span className="min-w-0">
                      <span className="font-semibold">{l.who}</span>
                      <span className="text-[#4A5550]"> · {l.label}</span>
                      {isPrivate && l.visible && (
                        <span className="ml-2 inline-flex items-center gap-1 text-xs text-[#4A5550]"><Lock className="h-3 w-3" aria-hidden="true" />Only me</span>
                      )}
                    </span>
                    <span className="landing-figure shrink-0">{formatMoney(l.shown, l.currency)}</span>
                  </li>
                )
              })}
              {page.locked ? (
                <li className="landing-book-row py-6 text-[#4A5550]">
                  Nothing to see yet. {set.nominee} can ask for access; it opens only if {set.you} does not refuse before the waiting period ends.
                </li>
              ) : page.lines.some((l) => !l.visible) && (
                <li className="landing-book-row py-2.5 text-sm text-[#4A5550]">Everything else in this book is not shared with Mum.</li>
              )}
            </ul>
            <div aria-live="polite" aria-atomic="true" className="mt-4 flex flex-wrap items-baseline justify-between gap-2">
              <span className="text-sm text-[#4A5550]">{viewer === 'mum' ? 'Total Mum sees' : 'Family total'}</span>
              <span key={`${viewer}-${shownCurrency}-${waitOver}`} className="landing-total landing-display text-3xl sm:text-4xl">
                {page.locked ? <><span aria-hidden="true">—</span><span className="sr-only">nothing yet</span></> : formatMoney(page.total, page.currency)}
              </span>
            </div>
            <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-2">
              <span className="landing-stamp">Nominee: {set.nominee}</span>
              <span className="text-sm text-[#4A5550]">My sister can request access if something happens to me.</span>
            </div>
          </div>
          <p className="mt-4 min-h-[3rem] text-sm leading-snug text-[#4A5550]" aria-live="polite">{NOTES[viewer](set)}</p>
        </div>
      </div>
    </section>
  )
}
