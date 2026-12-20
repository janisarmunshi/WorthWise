/** What a self-hosted WorthWise includes. */
export function ServerCard() {
  return (
    <figure className="rounded-2xl bg-[#F7F2EA] p-6 shadow-[0_24px_60px_-30px_rgba(43,29,22,0.45)] md:p-8" aria-label="What running WorthWise on your own server includes">
      <figcaption className="text-sm text-[#5E4A3C]">WorthWise on your own server</figcaption>
      <ul className="mt-4 divide-y divide-[#DCCFBB]">
        {ITEMS.map((i) => (
          <li key={i.title} className="flex gap-3 py-3">
            <span aria-hidden="true" className="mt-0.5 inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-[#2B1D16] text-[11px] font-bold text-[#C9A227]">✓</span>
            <span><span className="font-medium text-[#2B1D16]">{i.title}</span><span className="block text-sm text-[#5E4A3C]">{i.text}</span></span>
          </li>
        ))}
      </ul>
      <div className="mt-6 rounded-xl bg-[#2B1D16] p-5 text-[#EFE6D8]">
        <p className="text-sm text-[#EFE6D8]/80">Upgrades after setup</p>
        <p className="landing-display mt-1 text-2xl text-[#C9A227]">Installed for you, no extra cost</p>
        <p className="mt-1 text-xs text-[#EFE6D8]/60">One small fee for the setup; nothing after that.</p>
      </div>
    </figure>
  )
}

const ITEMS = [
  { title: 'Runs on a server you control', text: 'Your records never leave your own machine or cloud account.' },
  { title: 'Sign-in included', text: 'authYantra, the same sign-in and access service, set up alongside it.' },
  { title: 'Every feature', text: 'The same app as the hosted version: currencies, projects, roles, reports.' },
  { title: 'Set up with you', text: 'We install it together with your team and check it works before we hand over.' },
]
