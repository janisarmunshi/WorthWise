import { useEffect, useRef } from 'react'
import type { Guide } from './guides'

/** One feature explained: what it does, the steps, and a useful detail. A modal dialog. */
export function GuidePanel({ guide, onClose, opener }: { guide: Guide; onClose: () => void; opener?: HTMLElement | null }) {
  const closeRef = useRef<HTMLButtonElement>(null)
  const onCloseRef = useRef(onClose)
  onCloseRef.current = onClose

  // focus goes in on open and returns to the link that opened it on close; the page behind does not scroll
  useEffect(() => {
    const back = opener ?? (document.activeElement as HTMLElement | null)
    const overflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    closeRef.current?.focus()
    // on the document, so Escape and Tab work wherever focus has landed
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key === 'Escape') { e.preventDefault(); onCloseRef.current() }
      // the close button is the only control inside, so Tab stays on it
      else if (e.key === 'Tab') { e.preventDefault(); closeRef.current?.focus() }
    }
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = overflow
      back?.focus?.()
    }
  }, [opener])

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-[#1A1A1A]/60 p-0 sm:items-center sm:p-6"
      onMouseDown={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <div role="dialog" aria-modal="true" aria-labelledby="guide-title"
        className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-t-2xl bg-[#FFFFFF] p-6 text-[#1A1A1A] shadow-xl sm:rounded-2xl">
        <div className="flex items-start justify-between gap-4">
          <h3 id="guide-title" className="landing-display text-2xl text-[#1A1A1A]">{guide.title}</h3>
          <button ref={closeRef} onClick={onClose} aria-label="Close"
            className="landing-focus -mr-2 -mt-1 rounded-md px-3 py-1 text-2xl leading-none text-[#1A1A1A] hover:bg-[#F4FBF6]">
            <span aria-hidden="true">&times;</span>
          </button>
        </div>
        <p className="mt-3 leading-relaxed">{guide.what}</p>
        <ol className="mt-4 space-y-2">
          {guide.steps.map((s, i) => (
            <li key={i} className="flex gap-3 leading-relaxed">
              <span aria-hidden="true" className="landing-display mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-[#1A1A1A] text-sm text-[#F4FBF6]">{i + 1}</span>
              <span>{s}</span>
            </li>
          ))}
        </ol>
        <p className="mt-5 rounded-lg bg-[#FFB627]/30 p-3 text-sm leading-relaxed text-[#1A1A1A]"><strong>Good to know: </strong>{guide.tip}</p>
      </div>
    </div>
  )
}
