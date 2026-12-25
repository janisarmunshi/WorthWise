import { useState } from 'react'
import { Lock } from 'lucide-react'
import { startLogin } from '@/lib/auth'
import type { CountrySet } from './countries'
import { formatMoney, passbookView, type Viewer } from './passbook'
import { Segmented } from './Segmented'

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
    <section className="bg-[#2B1D16] text-[#EFE6D8]">
      <div className="mx-auto grid max-w-6xl gap-12 px-5 py-14 md:px-8 md:py-20 lg:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)] lg:items-center lg:gap-16">
        <div>
          <h1 className="landing-display max-w-xl text-[2.6rem] leading-[1.06] sm:text-5xl lg:text-[3.6rem]">{set.headline}</h1>
          <p className="mt-6 max-w-lg text-lg leading-relaxed text-[#CDBFAA]">{set.sub}</p>
          <div className="mt-8 flex flex-wrap gap-3">
            <button onClick={() => void startLogin({ signup: true })}
              className="landing-focus-light rounded-[3px] bg-[#C9A227] px-5 py-3 font-semibold text-[#2B1D16] hover:bg-[#d9b443]">
              Create free account
            </button>
            <a href="#sharing" className="landing-focus-light rounded-[3px] border border-[#EFE6D8]/50 px-5 py-3 font-medium hover:border-[#EFE6D8]">
              See how sharing works
            </a>
          </div>
          <p className="mt-5 text-sm text-[#CDBFAA]">Free for ever, every feature. No ads. Your data is never sold.</p>
          <p className="mt-2 text-sm text-[#CDBFAA]">A MarketMantra product. Sign-in secured by authYantra, MarketMantra&apos;s own identity service.</p>
        </div>

        <div className="min-w-0">
          <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
            <div>
              <p className="mb-2 text-sm text-[#CDBFAA]">Who is looking?</p>
              <Segmented label="Who is looking?" value={viewer} options={viewers} onChange={setViewer} tone="cocoa" />
            </div>
            <label className="text-sm text-[#CDBFAA]">
              <span className="mr-2">Total in</span>
              <select value={shownCurrency} onChange={(e) => setCurrency(e.target.value)}
                className="landing-focus-light landing-on-cocoa min-h-[44px] rounded-[3px] border border-[#C9A227]/60 bg-[#2B1D16] px-2 py-1.5 text-[#EFE6D8] sm:min-h-0">
                {currencies.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            </label>
          </div>

          {viewer === 'nominee' && (
            <label className="mb-4 flex min-h-[44px] items-center gap-2.5 text-sm text-[#EFE6D8]">
              <input type="checkbox" checked={waitOver} onChange={(e) => setWaitOver(e.target.checked)}
                className="landing-focus-light h-5 w-5 accent-[#C9A227]" />
              The waiting period is over
            </label>
          )}
          <div className="landing-passbook relative rounded-[4px] bg-[#EFE6D8] px-5 py-5 text-[#2B1D16] sm:px-7 sm:py-6">
            {viewer === 'nominee' && !page.locked && <span className="landing-stamp landing-stamp-corner">Read only</span>}
            <p className="landing-display pr-24 text-lg">The {set.family} family book</p>
            <ul className="mt-3">
              {page.lines.filter((l) => l.visible).map((l) => {
                const isPrivate = set.rows.find((r) => r.label === l.label)?.scope === 'private'
                return (
                  <li key={l.label} className="landing-passbook-row flex items-baseline justify-between gap-4 py-2.5">
                    <span className="min-w-0">
                      <span className="font-semibold">{l.who}</span>
                      <span className="text-[#5E4A3C]"> · {l.label}</span>
                      {isPrivate && l.visible && (
                        <span className="ml-2 inline-flex items-center gap-1 text-xs text-[#5E4A3C]"><Lock className="h-3 w-3" aria-hidden="true" />Only me</span>
                      )}
                    </span>
                    <span className="landing-figure shrink-0">{formatMoney(l.shown, l.currency)}</span>
                  </li>
                )
              })}
              {page.locked ? (
                <li className="landing-passbook-row py-6 text-[#5E4A3C]">
                  Nothing to see yet. {set.nominee} can ask for access; it opens only if {set.you} does not refuse before the waiting period ends.
                </li>
              ) : page.lines.some((l) => !l.visible) && (
                <li className="landing-passbook-row py-2.5 text-sm text-[#5E4A3C]">Everything else in this book is not shared with Mum.</li>
              )}
            </ul>
            <div aria-live="polite" aria-atomic="true" className="mt-4 flex flex-wrap items-baseline justify-between gap-2">
              <span className="text-sm text-[#5E4A3C]">{viewer === 'mum' ? 'Total Mum sees' : 'Family total'}</span>
              <span key={`${viewer}-${shownCurrency}-${waitOver}`} className="landing-total landing-display text-3xl sm:text-4xl">
                {page.locked ? <><span aria-hidden="true">—</span><span className="sr-only">nothing yet</span></> : formatMoney(page.total, page.currency)}
              </span>
            </div>
            <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-2">
              <span className="landing-stamp">Nominee: {set.nominee}</span>
              <span className="text-sm text-[#5E4A3C]">My sister can request access if something happens to me.</span>
            </div>
          </div>
          <p className="mt-4 min-h-[3rem] text-sm leading-snug text-[#CDBFAA]" aria-live="polite">{NOTES[viewer](set)}</p>
        </div>
      </div>
    </section>
  )
}
