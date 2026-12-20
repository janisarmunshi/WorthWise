import { useEffect, useRef, type KeyboardEvent } from 'react'
import type { Guide } from './guides'

/** One feature explained: what it does, the steps, and a useful detail. A modal dialog. */
export function GuidePanel({ guide, onClose }: { guide: Guide; onClose: () => void }) {
  const closeRef = useRef<HTMLButtonElement>(null)

  // focus goes in on open and returns to the link that opened it on close
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null
    closeRef.current?.focus()
    return () => opener?.focus?.()
  }, [])

  const onKey = (e: KeyboardEvent) => {
    if (e.key === 'Escape') { e.stopPropagation(); onClose() }
    // the close button is the only control inside, so Tab stays on it
    else if (e.key === 'Tab') { e.preventDefault(); closeRef.current?.focus() }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-[#0E3B39]/60 p-0 sm:items-center sm:p-6"
      onMouseDown={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <div role="dialog" aria-modal="true" aria-labelledby="guide-title" onKeyDown={onKey}
        className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-t-2xl bg-white p-6 text-[#28322F] shadow-xl sm:rounded-2xl">
        <div className="flex items-start justify-between gap-4">
          <h3 id="guide-title" className="landing-display text-2xl font-bold text-[#0E3B39]">{guide.title}</h3>
          <button ref={closeRef} onClick={onClose} aria-label="Close"
            className="landing-focus -mr-2 -mt-1 rounded-md px-3 py-1 text-2xl leading-none text-[#0E3B39] hover:bg-[#EEF4F0]">
            <span aria-hidden="true">&times;</span>
          </button>
        </div>
        <p className="mt-3 leading-relaxed">{guide.what}</p>
        <ol className="mt-4 space-y-2">
          {guide.steps.map((s, i) => (
            <li key={i} className="flex gap-3 leading-relaxed">
              <span aria-hidden="true" className="landing-display mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-[#0E3B39] text-sm font-bold text-white">{i + 1}</span>
              <span>{s}</span>
            </li>
          ))}
        </ol>
        <p className="mt-5 rounded-lg bg-[#E8C47C]/30 p-3 text-sm leading-relaxed text-[#0E3B39]"><strong>Good to know: </strong>{guide.tip}</p>
      </div>
    </div>
  )
}
