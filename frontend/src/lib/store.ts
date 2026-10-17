import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import type { Claims } from './auth'

interface SessionState {
  claims: Claims | null
  householdId: string | null
  setClaims: (c: Claims | null) => void
  setHousehold: (id: string | null) => void
  signOut: () => void
}

export const useSession = create<SessionState>()(
  persist(
    (set) => ({
      claims: null,
      householdId: null,
      setClaims: (claims) => set({ claims, householdId: null }),
      setHousehold: (householdId) => set({ householdId }),
      signOut: () => set({ claims: null, householdId: null }),
    }),
    { name: 'worthwise-session' },
  ),
)
