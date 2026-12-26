import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { Account, OrgPlanView, PlanView, Project } from '@/lib/api'
import { useSession } from '@/lib/store'

const api = {
  listProjects: vi.fn<() => Promise<Project[]>>(),
  listAccounts: vi.fn<() => Promise<Account[]>>(),
  getPlan: vi.fn<(p: string, period: string) => Promise<PlanView>>(),
  getOrgPlan: vi.fn<(period: string) => Promise<OrgPlanView>>(),
  setPlanFigure: vi.fn(async () => undefined),
  resetToSuggestion: vi.fn(async () => undefined),
  createBudget: vi.fn(),
  updateBudget: vi.fn(),
  deleteBudget: vi.fn(),
}
vi.mock('@/lib/api', async (orig) => ({ ...(await orig<typeof import('@/lib/api')>()), wwApi: api }))
vi.mock('@/lib/dates', async (orig) => ({ ...(await orig<typeof import('@/lib/dates')>()), localToday: () => '2026-12-26' }))

const { Budgets } = await import('@/components/Budgets')

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const account = (id: string, name: string, type: string): Account => ({
  id, household_id: 'h', code: '', name, type, subtype: null, parent_account_id: null, normal_balance: 'debit', currency: null,
  is_active: true, is_heading: false, system_locked: false, opening_balance: '0', current_balance: null, balance_currency: null,
  balance_approx: false, balance_mixed: false, is_cash: false,
})
const plan = (period: string, state: PlanView['state'] = 'saved'): PlanView => ({
  project_id: 'p1', period, currency: 'GHS', state, planning_since: '2026-12',
  rows: [
    { account_id: 'rent', kind: 'expense', original: '2000', projected: '2000', source: 'recurring', edited: false, actual: '2000', difference: '0', archived: false },
    { account_id: 'school', kind: 'expense', original: '2100', projected: '2400', source: 'yours', edited: true, actual: '0', difference: '2400', archived: false },
    { account_id: 'salary', kind: 'income', original: '8000', projected: '8000', source: 'recurring', edited: false, actual: '8000', difference: '0', archived: false },
  ],
  totals: { income: { original: '8000', projected: '8000', actual: '8000', difference: '0' }, spending: { original: '4100', projected: '4400', actual: '2000', difference: '2400' } },
  net: { original: '3900', projected: '3600', actual: '6000' }, limit: null, missing_rates: [],
})

let root: Root
let host: HTMLDivElement
async function mount() {
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  act(() => root.render(<QueryClientProvider client={qc}><Budgets /></QueryClientProvider>))
  await flush()
}
async function flush() { for (let i = 0; i < 5; i++) await act(async () => { await new Promise((r) => setTimeout(r, 0)) }) }
const buttons = () => [...host.querySelectorAll('button')]
const byText = (t: string) => buttons().find((b) => b.textContent?.trim() === t || b.getAttribute('aria-label') === t)
function type(input: HTMLInputElement, text: string) {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!
  act(() => { setter.call(input, text); input.dispatchEvent(new Event('input', { bubbles: true })) })
}

describe('Budget screen', () => {
  beforeEach(() => {
    Object.values(api).forEach((f) => f.mockReset())
    api.listProjects.mockResolvedValue([{ id: 'p1', name: 'Accra house', base_currency: 'GHS', can_write: true }])
    api.listAccounts.mockResolvedValue([account('rent', 'Rent', 'expense'), account('school', 'School fees', 'expense'), account('salary', 'Salary', 'income'), account('fuel', 'Fuel', 'expense')])
    api.getPlan.mockImplementation(async (_p, period) => plan(period, period < '2026-12' ? 'saved' : 'saved'))
    api.getOrgPlan.mockRejectedValue(Object.assign(new Error('403'), { response: { status: 403 } }))
    api.setPlanFigure.mockResolvedValue(undefined)
    useSession.setState({ orgId: 'o1', permissions: ['budget.manage', 'report.view'] })
  })
  afterEach(() => { act(() => root.unmount()); host.remove() })

  it('lists income and spending by category, keeping the original beside an edited figure', async () => {
    await mount()
    expect(host.textContent).toContain('Rent')
    expect(host.textContent).toContain('Salary')
    expect(host.textContent).toContain('originally 2,100.00')
    expect(host.textContent).toContain('Recurring')
    expect(host.textContent).toContain('Yours')
  })

  it('saves a changed figure for this month only', async () => {
    await mount()
    act(() => { byText('Change Rent')!.click() })
    const input = host.querySelector('input[aria-label="Projected for Rent"]') as HTMLInputElement
    type(input, '2200')
    act(() => { (host.querySelector('input[type="checkbox"][aria-label="This month only"]') as HTMLInputElement).click() })
    act(() => { byText('Save')!.click() })
    await flush()
    expect(api.setPlanFigure).toHaveBeenCalledWith('p1', 'rent', { period: '2026-12', amount: 2200, this_month_only: true })
  })

  it('shows a month that has ended without edit controls', async () => {
    await mount()
    act(() => { byText('Previous month')!.click() })
    await flush()
    expect(api.getPlan).toHaveBeenLastCalledWith('p1', '2026-11')
    expect(byText('Change Rent')).toBeUndefined()
    expect(byText('Add a category')).toBeUndefined()
  })

  it('offers the whole organization only to people who see every project', async () => {
    await mount()
    const options = [...host.querySelectorAll('select[aria-label="Budget for"] option')].map((o) => o.textContent)
    expect(options).toEqual(['Accra house'])
    act(() => root.unmount()); host.remove()
    api.getOrgPlan.mockResolvedValue({ period: '2026-12', currency: 'GHS', projects: [], totals: { income: { original: '0', projected: '0', actual: '0' }, spending: { original: '0', projected: '0', actual: '0' } }, limits: [] })
    await mount()
    const withOrg = [...host.querySelectorAll('select[aria-label="Budget for"] option')].map((o) => o.textContent)
    expect(withOrg).toContain('Whole organization')
  })

  it('explains the screen from the (i) beside its title', async () => {
    await mount()
    act(() => { byText('About Budget')!.click() })
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain('What it is')
  })

  it('hides edit controls from people who cannot manage budgets', async () => {
    useSession.setState({ permissions: ['report.view'] })
    await mount()
    expect(host.textContent).toContain('Rent')
    expect(byText('Change Rent')).toBeUndefined()
  })

  it('makes a new spending limit carry forward to the next months', async () => {
    api.createBudget.mockResolvedValue({})
    await mount()
    act(() => { byText('Set a spending limit')!.click() })
    type(host.querySelector('input[aria-label="Spending limit amount"]') as HTMLInputElement, '7000')
    act(() => { byText('Save')!.click() })
    await flush()
    expect(api.createBudget).toHaveBeenCalledWith(expect.objectContaining({ project_id: 'p1', limit_amount: 7000, carry_forward: true }))
  })

  it('says in words where each row and the limit stand against the plan', async () => {
    api.getPlan.mockImplementation(async (_p, period) => ({ ...plan(period), limit: { budget_id: 'b1', amount: '7000', carry_forward: true, spent: '3635' } }))
    await mount()
    expect(host.textContent).toContain('Against plan')
    expect(host.textContent).toContain('2,400.00 left')
    expect(host.textContent).toContain('3,365.00 left')
    const salary = [...host.querySelectorAll('tr')].find((r) => r.textContent?.includes('Salary'))!
    expect(salary.textContent).toContain('on plan')
  })
})
