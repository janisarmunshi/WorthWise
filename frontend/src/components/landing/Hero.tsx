import { startLogin } from '@/lib/auth'
import links from './content.json'
import { AccessCard } from './AccessCard'
import { ServerCard } from './ServerCard'
import type { AudiencePage } from './audiences'
import type { CountrySet } from './countries'

const selfHostMail = () => `mailto:${links.contact_email}?subject=${encodeURIComponent('CountPanda on my own server')}`

/** The dark full-width opening of an audience page: one message and its picture. */
export function Hero({ page, set }: { page: AudiencePage; set: CountrySet }) {
  const selfHostFirst = page.primary === 'selfhost' && !!links.contact_email
  return (
    <section className="landing-hero relative overflow-hidden bg-[#F4FBF6] text-[#1A1A1A]">
      <span aria-hidden="true" className="landing-display pointer-events-none absolute -right-10 top-1/2 -translate-y-1/2 select-none text-[22rem] leading-none text-[#19B36B]/[0.10] md:text-[30rem]">0</span>
      <span aria-hidden="true" className="landing-blob -left-20 -top-20 h-72 w-72 bg-[#FFB627]/25" />
      <div className="relative mx-auto grid max-w-6xl items-center gap-12 px-5 pb-28 pt-10 md:grid-cols-[1.1fr_1fr] md:px-8 md:pb-32 md:pt-16">
        <div className="max-w-xl">
          <h1 className="landing-display text-[2.6rem] leading-[1.05] md:text-[3.5rem]">{page.headline}</h1>
          <p className="mt-6 text-lg leading-relaxed text-[#4A5550]">{page.intro}</p>
          <div className="mt-8 flex flex-wrap gap-3">
            {selfHostFirst ? (
              <a href={selfHostMail()} className="landing-focus rounded-full bg-[#0E8250] px-6 py-3 font-semibold text-white hover:bg-[#0B6E43]">Ask about self-hosting</a>
            ) : (
              <button onClick={() => void startLogin({ signup: true })} className="landing-focus rounded-full bg-[#0E8250] px-6 py-3 font-semibold text-white hover:bg-[#0B6E43]">Create free account</button>
            )}
            <button onClick={() => void startLogin()} className="landing-focus rounded-full border-2 border-[#1A1A1A] bg-white px-6 py-3 font-semibold text-[#1A1A1A] hover:bg-[#1A1A1A]/5">Sign in</button>
          </div>
          <p className="mt-5 text-sm text-[#4A5550]">Free for ever, every feature. No ads, and your data is never sold.</p>
          <p className="mt-2 text-sm text-[#4A5550]">A Fusion Corporation product. Sign-in secured by authYantra, MarketYantra&apos;s own identity service.</p>
          <p className="mt-2 text-sm text-[#4A5550]">By creating an account you agree to the <a href="/terms/" className="underline">Terms of service</a> and the <a href="/privacy/" className="underline">Privacy notice</a>.</p>
        </div>
        <div className="text-[#1A1A1A]">
          {page.visual === 'access' ? <AccessCard set={set} /> : page.visual === 'server' ? <ServerCard /> : null}
        </div>
      </div>
    </section>
  )
}
