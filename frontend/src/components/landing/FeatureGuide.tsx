import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { GUIDES } from './guides'

/** One feature at a time: what it does, how you use it, and one useful detail. */
export function FeatureGuide() {
  const [active, setActive] = useState<string>(GUIDES[0].id)
  const tabs = useRef<(HTMLButtonElement | null)[]>([])
  const current = GUIDES.find((g) => g.id === active) ?? GUIDES[0]
  // on a phone the list scrolls sideways: keep the chosen feature in sight
  // a card's "How it works" opens its feature here
  useEffect(() => {
    const pick = (e: Event) => {
      const id = (e as CustomEvent<string>).detail
      if (GUIDES.some((g) => g.id === id)) setActive(id)
    }
    window.addEventListener('ww-guide', pick)
    return () => window.removeEventListener('ww-guide', pick)
  }, [])
  const shown = useRef(active)
  useEffect(() => {
    if (shown.current === active) return // not on page load, only when the choice changes
    shown.current = active
    const i = GUIDES.findIndex((g) => g.id === active)
    tabs.current[i]?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' })
  }, [active])

  // arrow keys move between features, as in any tab list
  const onKey = (e: KeyboardEvent, i: number) => {
    const step = e.key === 'ArrowDown' || e.key === 'ArrowRight' ? 1 : e.key === 'ArrowUp' || e.key === 'ArrowLeft' ? -1 : 0
    if (!step && e.key !== 'Home' && e.key !== 'End') return
    e.preventDefault()
    const next = e.key === 'Home' ? 0 : e.key === 'End' ? GUIDES.length - 1 : (i + step + GUIDES.length) % GUIDES.length
    setActive(GUIDES[next].id)
    tabs.current[next]?.focus()
  }

  return (
    <section id="how-it-works" className="mx-auto max-w-6xl px-5 py-20 md:px-8">
      <h2 className="landing-display max-w-2xl text-3xl font-bold text-[#0E3B39] md:text-4xl">How each feature works</h2>
      <p className="mt-3 max-w-2xl leading-relaxed text-[#5b6763]">Pick a feature to see what it does and how you would use it.</p>
      <div className="mt-10 grid gap-6 md:grid-cols-[minmax(0,17rem)_minmax(0,1fr)]">
        <div role="tablist" aria-label="Features" aria-orientation="vertical"
          className="flex gap-2 overflow-x-auto pb-2 md:flex-col md:overflow-visible md:pb-0">
          {GUIDES.map((g, i) => (
            <button
              key={g.id}
              ref={(el) => { tabs.current[i] = el }}
              role="tab"
              id={`tab-${g.id}`}
              aria-selected={active === g.id}
              aria-controls={`panel-${g.id}`}
              tabIndex={active === g.id ? 0 : -1}
              onClick={() => setActive(g.id)}
              onKeyDown={(e) => onKey(e, i)}
              className={`landing-focus shrink-0 rounded-lg px-3 py-2 text-left text-sm font-medium md:shrink ${active === g.id ? 'bg-[#0E3B39] text-white' : 'text-[#0E3B39] hover:bg-white'}`}
            >
              {g.title}
            </button>
          ))}
        </div>
        <div role="tabpanel" id={`panel-${current.id}`} aria-labelledby={`tab-${current.id}`}
          className="rounded-2xl bg-white p-6 md:p-8">
          <h3 className="landing-display text-2xl font-bold text-[#0E3B39]">{current.title}</h3>
          <p className="mt-3 max-w-prose text-lg leading-relaxed">{current.what}</p>
          <h4 className="mt-6 text-sm font-semibold text-[#0E3B39]">How you use it</h4>
          <ol className="mt-2 max-w-prose list-decimal space-y-2 pl-5 leading-relaxed">
            {current.steps.map((s) => <li key={s}>{s}</li>)}
          </ol>
          <p className="mt-6 max-w-prose border-l-2 border-[#B07D22] pl-4 text-sm leading-relaxed text-[#5b6763]">{current.tip}</p>
        </div>
      </div>
    </section>
  )
}
