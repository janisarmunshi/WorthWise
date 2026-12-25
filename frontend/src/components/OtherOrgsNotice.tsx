import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSession } from '@/lib/store'
import { listMyOrgs, switchOrg } from '@/lib/auth'
import { otherOrgs } from '@/lib/orgs'

/**
 * Shown on a screen that only an empty organization produces (the set-up guide, "no projects yet").
 * Someone invited to another organization often lands here first, because the organization they
 * opened CountPanda in is the one made for them at their first sign-in.
 */
export function OtherOrgsNotice() {
  const qc = useQueryClient()
  const { claims, orgId } = useSession()
  const orgs = useQuery({ queryKey: ['my-orgs', claims?.sub, orgId], queryFn: listMyOrgs })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const others = otherOrgs(orgs.data, orgId)
  if (others.length === 0) return null

  const go = async (id: string) => {
    setBusy(true)
    setError(null)
    try {
      await switchOrg(id, () => qc.clear()) // the cache is emptied before the new organization is published
    } catch {
      setError('Could not switch organization. Try again, or pick it from the list at the top.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="max-w-2xl mx-auto mb-4 rounded-xl border border-sky-200 bg-sky-50 px-4 py-3 text-sm text-sky-900" role="status">
      <p className="font-medium">Were you invited to an existing organization?</p>
      <p className="mt-0.5">
        You are also a member of {others.map((o) => o.name).join(', ')}. This screen is for a new, empty organization: if you
        were invited to use an existing one, switch to it instead of setting this one up.
      </p>
      <div className="mt-2 flex flex-wrap gap-2">
        {others.map((o) => (
          <button key={o.id} type="button" disabled={busy} onClick={() => void go(o.id)} className="px-3 py-1.5 bg-sky-700 hover:bg-sky-800 disabled:opacity-60 text-white rounded-lg">
            Switch to {o.name}
          </button>
        ))}
      </div>
      {error && <p className="mt-2 text-rose-700" role="alert">{error}</p>}
    </div>
  )
}
