import { useState } from 'react'
import { useSession } from '@/lib/store'
import { useQuery } from '@tanstack/react-query'
import { listMyOrgs } from '@/lib/auth'
import { displayName, passwordChangeUrl } from '@/lib/profile'
import { InviteLink } from '@/components/InviteLink'
import { Nominees } from '@/components/Nominees'
import { Nominations } from '@/components/Nominations'
import { OptionalFeatures } from '@/components/OptionalFeatures'
import { ReminderSetting } from '@/components/ReminderSetting'
import { NotificationSettings } from '@/components/NotificationSettings'
import { DeleteAccount } from '@/components/DeleteAccount'
import { AppLegalLinks } from '@/legal/LegalLinks'

/** Who you are signed in as, and a way to change your password (done in authYantra, not here). */
export function Profile() {
  // a one-off note from the page before (e.g. "nomination accepted")
  const [flash] = useState(() => { try { const f = sessionStorage.getItem('ww-flash'); sessionStorage.removeItem('ww-flash'); return f } catch { return null } })
  const { claims, orgId, orgRole, viewingAs } = useSession()
  const orgs = useQuery({ queryKey: ['my-orgs', claims?.sub, orgId], queryFn: listMyOrgs })
  const org = (orgs.data ?? []).find((o) => o.id === orgId)
  const url = passwordChangeUrl({
    passwordUrl: import.meta.env.VITE_AUTHYANTRA_PASSWORD_URL,
    consoleUrl: import.meta.env.VITE_AUTHYANTRA_CONSOLE_URL,
    issuer: import.meta.env.VITE_OIDC_ISSUER,
  })
  return (
    <div className="max-w-xl space-y-4">
      <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-3" aria-label="Profile">
        <h2 className="font-semibold">Your profile</h2>
        <dl className="grid grid-cols-[8rem_1fr] gap-y-1.5 text-sm">
          <dt className="text-slate-500">Name</dt><dd>{displayName(claims)}</dd>
          <dt className="text-slate-500">Email</dt><dd>{claims?.email ?? '—'}</dd>
          <dt className="text-slate-500">Organization</dt><dd>{org?.name ?? '—'}</dd>
          <dt className="text-slate-500">Your role</dt><dd>{orgRole ?? '—'}</dd>
        </dl>
      </section>
      {flash && <p className="text-sm text-emerald-700 bg-emerald-50 border border-emerald-200 rounded-lg p-3" role="status">{flash}</p>}
      <OptionalFeatures />
      <ReminderSetting />
      <NotificationSettings />
      <Nominations />
      {orgRole === 'owner' && !viewingAs && <Nominees />}
      <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-2" aria-label="Invite friends">
        <h2 className="font-semibold">Invite friends and family</h2>
        <p className="text-xs text-slate-500">Share this link. Anyone who signs up with it gets their own free CountPanda; it does not give them access to your books.</p>
        <InviteLink />
      </section>
      <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-2" aria-label="Password">
        <h2 className="font-semibold">Password</h2>
        <p className="text-xs text-slate-500">CountPanda does not keep your password. It is managed by authYantra, the service you sign in with. You will leave CountPanda to change it, and can come back and sign in again afterwards.</p>
        {url ? (
          <button type="button" onClick={() => window.location.assign(url)} className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white text-sm rounded-lg">
            Change password in authYantra
          </button>
        ) : (
          <p className="text-sm text-rose-600" role="alert">The authYantra address is not set up, so the link is not available. Ask your administrator.</p>
        )}
      </section>
      <DeleteAccount />
      <AppLegalLinks />
    </div>
  )
}
