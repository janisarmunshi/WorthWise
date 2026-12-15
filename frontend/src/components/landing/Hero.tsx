import { useEffect, useRef, useState } from 'react'
import { startLogin } from '@/lib/auth'
import links from './content.json'
import { AccessCard } from './AccessCard'
import { CurrencyCard } from './CurrencyCard'
import { ServerCard } from './ServerCard'
import { ZeroCard } from './ZeroCard'
import type { AudiencePage } from './audiences'

export interface Slide {
  headline: string
  intro: string
  visual: 'currency' | 'access' | 'server' | 'zero'
  primary: 'signup' | 'selfhost'
  more?: { label: string; href: string }
}

const selfHostMail = () => `mailto:${links.contact_email}?subject=${encodeURIComponent('WorthWise on my own server')}`

/** The dark full-width opening: one message, or a few that turn over on their own (pausable). */
export function Hero({ slides }: { slides: Slide[] }) {
  const [i, setI] = useState(0)
  const [paused, setPaused] = useState(false)
  const reduce = useRef(typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches)
  const many = slides.length > 1

  useEffect(() => {
    if (!many || paused || reduce.current) return
    const t = setTimeout(() => setI((n) => (n + 1) % slides.length), 7000)
    return () => clearTimeout(t)
  }, [i, paused, many, slides.length])

  const s = slides[i]
  const selfHostFirst = s.primary === 'selfhost' && !!links.contact_email
  return (
    <section className="landing-hero relative overflow-hidden bg-[#0E3B39] text-white"
      onMouseEnter={() => setPaused(true)} onMouseLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)} onBlur={() => setPaused(false)}>
      <span aria-hidden="true" className="landing-display pointer-events-none absolute -right-10 top-1/2 -translate-y-1/2 select-none text-[22rem] font-bold leading-none text-white/[0.04] md:text-[30rem]">0</span>
      <div className="relative mx-auto grid max-w-6xl items-center gap-12 px-5 pb-28 pt-10 md:grid-cols-[1.1fr_1fr] md:px-8 md:pb-32 md:pt-16">
        <div key={i} className="landing-slide max-w-xl" aria-live={many ? 'polite' : undefined}>
          <h1 className="landing-display text-[2.6rem] font-bold leading-[1.05] md:text-[3.5rem]">{s.headline}</h1>
          <p className="mt-6 text-lg leading-relaxed text-white/85">{s.intro}</p>
          <div className="mt-8 flex flex-wrap gap-3">
            {selfHostFirst ? (
              <a href={selfHostMail()} className="landing-focus-light rounded-md bg-[#E8C47C] px-5 py-3 font-semibold text-[#0E3B39] hover:bg-[#f0d293]">Ask about self-hosting</a>
            ) : (
              <button onClick={() => void startLogin({ signup: true })} className="landing-focus-light rounded-md bg-[#E8C47C] px-5 py-3 font-semibold text-[#0E3B39] hover:bg-[#f0d293]">Create free account</button>
            )}
            {s.more ? (
              <a href={s.more.href} className="landing-focus-light rounded-md border border-white/40 px-5 py-3 font-medium text-white hover:bg-white/10">{s.more.label}</a>
            ) : (
              <button onClick={() => void startLogin()} className="landing-focus-light rounded-md border border-white/40 px-5 py-3 font-medium text-white hover:bg-white/10">Sign in</button>
            )}
          </div>
          <p className="mt-5 text-sm text-white/65">Free for ever, every feature. No ads, and your data is never sold.</p>
          {many && (
            <div className="mt-8 flex items-center gap-1">
              <button type="button" aria-label="Previous message" onClick={() => setI((i - 1 + slides.length) % slides.length)}
                className="landing-focus-light icon-btn rounded-full text-lg text-white/70 hover:text-white">‹</button>
              {slides.map((sl, n) => (
                <button key={sl.headline} type="button" aria-label={`Message ${n + 1} of ${slides.length}`} aria-current={n === i}
                  onClick={() => setI(n)}
                  className="landing-focus-light group icon-btn w-auto px-1 rounded-full">
                  <span className={`block h-2 rounded-full transition-all ${n === i ? 'w-8 bg-[#E8C47C]' : 'w-2 bg-white/40 group-hover:bg-white/70'}`} />
                </button>
              ))}
              <button type="button" aria-label="Next message" onClick={() => setI((i + 1) % slides.length)}
                className="landing-focus-light icon-btn rounded-full text-lg text-white/70 hover:text-white">›</button>
            </div>
          )}
        </div>
        <div key={`v${i}`} className="landing-slide text-[#28322F]">
          {s.visual === 'access' ? <AccessCard /> : s.visual === 'server' ? <ServerCard /> : s.visual === 'zero' ? <ZeroCard /> : <CurrencyCard />}
        </div>
      </div>
    </section>
  )
}

/** One slide from an audience page's own message. */
export const slideFor = (page: AudiencePage): Slide => ({
  headline: page.headline, intro: page.intro, visual: page.visual, primary: page.primary,
})
