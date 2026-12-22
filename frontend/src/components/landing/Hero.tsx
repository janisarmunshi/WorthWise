import { startLogin } from '@/lib/auth'
import links from './content.json'
import { AccessCard } from './AccessCard'
import { ServerCard } from './ServerCard'
import type { AudiencePage } from './audiences'
import type { CountrySet } from './countries'

const selfHostMail = () => `mailto:${links.contact_email}?subject=${encodeURIComponent('WorthWise on my own server')}`

/** The dark full-width opening of an audience page: one message and its picture. */
export function Hero({ page, set }: { page: AudiencePage; set: CountrySet }) {
  const selfHostFirst = page.primary === 'selfhost' && !!links.contact_email
  return (
    <section className="landing-hero relative overflow-hidden bg-[#2B1D16] text-[#EFE6D8]">
      <span aria-hidden="true" className="landing-display pointer-events-none absolute -right-10 top-1/2 -translate-y-1/2 select-none text-[22rem] leading-none text-[#EFE6D8]/[0.04] md:text-[30rem]">0</span>
      <div className="relative mx-auto grid max-w-6xl items-center gap-12 px-5 pb-28 pt-10 md:grid-cols-[1.1fr_1fr] md:px-8 md:pb-32 md:pt-16">
        <div className="max-w-xl">
          <h1 className="landing-display text-[2.6rem] leading-[1.05] md:text-[3.5rem]">{page.headline}</h1>
          <p className="mt-6 text-lg leading-relaxed text-[#EFE6D8]/85">{page.intro}</p>
          <div className="mt-8 flex flex-wrap gap-3">
            {selfHostFirst ? (
              <a href={selfHostMail()} className="landing-focus-light rounded-md bg-[#C9A227] px-5 py-3 font-semibold text-[#2B1D16] hover:bg-[#d9b443]">Ask about self-hosting</a>
            ) : (
              <button onClick={() => void startLogin({ signup: true })} className="landing-focus-light rounded-md bg-[#C9A227] px-5 py-3 font-semibold text-[#2B1D16] hover:bg-[#d9b443]">Create free account</button>
            )}
            <button onClick={() => void startLogin()} className="landing-focus-light rounded-md border border-[#EFE6D8]/40 px-5 py-3 font-medium text-[#EFE6D8] hover:bg-[#EFE6D8]/10">Sign in</button>
          </div>
          <p className="mt-5 text-sm text-[#EFE6D8]/65">Free for ever, every feature. No ads, and your data is never sold.</p>
          <p className="mt-2 text-sm text-[#EFE6D8]/65">A MarketMantra product. Sign-in secured by authYantra, MarketMantra&apos;s own identity service.</p>
        </div>
        <div className="text-[#2B1D16]">
          {page.visual === 'access' ? <AccessCard set={set} /> : page.visual === 'server' ? <ServerCard /> : null}
        </div>
      </div>
    </section>
  )
}
