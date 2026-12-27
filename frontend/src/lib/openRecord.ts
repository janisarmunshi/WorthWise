/** Opening one record on its own screen from elsewhere (global search): the request waits here until that screen takes it. */
import { create } from 'zustand'
import { goToTab } from '@/lib/nav'

export type OpenRequest =
  | { kind: 'transaction'; id: string }
  | { kind: 'loan'; id: string }
  | { kind: 'lending'; id: string }
  | { kind: 'recurring'; id: string }
  | { kind: 'holding'; id: string }
  | { kind: 'todo'; id: string; folderId: string }
  | { kind: 'transactions-filter'; q?: string; accountId?: string; amountMin?: string; amountMax?: string }
  | { kind: 'import-statement'; accountId: string }

export type OpenKind = OpenRequest['kind']

const TABS: Record<OpenKind, string> = {
  transaction: 'transactions',
  'transactions-filter': 'transactions',
  loan: 'loans',
  lending: 'loans', // money lent is shown on the Loans screen
  recurring: 'recurring',
  holding: 'investments',
  todo: 'todos',
  'import-statement': 'import', // Reconcile → Import with the account chosen
}

export function tabFor(request: OpenRequest): string {
  return TABS[request.kind]
}

export interface TransactionsFilters {
  projectFilter: string
  search: string
  dateFrom: string
  dateTo: string
  accountId: string
  status: string
  amountMin: string
  amountMax: string
  offset: number
}

/** What the Transactions screen shows for a request: every filter cleared, then the payee name or account if asked. */
export function transactionsFiltersFor(request: OpenRequest): TransactionsFilters {
  const cleared: TransactionsFilters = {
    projectFilter: '', search: '', dateFrom: '', dateTo: '', accountId: '', status: '', amountMin: '', amountMax: '', offset: 0,
  }
  if (request.kind !== 'transactions-filter') return cleared
  return {
    ...cleared, search: request.q ?? '', accountId: request.accountId ?? '',
    amountMin: request.amountMin ?? '', amountMax: request.amountMax ?? '',
  }
}

/** Scroll a record opened from search into view once its row (data-record-id) has rendered; give up after ~5 s. */
export function scrollToRecord(id: string): void {
  let tries = 0
  const look = () => {
    const el = [...document.querySelectorAll<HTMLElement>('[data-record-id]')].find((x) => x.dataset.recordId === id)
    if (el) { el.scrollIntoView?.({ block: 'start', behavior: 'smooth' }); return }
    if (++tries < 50) setTimeout(look, 100)
  }
  setTimeout(look, 0)
}

interface OpenState {
  request: OpenRequest | null
  open: (request: OpenRequest) => void
  take: <K extends OpenKind>(kind: K) => Extract<OpenRequest, { kind: K }> | null
}

export const useOpenRecord = create<OpenState>()((set, get) => ({
  request: null,
  open: (request) => {
    set({ request })
    goToTab(tabFor(request))
  },
  take: (kind) => {
    const r = get().request
    if (!r || r.kind !== kind) return null
    set({ request: null })
    return r as Extract<OpenRequest, { kind: typeof kind }>
  },
}))
