import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { wwApi } from '@/lib/api'
import { goToTab } from '@/lib/nav'
import { useOrgKey, useSession } from '@/lib/store'
import { InviteLink } from '@/components/InviteLink'

const KEY = 'ww-invite-card-hidden'

/** A gentle prompt to bring in family: admins invite into this organisation, others share their link. */
export function InviteCard() {
  const k = useOrgKey()
  const canInvite = useSession((s) => s.permissions.includes('member.manage'))
  const viewing = useSession((s) => s.viewingAs)
  const [hidden, setHidden] = useState(() => { try { return localStorage.getItem(KEY) === '1' } catch { return false } })
  const members = useQuery({ queryKey: k('members'), queryFn: wwApi.listMembers, enabled: canInvite && !hidden })
  if (hidden || viewing) return null
  // admins: only while they are on their own
  if (canInvite && (!members.data || members.data.filter((m) => m.is_active).length > 1)) return null
  const hide = () => { setHidden(true); try { localStorage.setItem(KEY, '1') } catch { /* fine */ } }
  return (
    <section className="bg-white rounded-xl border border-emerald-200 p-4 space-y-2" aria-label="Invite a family member">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 className="font-semibold">{canInvite ? 'Invite a family member' : 'Know someone who would like CountPanda?'}</h3>
          <p className="text-sm text-slate-600">
            {canInvite
              ? 'Share the books with the people involved, and choose what each of them can see and do.'
              : 'Send them your link. They get their own free CountPanda; your books stay yours.'}
          </p>
        </div>
        <button type="button" onClick={hide} className="text-xs text-slate-500 hover:underline shrink-0">Not now</button>
      </div>
      {canInvite ? (
        <button type="button" onClick={() => goToTab('members')} className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white text-sm rounded-lg">
          Invite someone
        </button>
      ) : (
        <InviteLink compact />
      )}
    </section>
  )
}
