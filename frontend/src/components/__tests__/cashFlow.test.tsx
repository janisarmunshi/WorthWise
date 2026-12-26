import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { CashFlowView, Project } from '@/lib/api'

const api = {
  listProjects: vi.fn<() => Promise<Project[]>>(),
  getCashFlow: vi.fn<(p: { project_id?: string; months_back?: number; months_ahead?: number }) => Promise<CashFlowView>>(),
}
vi.mock('@/lib/api', async (orig) => ({ ...(await orig<typeof import('@/lib/api')>()), wwApi: api }))

const { CashFlow } = await import('@/components/CashFlow')

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const view: CashFlowView = {
  currency: 'GHS', project_id: 'p1', missing_rates: [],
  months: [
    { month: '2026-11', kind: 'past', starts_with: '10000', actual_in: '8000', actual_out: '6000', projected_in: null, projected_out: null, loan_principal: null, ends_with_actual: '12000', ends_with_projected: null },
    { month: '2026-12', kind: 'current', starts_with: '12000', actual_in: '8000', actual_out: '3000', projected_in: '8000', projected_out: '6500', loan_principal: '500', ends_with_actual: '17000', ends_with_projected: '13000' },
    { month: '2027-01', kind: 'future', starts_with: '13000', actual_in: null, actual_out: null, projected_in: '8000', projected_out: '6500', loan_principal: '500', ends_with_actual: null, ends_with_projected: '14000' },
  ],
}

let root: Root
let host: HTMLDivElement
async function flush() { for (let i = 0; i < 5; i++) await act(async () => { await new Promise((r) => setTimeout(r, 0)) }) }
async function mount() {
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  act(() => root.render(<QueryClientProvider client={qc}><CashFlow /></QueryClientProvider>))
  await flush()
}

describe('CashFlow', () => {
  beforeEach(() => {
    api.listProjects.mockReset().mockResolvedValue([{ id: 'p1', name: 'Accra house', base_currency: 'GHS' }])
    api.getCashFlow.mockReset().mockImplementation(async (p) => {
      if (!p.project_id) throw Object.assign(new Error('403'), { response: { status: 403 } })
      return view
    })
  })
  afterEach(() => { act(() => root.unmount()); host.remove() })

  it('shows past, current and future months, with projected, actual and difference for this month', async () => {
    await mount()
    const rows = [...host.querySelectorAll('tbody tr')]
    expect(rows).toHaveLength(3)
    const current = rows[1].textContent ?? ''
    for (const word of ['Projected', 'Actual', 'Difference']) expect(current).toContain(word)
    expect(current).toContain('13,000.00')
    expect(rows[0].textContent).toContain('12,000.00')
    expect(rows[2].textContent).toContain('14,000.00')
    expect(api.getCashFlow).toHaveBeenCalledWith({ project_id: 'p1', months_back: 3, months_ahead: 6 })
  })

  it('says how card spending is counted', async () => {
    await mount()
    expect(host.textContent).toContain('card spending shows when you pay the card')
  })

  it('offers the whole organization only when the server allows it', async () => {
    await mount()
    expect([...host.querySelectorAll('select[aria-label="Cash flow for"] option')].map((o) => o.textContent)).toEqual(['Accra house'])
  })
})
