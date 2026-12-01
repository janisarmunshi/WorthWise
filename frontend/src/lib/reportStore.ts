import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import { DEFAULT_FILTERS, type ReportFilters } from './reportParams'

interface State {
  /** Remembered per organization in the browser. */
  byOrg: Record<string, ReportFilters>
  set: (orgId: string, patch: Partial<ReportFilters>) => void
}

export const useReportFilters = create<State>()(
  persist(
    (set) => ({
      byOrg: {},
      set: (orgId, patch) =>
        set((s) => ({ byOrg: { ...s.byOrg, [orgId]: { ...DEFAULT_FILTERS, ...s.byOrg[orgId], ...patch } } })),
    }),
    { name: 'worthwise-report-filters' },
  ),
)
