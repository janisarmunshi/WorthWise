import { useCallback, useEffect, useId, useRef, useState } from 'react'
import { INFO, type InfoId } from '@/lib/info'
import type { GuideId } from '@/components/landing/guides'
import { GuideDrawer } from '@/components/GuideDrawer'

/** The (i) beside a screen title or a field: explains it in place, with an example and, when there is one, the longer guide. */
export function InfoButton({ id, className = '', align = 'left' }: { id: InfoId; className?: string; align?: 'left' | 'right' }) {
  const info = INFO[id]
  const [open, setOpen] = useState(false)
  const [guide, setGuide] = useState<GuideId | null>(null)
  const titleId = useId()
  const buttonRef = useRef<HTMLButtonElement>(null)
  const panelRef = useRef<HTMLDivElement>(null)

  const close = useCallback(() => { setOpen(false); buttonRef.current?.focus() }, [])
  const closeGuide = useCallback(() => { setGuide(null); buttonRef.current?.focus() }, [])

  useEffect(() => {
    if (!open) return
    panelRef.current?.focus()
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') close() }
    const onDown = (e: MouseEvent) => {
      const t = e.target as Node
      if (!panelRef.current?.contains(t) && !buttonRef.current?.contains(t)) close()
    }
    document.addEventListener('keydown', onKey)
    document.addEventListener('mousedown', onDown)
    return () => { document.removeEventListener('keydown', onKey); document.removeEventListener('mousedown', onDown) }
  }, [open, close])

  return (
    <span className={`relative inline-flex align-middle ${className}`}>
      <button
        ref={buttonRef}
        type="button"
        aria-label={`About ${info.title}`}
        aria-expanded={open}
        onClick={() => (open ? close() : setOpen(true))}
        className="inline-flex h-5 w-5 items-center justify-center rounded-full border border-slate-300 text-[11px] font-semibold italic leading-none text-slate-500 hover:border-emerald-600 hover:text-emerald-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500"
      >
        i
      </button>
      {open && (
        <div
          ref={panelRef}
          role="dialog"
          aria-labelledby={titleId}
          tabIndex={-1}
          className={`absolute ${align === 'right' ? 'right-0' : 'left-0'} top-7 z-40 w-80 max-w-[calc(100vw-2rem)] rounded-xl border border-slate-200 bg-white p-4 text-left text-sm font-normal not-italic text-slate-700 shadow-lg focus:outline-none`}
        >
          <h3 id={titleId} className="mb-2 text-base font-semibold text-slate-900">{info.title}</h3>
          <p className="text-xs font-semibold text-slate-500">What it is</p>
          <p className="mb-2">{info.what}</p>
          <p className="text-xs font-semibold text-slate-500">How to use it</p>
          <ul className="mb-2 list-disc space-y-1 pl-5">{info.how.map((h) => <li key={h}>{h}</li>)}</ul>
          <p className="text-xs font-semibold text-slate-500">Example</p>
          <p className="mb-3 rounded-lg bg-slate-50 p-2">{info.example}</p>
          <div className="flex justify-end gap-2">
            {info.guide && (
              <button type="button" onClick={() => { setOpen(false); setGuide(info.guide ?? null) }} className="rounded-lg px-3 py-1.5 text-emerald-700 hover:bg-emerald-50">Read the guide</button>
            )}
            <button type="button" onClick={close} className="rounded-lg px-3 py-1.5 text-slate-600 hover:bg-slate-100">Close</button>
          </div>
        </div>
      )}
      <GuideDrawer guide={guide} onClose={closeGuide} />
    </span>
  )
}
