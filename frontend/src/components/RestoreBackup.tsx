import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useOrgKey, useSession } from '@/lib/store'
import { useOnboarding } from '@/lib/onboarding'
import { wwApi } from '@/lib/api'

/** Shown to the owner of a new, empty organization: bring the books back from a backup file. */
export function RestoreBackup() {
  const k = useOrgKey()
  const qc = useQueryClient()
  const orgId = useSession((s) => s.orgId)
  const markGuide = useOnboarding((s) => s.set)
  const possible = useQuery({ queryKey: k('restore-possible'), queryFn: wwApi.restorePossible })
  const [file, setFile] = useState<File | null>(null)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const run = useMutation({
    mutationFn: () => wwApi.restoreBackup(file as File),
    onSuccess: (r) => {
      const n = r.restored.transaction ?? 0
      const notes = (r.notes ?? []).join(' ')
      setMsg({ ok: true, text: `Restored: ${n} entr${n === 1 ? 'y' : 'ies'} and everything around them.${notes ? ` ${notes}` : ''}` })
      // the books are set up now: close the set-up guide
      if (orgId) markGuide(orgId, 'done')
      void qc.invalidateQueries()
    },
    onError: (err) => {
      const d = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
      setMsg({ ok: false, text: typeof d === 'string' ? d : 'The backup could not be restored.' })
    },
  })
  if (!possible.data?.possible && !msg) return null
  return (
    <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-2" aria-label="Restore a backup">
      <h2 className="font-semibold">Restore a backup</h2>
      <p className="text-xs text-slate-500">This organization is new and empty, so you can fill it from a CountPanda backup file. Restoring is only possible into an empty organization, so it can never overwrite your books.</p>
      <div className="flex flex-wrap items-center gap-2">
        <input type="file" accept="application/json,.json" aria-label="Backup file" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setMsg(null) }} className="text-sm" />
        <button type="button" disabled={!file || run.isPending} onClick={() => run.mutate()}
          className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white text-sm rounded-lg disabled:opacity-60">
          {run.isPending ? 'Restoring…' : 'Restore'}
        </button>
      </div>
      {msg && <p className={`text-sm ${msg.ok ? 'text-emerald-700' : 'text-rose-600'}`}>{msg.text}</p>}
    </section>
  )
}

