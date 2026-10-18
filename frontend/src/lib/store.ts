import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import type { Claims } from './auth'

export interface OrgIdentity {
  orgId: string | null
  orgRole: string | null
  permissions: string[]
  productAdmin: boolean
}

export const NO_ORG: OrgIdentity = { orgId: null, orgRole: null, permissions: [], productAdmin: false }

interface SessionState extends OrgIdentity {
  claims: Claims | null
  setClaims: (c: Claims | null) => void
  setOrgIdentity: (o: OrgIdentity) => void
  signOut: () => void
}

// Org identity is derived from the access token's claims (see auth.ts applyTokens); it is
// persisted only so the UI can render before the silent refresh on reload completes.
export const useSession = create<SessionState>()(
  persist(
    (set) => ({
      claims: null,
      ...NO_ORG,
      setClaims: (claims) => set({ claims }),
      setOrgIdentity: (o) => set(o),
      signOut: () => set({ claims: null, ...NO_ORG }),
    }),
    { name: 'worthwise-session' },
  ),
)

// Every query key is scoped by org so cached data can never be shown under another org.
export const orgKey = (orgId: string | null, ...parts: unknown[]) => ['org', orgId, ...parts] as const

export function useOrgKey() {
  const orgId = useSession((s) => s.orgId)
  return (...parts: unknown[]) => orgKey(orgId, ...parts)
}

/** Hands a transaction from another tab (e.g. an account ledger) to the Transactions tab. */
export interface TxnRequest {
  id: string
  action: 'open' | 'edit' | 'correct' | 'duplicate'
}
interface TxnNavState {
  request: TxnRequest | null
  ask: (r: TxnRequest) => void
  clear: () => void
}
export const useTxnNav = create<TxnNavState>()((set) => ({
  request: null,
  ask: (request) => set({ request }),
  clear: () => set({ request: null }),
}))
