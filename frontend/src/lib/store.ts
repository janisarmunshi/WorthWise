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

/** An organization being read as its nominee (read-only), and the person's own identity to return to. */
export interface NomineeView { orgId: string; name: string; allProjects?: boolean }
export const NOMINEE_PERMISSIONS = ['report.view', 'vault.read', 'transaction.view_shadow']

interface SessionState extends OrgIdentity {
  claims: Claims | null
  viewingAs: NomineeView | null
  home: OrgIdentity | null
  setClaims: (c: Claims | null) => void
  setOrgIdentity: (o: OrgIdentity) => void
  enterNomineeView: (v: NomineeView) => void
  exitNomineeView: () => void
  signOut: () => void
}

// Org identity is derived from the access token's claims (see auth.ts applyTokens); it is
// persisted only so the UI can render before the silent refresh on reload completes.
export const useSession = create<SessionState>()(
  persist(
    (set) => ({
      claims: null,
      viewingAs: null,
      home: null,
      ...NO_ORG,
      setClaims: (claims) => set({ claims }),
      // a token refresh while reading as a nominee updates the identity to come back to, not the view
      setOrgIdentity: (o) => set((st) => (st.viewingAs ? { home: o } : { ...o, home: o })),
      enterNomineeView: (v) => set((st) => ({
        viewingAs: v,
        home: st.home ?? { orgId: st.orgId, orgRole: st.orgRole, permissions: st.permissions, productAdmin: st.productAdmin },
        orgId: v.orgId, orgRole: 'nominee', permissions: [...NOMINEE_PERMISSIONS], productAdmin: false,
      })),
      exitNomineeView: () => set((st) => ({ viewingAs: null, ...(st.home ?? NO_ORG) })),
      signOut: () => set({ claims: null, viewingAs: null, home: null, ...NO_ORG }),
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
