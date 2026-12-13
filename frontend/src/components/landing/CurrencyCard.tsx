import { useMemo, useState } from 'react'
import sample from './sample.json'
import { convert, sampleTotal } from './sampleMath'

/** The example family's accounts in three currencies, with a working "show the total in" switch. */
export function CurrencyCard() {
  const currencies = Object.keys(sample.per_base)
  // the sample rates are quoted against the first currency in the file
  const base = currencies[0]
  const [view, setView] = useState(sample.accounts[0].currency)
  const total = useMemo(() => sampleTotal(sample.accounts, sample.per_base, view), [view])
  const money = (amount: number, currency: string) =>
    new Intl.NumberFormat(undefined, { style: 'currency', currency, maximumFractionDigits: 0 }).format(amount)

  return (
    <figure className="rounded-2xl bg-white p-6 shadow-[0_24px_60px_-30px_rgba(14,59,57,0.45)] md:p-8" aria-label="Example: accounts in three currencies, shown as one total">
      <figcaption className="text-sm text-[#5b6763]">An example family, three countries</figcaption>
      <ul className="mt-4 divide-y divide-[#e3ece7]">
        {sample.accounts.map((a) => (
          <li key={a.name} className="flex items-baseline justify-between gap-4 py-3">
            <span>{a.name}</span>
            <span className="landing-figure text-right">{money(a.amount, a.currency)}</span>
          </li>
        ))}
      </ul>
      <div className="mt-6 rounded-xl bg-[#0E3B39] p-5 text-white">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="text-sm text-white/80">Net worth, shown in</span>
          <div role="radiogroup" aria-label="Currency to show the total in" className="flex gap-1 rounded-lg bg-white/10 p-1">
            {currencies.map((c) => (
              <button key={c} role="radio" aria-checked={view === c} onClick={() => setView(c)}
                className={`landing-focus rounded-md px-2.5 py-1 text-sm font-medium ${view === c ? 'bg-white text-[#0E3B39]' : 'text-white/85 hover:text-white'}`}>
                {c}
              </button>
            ))}
          </div>
        </div>
        <p key={view} className="landing-total landing-display mt-3 text-4xl font-bold text-[#E8C47C]" aria-live="polite">
          {money(total, view)}
        </p>
        <p className="mt-1 text-xs text-white/60">Sample figures at rough rates. In WorthWise you record the exchange rates you use.</p>
      </div>
      <p className="mt-4 text-sm text-[#5b6763]">
        Here {money(1, base)} is about {money(convert(1, base, view, sample.per_base), view)}. Change the currency to see the same books from another country.
      </p>
    </figure>
  )
}
