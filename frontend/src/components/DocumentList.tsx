import type { HoldingDocument } from '@/lib/api'

/** Open a document fetched as a blob in a new tab, and free it a minute later. */
export async function openDocument(url: () => Promise<string>, onError: (e: unknown) => void) {
  try {
    const u = await url()
    window.open(u, '_blank', 'noopener')
    setTimeout(() => URL.revokeObjectURL(u), 60000)
  } catch (e) { onError(e) }
}

/** Files kept with a record (a holding's deeds, a loan's proof): list, open, and for those who may change it, add and remove. */
export function DocumentList({ docs, canRecord, hint, onOpen, onAdd, onRemove }: {
  docs: HoldingDocument[]
  canRecord: boolean
  hint: string
  onOpen: (docId: string) => void
  onAdd: (file: File) => void
  onRemove: (docId: string) => void
}) {
  return (
    <div className="border-t border-slate-100 pt-2 space-y-1" aria-label="Documents">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs text-slate-600">{hint}</span>
        {canRecord && <label className="text-xs text-emerald-700 cursor-pointer hover:underline shrink-0">
          Add a document
          <input type="file" accept="application/pdf,image/jpeg,image/png" className="sr-only"
            onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) onAdd(f) }} />
        </label>}
      </div>
      {docs.length === 0 ? <p className="text-xs text-slate-400">None yet.</p> : (
        <ul className="text-xs space-y-0.5">
          {docs.map((doc) => (
            <li key={doc.id} className="flex items-center justify-between gap-2">
              <button type="button" className="text-left text-emerald-700 hover:underline truncate" onClick={() => onOpen(doc.id)}>{doc.name}</button>
              <span className="flex items-center gap-2 text-slate-400">{Math.max(1, Math.round(doc.size / 1024))} KB
                {canRecord && <button type="button" className="tap text-rose-600" aria-label={`Remove ${doc.name}`} onClick={() => { if (window.confirm(`Remove "${doc.name}"?`)) onRemove(doc.id) }}>Remove</button>}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
