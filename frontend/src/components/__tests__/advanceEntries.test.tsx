import { afterEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { Account, Transaction, TxnLine } from '@/lib/api'
import { useSession } from '@/lib/store'
import { emptyForm } from '@/lib/txnForm'

const api = {
  getTransaction: vi.fn<(id: string) => Promise<Transaction>>(),
  transactionHistory: vi.fn(async () => []),
  listAccounts: vi.fn<() => Promise<Account[]>>(),
  listPayees: vi.fn(async () => []),
  listTemplates: vi.fn(async () => []),
  listAllProjects: vi.fn(async () => []),
}
vi.mock('@/lib/api', async (orig) => ({ ...(await orig<typeof import('@/lib/api')>()), wwApi: api }))

const { TransactionDetail } = await import('@/components/TransactionDetail')
const { TransactionForm } = await import('@/components/TransactionForm')

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const account = (id: string, name: string, type: string): Account => ({
  id, household_id: 'h', code: '', name, type, subtype: null, parent_account_id: null, normal_balance: 'debit', currency: null,
  is_active: true, is_heading: false, system_locked: false, opening_balance: '0', current_balance: null, balance_currency: null,
  balance_approx: false, balance_mixed: false, is_cash: type === 'asset',
})
const accounts = [account('bank', 'Bank', 'asset'), account('lla', 'Ghana LLA', 'income'), account('adv', 'Received in advance', 'liability')]
const line = (account_id: string, direction: 'debit' | 'credit'): TxnLine => ({
  id: account_id, account_id, direction, amount: '10120.0000', primary_amount: '10120.0000', shadow_amount: '0.0000', restricted: false, memo: null,
})
const clearing: Transaction = {
  id: 'c1', date: '2027-01-01', description: 'Advance for January 2027: LLA', currency: 'GHS', status: 'posted', project_id: 'p1',
  notes: null, reference_no: null, payee_id: null, payee_name: null, replaces_id: null, replaced_by_id: null, reversed_by_id: null,
  reversal_of_id: null, voided_at: null, void_reason: null, is_opening: false, attachment_name: null, has_attachment: false,
  advance_of_id: 'a1', advance_of_date: '2026-12-18', lines: [line('adv', 'debit'), line('lla', 'credit')],
}

let root: Root
let host: HTMLDivElement
async function render(node: React.ReactNode) {
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  act(() => root.render(<QueryClientProvider client={qc}>{node}</QueryClientProvider>))
  for (let i = 0; i < 5; i++) await act(async () => { await new Promise((r) => setTimeout(r, 0)) })
}
const buttonTexts = () => [...host.querySelectorAll('button')].map((b) => b.textContent?.trim())
afterEach(() => { act(() => root.unmount()); host.remove() })

describe('advance entries on screen', () => {
  it('a clearing entry links to its advance and offers no Void, Correct or Reverse', async () => {
    useSession.setState({ orgId: 'o1', permissions: ['transaction.create', 'report.view'] })
    api.getTransaction.mockResolvedValue(clearing)
    api.listAccounts.mockResolvedValue(accounts)
    const noop = () => undefined
    await render(<TransactionDetail id="c1" onClose={noop} onOpen={noop} onEdit={noop} onCorrect={noop} onDuplicate={noop} />)
    expect(host.textContent).toContain('From the advance of 18 Dec 2026')
    expect(host.textContent).toContain('change the entry it came from')
    expect(buttonTexts()).toContain('The advance it came from')
    for (const action of ['Void', 'Correct', 'Reverse']) expect(buttonTexts()).not.toContain(action)
  })

  it('the form offers In advance for only when a line is income or spending', async () => {
    useSession.setState({ orgId: 'o1', permissions: ['transaction.create'] })
    const project = { id: 'p1', name: 'Ghana', base_currency: 'GHS', can_write: true }
    const bankOnly = { ...emptyForm('p1', 'GHS'), date: '2026-12-18' }
    bankOnly.lines = [{ ...bankOnly.lines[0], account_id: 'bank' }, { ...bankOnly.lines[1], account_id: 'bank' }]
    await render(<TransactionForm mode="new" initial={bankOnly} projects={[project]} accounts={accounts} onSaved={() => undefined} />)
    expect(host.querySelector('select[aria-label="In advance for"]')).toBeNull()
    act(() => root.unmount()); host.remove()
    const withIncome = { ...bankOnly, lines: [bankOnly.lines[0], { ...bankOnly.lines[1], account_id: 'lla' }] }
    await render(<TransactionForm mode="new" initial={withIncome} projects={[project]} accounts={accounts} onSaved={() => undefined} />)
    const select = host.querySelector('select[aria-label="In advance for"]') as HTMLSelectElement
    expect(select).not.toBeNull()
    expect([...select.options].map((o) => o.textContent).slice(0, 2)).toEqual(['Not in advance', 'January 2027'])
  })
})
