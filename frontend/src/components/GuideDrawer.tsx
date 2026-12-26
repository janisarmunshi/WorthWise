import { useEffect, useId, useRef } from 'react'
import { GUIDES, type GuideId } from '@/components/landing/guides'

/** One of the home page's guides, opened inside the app as a side panel. */
export function GuideDrawer({ guide, onClose }: { guide: GuideId | null; onClose: () => void }) {
  const g = guide ? GUIDES.find((x) => x.id === guide) : undefined
  const titleId = useId()
  const closeRef = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (!g) return
    closeRef.current?.focus()
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [g, onClose])
  if (!g) return null
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/30" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <aside role="dialog" aria-modal="true" aria-labelledby={titleId} className="h-full w-full max-w-md overflow-y-auto bg-white p-6 shadow-xl">
        <div className="mb-4 flex items-start justify-between gap-4">
          <h2 id={titleId} className="text-lg font-semibold text-slate-900">{g.title}</h2>
          <button ref={closeRef} type="button" onClick={onClose} className="rounded px-2 py-1 text-sm text-slate-600 hover:bg-slate-100">Close</button>
        </div>
        <p className="text-sm text-slate-700">{g.what}</p>
        <ol className="mt-4 list-decimal space-y-2 pl-5 text-sm text-slate-700">
          {g.steps.map((s) => <li key={s}>{s}</li>)}
        </ol>
        <p className="mt-4 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-900">{g.tip}</p>
      </aside>
    </div>
  )
}
