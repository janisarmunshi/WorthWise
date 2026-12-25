import { useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { AREAS, FEATURES, STATUS_LABEL, countByStatus, filterFeatures, type DemoId, type Status } from './features'
import { GUIDES, type Guide } from './guides'
import { GuidePanel } from './GuidePanel'

type Filter = Status | 'all'
const FILTERS: { id: Filter; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'built', label: STATUS_LABEL.built },
  { id: 'progress', label: STATUS_LABEL.progress },
  { id: 'planned', label: STATUS_LABEL.planned },
]
const PILL: Record<Status, string> = {
  built: 'bg-[#DDF5E8] text-[#0B6E43]',
  progress: 'bg-[#dbe8f7] text-[#1f4f86]',
  planned: 'bg-[#FFF0CC] text-[#7A4F00]',
}
const HATCH = { backgroundImage: 'repeating-linear-gradient(135deg, rgba(138,106,18,0.08) 0 6px, transparent 6px 12px)' }

const STRIP = [
  { big: '3 zeros', small: 'No price, no ads, no data sold' },
  { big: 'Any currency', small: 'Totals in the one you think in' },
  { big: 'Access per project', small: 'Each person sees only their part' },
  { big: 'Nominees', small: 'Your family can step in if needed' },
]

/** The four facts (pages without their own summary), then every feature and where it stands. */
export function FeatureBoard({ renderDemo, showStrip = true, forBusiness = false }: {
  renderDemo?: (id: DemoId) => ReactNode; showStrip?: boolean; forBusiness?: boolean
}) {
  const [filter, setFilter] = useState<Filter>('all')
  const [guide, setGuide] = useState<Guide | null>(null)
  const opener = useRef<HTMLElement | null>(null)
  const chips = useRef<(HTMLButtonElement | null)[]>([])
  const counts = countByStatus(FEATURES)
  const shown = filterFeatures(FEATURES, filter)

  const onChipKey = (e: KeyboardEvent, i: number) => {
    const last = FILTERS.length - 1
    const next = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? (i === last ? 0 : i + 1)
      : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? (i === 0 ? last : i - 1)
      : e.key === 'Home' ? 0 : e.key === 'End' ? last : -1
    if (next < 0) return
    e.preventDefault()
    setFilter(FILTERS[next].id)
    chips.current[next]?.focus()
  }

  return (
    <>
      {showStrip && <section aria-label="At a glance" className="bg-[#FFFFFF]">
        <ul className="mx-auto grid max-w-6xl grid-cols-2 gap-x-6 gap-y-6 px-5 py-8 md:grid-cols-4 md:px-8">
          {STRIP.map((s) => (
            <li key={s.big}>
              <p className="landing-display text-xl text-[#1A1A1A]">{s.big}</p>
              <p className="mt-1 text-sm text-[#4A5550]">{s.small}</p>
            </li>
          ))}
        </ul>
      </section>}

      <section id="features" className="scroll-mt-4">
        <div className="mx-auto max-w-6xl px-5 py-20 md:px-8">
          {forBusiness ? (
            <>
              <h2 className="landing-display max-w-2xl text-3xl text-[#1A1A1A] md:text-4xl">For family businesses and accountants</h2>
              <p className="mt-4 max-w-2xl leading-relaxed text-[#4A5550]">
                The same book also keeps proper accounts: journals, budgets, loans and reports. Here is everything it does, and what is coming next.
              </p>
            </>
          ) : (
            <h2 className="landing-display max-w-2xl text-3xl text-[#1A1A1A] md:text-4xl">Everything CountPanda does, and what&apos;s coming</h2>
          )}
          <div role="radiogroup" aria-label="Show features by status" className="mt-8 flex flex-wrap gap-2">
            {FILTERS.map((c, i) => {
              const on = filter === c.id
              return (
                <button key={c.id} type="button" role="radio" aria-checked={on} tabIndex={on ? 0 : -1}
                  ref={(el) => { chips.current[i] = el }}
                  onClick={() => setFilter(c.id)} onKeyDown={(e) => onChipKey(e, i)}
                  className={`landing-focus rounded-full border px-4 py-2 text-sm font-medium ${on ? 'border-[#1A1A1A] bg-[#1A1A1A] text-[#F4FBF6]' : 'border-[#1A1A1A]/30 bg-[#FFFFFF] text-[#1A1A1A] hover:bg-[#1A1A1A]/5'}`}>
                  {c.label} <span className={on ? 'text-[#F4FBF6]/80' : 'text-[#4A5550]'}>{c.id === 'all' ? FEATURES.length : counts[c.id]}</span>
                </button>
              )
            })}
          </div>

          {shown.length === 0 && <p className="mt-10">Nothing here right now.</p>}
          {AREAS.map((area) => {
            const tiles = shown.filter((f) => f.area === area.id)
            if (tiles.length === 0) return null
            return (
              <div key={area.id} className="mt-10">
                <h3 className="landing-display text-xl text-[#1A1A1A]">{area.title}</h3>
                <ul className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                  {tiles.map((f) => {
                    const g = f.guide ? GUIDES.find((x) => x.id === f.guide) : undefined
                    return (
                      <li key={f.id} style={f.status === 'planned' ? HATCH : undefined}
                        className={`flex flex-col rounded-xl p-4 ${f.status === 'planned' ? 'border border-dashed border-[#0E8250] bg-[#FFF8E6]' : 'border border-[#1A1A1A]/15 bg-[#FFFFFF]'}`}>
                        <div className="flex items-start justify-between gap-3">
                          <h4 className="font-semibold text-[#1A1A1A]">{f.title}</h4>
                          <span className={`shrink-0 rounded-full px-2.5 py-0.5 text-xs font-medium ${PILL[f.status]}`}>{STATUS_LABEL[f.status]}</span>
                        </div>
                        <p className="mt-2 text-sm leading-relaxed">{f.line}</p>
                        {f.status !== 'planned' && f.demo && renderDemo?.(f.demo)}
                        {g && f.status !== 'planned' && (
                          <button type="button" onClick={(e) => { opener.current = e.currentTarget; setGuide(g) }}
                            className="landing-focus mt-3 self-start rounded text-sm font-medium text-[#1A1A1A] underline">
                            How it works<span className="sr-only">: {f.title}</span>
                          </button>
                        )}
                      </li>
                    )
                  })}
                </ul>
              </div>
            )
          })}
        </div>
      </section>
      {guide && <GuidePanel guide={guide} opener={opener.current} onClose={() => setGuide(null)} />}
    </>
  )
}
