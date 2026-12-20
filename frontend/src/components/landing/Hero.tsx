import { startLogin } from '@/lib/auth'
import links from './content.json'
import { AccessCard } from './AccessCard'
import { CurrencyCard } from './CurrencyCard'
import { ServerCard } from './ServerCard'
import type { AudiencePage } from './audiences'

const selfHostMail = () => `mailto:${links.contact_email}?subject=${encodeURIComponent('WorthWise on my own server')}`

/** The dark full-width opening of an audience page: one message and its picture. */
export function Hero({ page }: { page: AudiencePage }) {
  const selfHostFirst = page.primary === 'selfhost' && !!links.contact_email
  return (
    <section className="landing-hero relative overflow-hidden bg-[#0E3B39] text-white">
      <span aria-hidden="true" className="landing-display pointer-events-none absolute -right-10 top-1/2 -translate-y-1/2 select-none text-[22rem] font-bold leading-none text-white/[0.04] md:text-[30rem]">0</span>
      <div className="relative mx-auto grid max-w-6xl items-center gap-12 px-5 pb-28 pt-10 md:grid-cols-[1.1fr_1fr] md:px-8 md:pb-32 md:pt-16">
        <div className="max-w-xl">
          <h1 className="landing-display text-[2.6rem] font-bold leading-[1.05] md:text-[3.5rem]">{page.headline}</h1>
          <p className="mt-6 text-lg leading-relaxed text-white/85">{page.intro}</p>
          <div className="mt-8 flex flex-wrap gap-3">
            {selfHostFirst ? (
              <a href={selfHostMail()} className="landing-focus-light rounded-md bg-[#E8C47C] px-5 py-3 font-semibold text-[#0E3B39] hover:bg-[#f0d293]">Ask about self-hosting</a>
            ) : (
              <button onClick={() => void startLogin({ signup: true })} className="landing-focus-light rounded-md bg-[#E8C47C] px-5 py-3 font-semibold text-[#0E3B39] hover:bg-[#f0d293]">Create free account</button>
            )}
            <button onClick={() => void startLogin()} className="landing-focus-light rounded-md border border-white/40 px-5 py-3 font-medium text-white hover:bg-white/10">Sign in</button>
          </div>
          <p className="mt-5 text-sm text-white/65">Free for ever, every feature. No ads, and your data is never sold.</p>
        </div>
        <div className="text-[#28322F]">
          {page.visual === 'access' ? <AccessCard /> : page.visual === 'server' ? <ServerCard /> : <CurrencyCard />}
        </div>
      </div>
    </section>
  )
}
