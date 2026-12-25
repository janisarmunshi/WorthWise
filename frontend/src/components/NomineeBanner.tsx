import { useEffect } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { wwApi } from '@/lib/api'
import { startLogin } from '@/lib/auth'
import { goToTab } from '@/lib/nav'
import { scopeText } from '@/lib/nominee'
import { useSession } from '@/lib/store'

/** Shown while reading another organization as its nominee: read-only, with a way back. */
export function NomineeBanner() {
  const viewing = useSession((s) => s.viewingAs)
  const exit = useSession((s) => s.exitNomineeView)
  const qc = useQueryClient()
  // check every minute that the access is still open; leave the view as soon as it is not
  const nominations = useQuery({
    queryKey: ['nominations', 'banner'], queryFn: wwApi.myNominations, enabled: !!viewing,
    refetchInterval: 60_000, refetchIntervalInBackground: true,
  })
  useEffect(() => {
    if (!viewing || !nominations.data) return
    const still = nominations.data.some((n) => n.org_id === viewing.orgId && n.status === 'open')
    if (!still) { exit(); qc.clear(); goToTab('dashboard') }
  }, [viewing, nominations.data, exit, qc])
  if (!viewing) return null
  const mine = nominations.data?.find((n) => n.org_id === viewing.orgId)
  const scope = mine ? scopeText(mine.all_projects, mine.project_names) : ''
  return (
    <div className="bg-amber-50 border-b border-amber-200 px-4 py-2 text-sm text-amber-900 flex flex-wrap items-center justify-between gap-2" role="status">
      <span>You are viewing <strong>{viewing.name}</strong>{scope ? ` (${scope})` : ''} as a nominee. Read-only: nothing here can be changed.</span>
      <button type="button" onClick={() => { exit(); qc.clear(); goToTab('dashboard') }}
        className="px-3 py-1 rounded-lg border border-amber-300 hover:bg-amber-100">Back to my own books</button>
    </div>
  )
}

/** A nominee email link opened while signed out. */
export function NomineeWelcome() {
  return (
    <div className="min-h-screen flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-white rounded-2xl shadow-xl p-8 space-y-4">
        <h1 className="text-xl font-bold">You have been named a nominee</h1>
        <p className="text-sm text-slate-600">
          Someone has chosen you to be able to ask for read-only access to their CountPanda if something happens to them.
          Sign in, or create a free account with the email the invitation was sent to, to accept.
        </p>
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={() => void startLogin()} className="px-4 py-2 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg text-sm font-medium">Sign in</button>
          <button type="button" onClick={() => void startLogin({ signup: true })} className="px-4 py-2 border border-slate-300 rounded-lg text-sm">Create free account</button>
        </div>
      </div>
    </div>
  )
}
