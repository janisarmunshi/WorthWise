import { useEffect, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useOrgKey, useSession } from '@/lib/store'
import { wwApi } from '@/lib/api'
import { useCurrencies } from '@/components/CurrencySelect'
import { Onboarding } from '@/components/Onboarding'
import { useOnboarding } from '@/lib/onboarding'

/** A new organisation has no currency: its owner picks one before anything else. */
export function OrgCurrencyGate({ children }: { children: ReactNode }) {
  const k = useOrgKey()
  const orgId = useSession((s) => s.orgId)
  const isOwner = useSession((s) => s.orgRole) === 'owner'
  useCurrencies() // load decimals before any amount is shown
  const settings = useQuery({ queryKey: k('settings'), queryFn: wwApi.orgSettings })
  const flag = useOnboarding((s) => (orgId ? s.byOrg[orgId] : undefined))
  const mark = useOnboarding((s) => s.set)

  const fresh = !!settings.data && !settings.data.base_currency
  // a new organization starts the guide; it stays open until the owner finishes it
  useEffect(() => {
    if (fresh && isOwner && orgId && flag !== 'open') mark(orgId, 'open')
  }, [fresh, isOwner, orgId, flag, mark])

  if (settings.isLoading) return <p className="text-sm text-slate-500">Loading…</p>
  if (!settings.data) return <>{children}</>

  if (!isOwner) {
    if (fresh) return <p className="text-sm text-slate-500">The organization owner needs to set it up before you can continue.</p>
    return <>{children}</>
  }
  if (fresh || flag === 'open') return <Onboarding />
  return <>{children}</>
}
