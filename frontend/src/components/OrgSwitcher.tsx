import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { LogOut } from 'lucide-react'
import { useSession } from '@/lib/store'
import { listMyOrgs, revokeAndSignOut, switchOrg, SwitchOrgError } from '@/lib/auth'
import { goToTab } from '@/lib/nav'

export function OrgSwitcher() {
  const qc = useQueryClient()
  const { claims, orgId } = useSession()
  const orgs = useQuery({ queryKey: ['my-orgs', claims?.sub, orgId], queryFn: listMyOrgs })
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const onSwitch = async (target: string) => {
    if (!target || target === orgId) return
    setError(null)
    setBusy(true)
    try {
      // Cache is cleared before the new org identity is published, so no old-org data leaks.
      await switchOrg(target, () => qc.clear())
    } catch (err) {
      setError(
        err instanceof SwitchOrgError && err.status === 403
          ? "This organization isn't set up for WorthWise"
          : 'Could not switch organization',
      )
    } finally {
      setBusy(false)
    }
  }

  const list = orgs.data ?? []
  const current = list.find((o) => o.id === orgId)

  return (
    <div className="flex items-center gap-3">
      {list.length > 1 ? (
        <select
          value={orgId ?? ''}
          disabled={busy}
          onChange={(e) => void onSwitch(e.target.value)}
          className="text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white"
        >
          {!current && <option value="">select organization</option>}
          {list.map((o) => (
            <option key={o.id} value={o.id}>{o.name}</option>
          ))}
        </select>
      ) : (
        current && <span className="text-sm text-slate-600">{current.name}</span>
      )}
      {error && <span className="text-sm text-red-600">{error}</span>}
      <button type="button" onClick={() => goToTab('profile')} title="Your profile and password" className="ml-2 text-sm text-slate-500 hover:text-slate-800 hover:underline">
        {claims?.name ?? claims?.email ?? claims?.sub}
      </button>
      <button onClick={() => void revokeAndSignOut()} title="Sign out" className="text-slate-400 hover:text-slate-700">
        <LogOut className="h-4 w-4" />
      </button>
    </div>
  )
}
