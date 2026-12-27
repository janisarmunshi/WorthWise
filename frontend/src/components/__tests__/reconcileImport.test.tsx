import { afterEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { Account, Project } from '@/lib/api'

const api = {
  listAccounts: vi.fn<() => Promise<Account[]>>(),
  listProjects: vi.fn<() => Promise<Project[]>>(),
  reconciliationState: vi.fn(),
}
vi.mock('@/lib/api', async (orig) => ({ ...(await orig<typeof import('@/lib/api')>()), wwApi: api }))

const { Reconcile } = await import('@/components/Reconcile')
const { Import } = await import('@/components/Import')
const { useOpenRecord } = await import('@/lib/openRecord')

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const account = (id: string, name: string, type: string, extra: Partial<Account> = {}): Account => ({
  id, household_id: 'h', code: '', name, type, subtype: null, parent_account_id: null,
  normal_balance: type === 'liability' ? 'credit' : 'debit', currency: null, is_active: true, is_heading: false,
  system_locked: false, opening_balance: '0', current_balance: null, balance_currency: null, balance_approx: false,
  balance_mixed: false, is_cash: false, ...extra,
})
const card = account('card', 'Lotus card', 'liability', { details: { kind: 'card' } })
const bank = account('bank', 'Bank', 'asset', { details: { kind: 'bank' } })

let root: Root
let host: HTMLDivElement
const settle = async () => { for (let i = 0; i < 6; i++) await act(async () => { await new Promise((r) => setTimeout(r, 0)) }) }
async function render(node: React.ReactNode) {
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  act(() => root.render(<QueryClientProvider client={qc}>{node}</QueryClientProvider>))
  await settle()
}
afterEach(() => { act(() => root.unmount()); host.remove(); vi.clearAllMocks(); useOpenRecord.setState({ request: null }) })

const importButton = () => [...host.querySelectorAll('button')].find((b) => b.textContent === 'Import this statement')

describe('Import this statement, from Reconcile', () => {
  it('appears once an account is chosen and opens Import with that account', async () => {
    api.listAccounts.mockResolvedValue([bank, card])
    api.reconciliationState.mockResolvedValue({ open: null, last_completed: null, history: [] })
    await render(<Reconcile />)
    expect(importButton()).toBeUndefined()
    const select = host.querySelector('[aria-label="Account to reconcile"]') as HTMLSelectElement
    act(() => { select.value = 'card'; select.dispatchEvent(new Event('change', { bubbles: true })) })
    await settle()
    act(() => importButton()!.click())
    expect(window.location.pathname).toBe('/import')
    expect(useOpenRecord.getState().request).toEqual({ kind: 'import-statement', accountId: 'card' })
  })

  it('the Import screen starts with that account chosen', async () => {
    api.listAccounts.mockResolvedValue([bank, card])
    api.listProjects.mockResolvedValue([{ id: 'p1', name: 'Home', base_currency: 'INR' } as Project])
    useOpenRecord.setState({ request: { kind: 'import-statement', accountId: 'card' } })
    await render(<Import />)
    expect((host.querySelector('[aria-label="Statement account"]') as HTMLSelectElement).value).toBe('card')
    expect(useOpenRecord.getState().request).toBeNull()  // taken, so a later visit starts empty
  })
})
