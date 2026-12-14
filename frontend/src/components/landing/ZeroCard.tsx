/** The three promises as one picture: nothing to pay, no ads, no data sold. */
export function ZeroCard() {
  return (
    <figure className="rounded-2xl bg-white p-6 shadow-[0_24px_60px_-30px_rgba(0,0,0,0.6)] md:p-8" aria-label="Three zeros: nothing to pay, no ads, no data sold">
      <figcaption className="text-sm text-[#5b6763]">What WorthWise costs you</figcaption>
      <ul className="mt-4 grid grid-cols-3 gap-3 text-center">
        {ZEROS.map((z) => (
          <li key={z.label} className="rounded-xl bg-[#EEF4F0] px-2 py-5">
            <span className="landing-display block text-6xl font-bold leading-none text-[#B07D22]">0</span>
            <span className="mt-2 block text-sm font-medium text-[#0E3B39]">{z.label}</span>
          </li>
        ))}
      </ul>
      <div className="mt-6 rounded-xl bg-[#0E3B39] p-5 text-white">
        <p className="text-sm text-white/80">If it earns its place</p>
        <p className="landing-display mt-1 text-2xl font-bold text-[#E8C47C]">Pay what you think it is worth</p>
        <p className="mt-1 text-xs text-white/60">Every contribution goes into making WorthWise better.</p>
      </div>
    </figure>
  )
}

const ZEROS = [{ label: 'to pay, ever' }, { label: 'adverts' }, { label: 'data sold' }]
