import { useQuery } from '@tanstack/react-query'
import { wwApi } from '@/lib/api'
import { useOrgKey, useSession } from '@/lib/store'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5'

/** "Assigned to" for a subscription: the members who can see it in this project, or nobody.
 * A stored assignee who can no longer see it stays selected, marked "(no access)", until changed. */
export function AssigneeSelect({ projectId, value, onChange, stored }: {
  projectId: string
  value: string
  onChange: (userId: string) => void
  stored?: { name: string | null; hasAccess: boolean }
}) {
  const k = useOrgKey()
  const sub = useSession((s) => s.claims?.sub)
  const people = useQuery({
    queryKey: k('recurring-people', projectId, sub),
    queryFn: () => wwApi.recurringPeople(projectId),
    enabled: !!projectId,
  })
  const list = people.data ?? []
  const missing = value && !list.some((p) => p.user_id === value)
  return (
    <select aria-label="Assigned to" value={value} onChange={(e) => onChange(e.target.value)} className={field}>
      <option value="">Nobody</option>
      {list.map((p) => <option key={p.user_id} value={p.user_id}>{p.name}</option>)}
      {missing && (
        <option value={value}>{`${stored?.name ?? 'Someone'}${stored?.hasAccess === false ? ' (no access)' : ''}`}</option>
      )}
    </select>
  )
}
