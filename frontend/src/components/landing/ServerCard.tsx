/** What a self-hosted CountPanda includes. */
export function ServerCard() {
  return (
    <figure className="rounded-2xl bg-[#FFFFFF] p-6 shadow-[0_24px_60px_-30px_rgba(43,29,22,0.45)] md:p-8" aria-label="What running CountPanda on your own server includes">
      <figcaption className="text-sm text-[#4A5550]">CountPanda on your own server</figcaption>
      <ul className="mt-4 divide-y divide-[#D5E5DB]">
        {ITEMS.map((i) => (
          <li key={i.title} className="flex gap-3 py-3">
            <span aria-hidden="true" className="mt-0.5 inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-[#1A1A1A] text-[11px] font-bold text-[#FFB627]">✓</span>
            <span><span className="font-medium text-[#1A1A1A]">{i.title}</span><span className="block text-sm text-[#4A5550]">{i.text}</span></span>
          </li>
        ))}
      </ul>
      <div className="mt-6 rounded-xl bg-[#1A1A1A] p-5 text-[#F4FBF6]">
        <p className="text-sm text-[#F4FBF6]/80">Upgrades after setup</p>
        <p className="landing-display mt-1 text-2xl text-[#FFB627]">Installed for you, no extra cost</p>
        <p className="mt-1 text-xs text-[#F4FBF6]/60">One small fee for the setup; nothing after that.</p>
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
