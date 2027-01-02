import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { wwApi } from '@/lib/api'
import { errorText } from '@/lib/errors'

/** "Delete my Zakat data": the person's own Zakat settings, asset details and history in this organization,
 * after typing DELETE. Works with the switch off too. */
export function DeleteZakatData() {
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [typed, setTyped] = useState('')
  const wipe = useMutation({
    mutationFn: () => wwApi.deleteAllZakatData(),
    onSuccess: () => {
      setOpen(false)
      setTyped('')
      void qc.invalidateQueries({ predicate: (q) => q.queryKey.includes('zakat') })
    },
  })
  return (
    <div className="space-y-2">
      {wipe.isSuccess && !open && <p className="text-xs text-emerald-700" role="status">Your Zakat data was deleted.</p>}
      {!open ? (
        <button type="button" onClick={() => { setOpen(true); wipe.reset() }}
          className="px-3 py-1.5 border border-rose-300 text-rose-700 hover:bg-rose-50 text-sm rounded-lg">
          Delete my Zakat data
        </button>
      ) : (
        <div className="space-y-2">
          <p className="text-sm text-slate-700">This deletes your Zakat settings, your private details on each asset and your Zakat history in this organization. It cannot be undone. Your accounts and holdings are not touched.</p>
          <label className="text-sm flex items-center gap-2">
            Type DELETE
            <input value={typed} onChange={(e) => setTyped(e.target.value)} aria-label="Type DELETE to confirm" autoComplete="off"
              className="text-sm border border-slate-300 rounded-lg px-2 py-1.5 w-32" />
          </label>
          <div className="flex gap-2">
            <button type="button" disabled={typed !== 'DELETE' || wipe.isPending} onClick={() => wipe.mutate()}
              className="px-3 py-1.5 bg-rose-700 hover:bg-rose-800 text-white text-sm rounded-lg disabled:opacity-50">
              Delete everything
            </button>
            <button type="button" onClick={() => { setOpen(false); setTyped('') }}
              className="px-3 py-1.5 border border-slate-300 text-slate-700 text-sm rounded-lg">
              Cancel
            </button>
          </div>
          {wipe.isError && <p className="text-xs text-rose-700" role="alert">{errorText(wipe.error, 'Could not delete. Try again.')}</p>}
        </div>
      )}
    </div>
  )
}
