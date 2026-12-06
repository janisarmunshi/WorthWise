import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import { normalizeAmount } from './txnForm'

export type OrgType = 'personal' | 'family' | 'business'

export const ORG_TYPES: { value: OrgType; label: string; hint: string; project: string }[] = [
  { value: 'personal', label: 'Just me', hint: 'Salary, expenses, savings, loans and investments.', project: 'Personal' },
  { value: 'family', label: 'My family', hint: 'Adds education, childcare, household help, insurance, travel and rental income.', project: 'Family' },
  { value: 'business', label: 'A small business', hint: 'Adds sales and service revenue, cost of goods sold, payroll, rent, marketing, taxes and inventory.', project: 'Business' },
]

export const projectNameFor = (type: OrgType): string => ORG_TYPES.find((t) => t.value === type)?.project ?? 'Personal'

export interface OpeningRow {
  name: string
  currency: string
  balance: string
}

/** Why a bank account row cannot be added yet; null when it can. An empty row is simply ignored. */
export function openingRowProblem(r: OpeningRow): string | null {
  if (!r.name.trim() && !r.balance.trim()) return null
  if (!r.name.trim()) return 'Give the account a name, for example "Mashreq Bank".'
  if (!r.currency) return 'Choose the account currency.'
  if (r.balance.trim() && normalizeAmount(r.balance) === null) return 'Enter the balance as a number such as 12500.50.'
  return null
}

export const hasContent = (r: OpeningRow): boolean => r.name.trim() !== ''

type Flag = 'open' | 'done'

interface State {
  /** Where each organization stands in the set-up guide, remembered in the browser. */
  byOrg: Record<string, Flag>
  set: (orgId: string, flag: Flag) => void
}

export const useOnboarding = create<State>()(
  persist(
    (set) => ({ byOrg: {}, set: (orgId, flag) => set((s) => ({ byOrg: { ...s.byOrg, [orgId]: flag } })) }),
    { name: 'worthwise-onboarding' },
  ),
)
