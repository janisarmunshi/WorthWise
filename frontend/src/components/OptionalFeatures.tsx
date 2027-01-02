import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { wwApi, type OptionalFeatures as OptionalFeaturesBody } from '@/lib/api'
import { errorText } from '@/lib/errors'
import { useSession } from '@/lib/store'
import { Disclaimer } from '@/components/zakat/Disclaimer'
import { DeleteZakatData } from '@/components/zakat/DeleteZakatData'

/** Features each person switches on for themselves. Zakat Manager is off until you switch it on; switching it
 * off hides it and keeps your records. Your own setting, the same in every organization. */
export function OptionalFeatures() {
  const viewing = useSession((s) => s.viewingAs)
  const sub = useSession((s) => s.claims?.sub)
  const KEY = ['optional-features', sub]
  const qc = useQueryClient()
  const q = useQuery({ queryKey: KEY, queryFn: wwApi.getOptionalFeatures, enabled: !viewing })
  const save = useMutation({
    mutationFn: (body: OptionalFeaturesBody) => wwApi.setOptionalFeatures(body),
    onSuccess: (r) => {
      qc.setQueryData(KEY, r)
      void qc.invalidateQueries({ queryKey: ['me'] })
    },
  })
  if (viewing || !q.data) return null
  const on = q.data.zakat_manager
  return (
    <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-3" aria-label="Optional features">
      <h2 className="font-semibold">Optional features</h2>
      <div className="space-y-2">
        <div className="flex items-start justify-between gap-3">
          <div className="space-y-1">
            <h3 className="text-sm font-semibold">Zakat Manager</h3>
            <p className="text-sm text-slate-600">Calculate your annual Zakat, record distributions, track your remaining balance and manage reminders using the Hijri calendar.</p>
            <p className="text-xs text-slate-500">Free for everyone. Only you see it, and only if you switch it on. Switching off hides it and keeps your records.</p>
          </div>
          <button type="button" disabled={save.isPending} onClick={() => save.mutate({ zakat_manager: !on })}
            className={on
              ? 'shrink-0 px-3 py-1.5 border border-slate-300 text-slate-700 hover:bg-slate-50 text-sm rounded-lg disabled:opacity-50'
              : 'shrink-0 px-3 py-1.5 bg-slate-800 hover:bg-slate-900 text-white text-sm rounded-lg disabled:opacity-50'}>
            {on ? 'Switch off' : 'Switch on'}
          </button>
        </div>
        <Disclaimer />
        {save.isError && <p className="text-xs text-rose-700" role="alert">{errorText(save.error, 'Could not save. Try again.')}</p>}
      </div>
      <div className="border-t border-slate-100 pt-3">
        <DeleteZakatData />
      </div>
    </section>
  )
}
