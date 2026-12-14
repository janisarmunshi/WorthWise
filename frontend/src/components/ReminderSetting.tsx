import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { wwApi } from '@/lib/api'
import { useOrgKey, useSession } from '@/lib/store'

const CHOICES = [
  { days: 0, label: 'Off' },
  { days: 1, label: '1 day ahead' },
  { days: 3, label: '3 days ahead' },
  { days: 7, label: '7 days ahead' },
]

/** One email a morning with the bills, salaries and instalments coming up in this organization. */
export function ReminderSetting() {
  const k = useOrgKey()
  const viewing = useSession((s) => s.viewingAs)
  const qc = useQueryClient()
  const q = useQuery({ queryKey: k('my-reminders'), queryFn: wwApi.myReminders, enabled: !viewing })
  const save = useMutation({
    mutationFn: wwApi.setMyReminders,
    onSuccess: (r) => qc.setQueryData(k('my-reminders'), r),
  })
  if (viewing || !q.data) return null
  return (
    <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-2" aria-label="Email reminders">
      <h2 className="font-semibold">Email reminders</h2>
      <p className="text-xs text-slate-500">One email in the morning listing the bills, subscriptions, salaries and loan instalments coming up in this organization, for the projects you can see.</p>
      <label className="text-sm flex items-center gap-2">
        Remind me
        <select value={q.data.days_before} onChange={(e) => save.mutate(Number(e.target.value))} aria-label="How far ahead to remind me"
          className="text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white">
          {CHOICES.map((c) => <option key={c.days} value={c.days}>{c.label}</option>)}
        </select>
        {save.isSuccess && <span className="text-xs text-emerald-700">Saved</span>}
      </label>
    </section>
  )
}
