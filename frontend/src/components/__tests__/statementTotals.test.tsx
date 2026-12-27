import { afterEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { ImportPreviewResponse, StatementLayout, OtherLine } from '@/lib/api'
import { useSession } from '@/lib/store'

const api = {
  listStatementLayouts: vi.fn<() => Promise<StatementLayout[]>>(),
  createStatementLayout: vi.fn(),
  setCardLayout: vi.fn(),
  checkStatementLayout: vi.fn(),
}
vi.mock('@/lib/api', async (orig) => ({ ...(await orig<typeof import('@/lib/api')>()), wwApi: api }))

const { StatementTotals } = await import('@/components/StatementTotals')
const { cleanLabel, proposeAnchor } = await import('@/lib/statementLayouts')

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const words = (x0: number, text: string) => {
  let x = x0
  return text.split(' ').map((t) => { const p = { x0: x, x1: x + t.length * 5, text: t }; x += (t.length + 1) * 5; return p })
}
const heads: OtherLine = { text: 'Previous Balance  Payments', pieces: [...words(10, 'Previous Balance'), ...words(120, 'Payments')] }
const values: OtherLine = { text: '15,499.00  15,999.00', pieces: [{ x0: 12, x1: 60, text: '15,499.00' }, { x0: 122, x1: 170, text: '15,999.00' }], above: heads }
const total: OtherLine = { text: 'Total amount due 4,152.05', pieces: words(10, 'Total amount due 4,152.05') }
const base: ImportPreviewResponse = {
  project_id: 'p1', source_account_id: 'card', currency: 'INR', format: 'pdf', rows: [],
  other_lines: [values, total], totals: null, suggested_layouts: [],
}
const layout = (id: string, name: string, own = true): StatementLayout => ({
  id, name, bank: 'Lotus', status: 'private', own, admin_note: null,
  anchors: { total_due: { label: 'total amount due', where: 'same_line', index: 0 } },
})

let root: Root
let host: HTMLDivElement
const CHECKED = { layout_id: 'x', layout_name: 'X', withdrawn: false, figures: {}, checks: [] }
const settle = async () => { for (let i = 0; i < 6; i++) await act(async () => { await new Promise((r) => setTimeout(r, 0)) }) }
const chosen = vi.fn()
async function render(preview: ImportPreviewResponse, canManage = true) {
  useSession.setState({ orgId: 'o1' })
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  act(() => root.render(<QueryClientProvider client={qc}><StatementTotals preview={preview} accountId="card" canManage={canManage} onTotals={chosen} /></QueryClientProvider>))
  await settle()
}
afterEach(() => { if (host) { act(() => root.unmount()); host.remove() } vi.clearAllMocks() })
// compared directly: the test DOM's selector engine misreads an & inside an attribute value
const byLabel = <T extends HTMLElement>(label: string) => [...host.querySelectorAll('[aria-label]')].find((el) => el.getAttribute('aria-label') === label) as T
const button = (text: string) => [...host.querySelectorAll('button')].find((b) => b.textContent?.trim() === text) as HTMLButtonElement | undefined
const click = async (el: HTMLElement) => { act(() => { el.click() }); await settle() }
function choose(label: string, value: string) {
  const el = byLabel<HTMLSelectElement>(label)
  act(() => { el.value = value; el.dispatchEvent(new Event('change', { bubbles: true })) })
}
function type(label: string, value: string) {
  const el = byLabel<HTMLInputElement>(label)
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!
  act(() => { setter.call(el, value); el.dispatchEvent(new Event('input', { bubbles: true })) })
}

describe('label proposals (same rule as the server)', () => {
  it('cleans labels and proposes the words before a figure, else the heading above', () => {
    expect(cleanLabel('Total Amount Due (₹) 4315XXXX0003')).toBe('total amount due')
    expect(cleanLabel('Total due rahul@example.com')).toBe('total due')
    expect(proposeAnchor(total, 3)).toEqual({ label: 'total amount due', where: 'same_line', index: 0 })
    expect(proposeAnchor(values, 1)).toEqual({ label: 'payments', where: 'below', index: 0 })
    expect(proposeAnchor(total, 0)).toBeNull()
  })
})

describe('Statement totals', () => {
  it('shows each check with the agreed wording', async () => {
    api.listStatementLayouts.mockResolvedValue([layout('l1', 'Lotus card')])
    await render({
      ...base,
      totals: {
        layout_id: 'l1', layout_name: 'Lotus card', withdrawn: false,
        figures: { total_due: '4152.05', previous_balance: null },
        checks: [
          { name: 'charges', statement: '4652.05', read: '4652.05', difference: '0.00', ok: true },
          { name: 'credits', statement: '16009.00', read: '15999.00', difference: '-10.00', ok: false },
        ],
      },
    })
    expect(host.textContent).toContain('Statement totals')
    expect(host.textContent).toContain('Matches the statement')
    expect(host.textContent).toContain('Differs by 10.00 — fees or interest may be counted differently by your bank')
    expect(host.textContent).toContain('Not found on this statement')
  })

  it('asks for another layout when the card’s was withdrawn', async () => {
    api.listStatementLayouts.mockResolvedValue([layout('l2', 'Other card')])
    api.checkStatementLayout.mockResolvedValue(CHECKED)
    await render({ ...base, totals: { layout_id: 'gone', layout_name: null, withdrawn: true, figures: {}, checks: [] } })
    expect(host.textContent).toContain('This layout was withdrawn; choose another')
    choose('Choose a layout', 'l2')
    await settle()
    expect(api.setCardLayout).toHaveBeenCalledWith('card', 'l2')
    // checked from the lines already read: no second upload, so no second password
    expect(api.checkStatementLayout).toHaveBeenCalledWith('l2', { other_lines: base.other_lines, amounts: [] })
    expect(chosen).toHaveBeenCalledWith(CHECKED)
  })

  it('teaches a layout from clicked figures and saves only label words', async () => {
    api.listStatementLayouts.mockResolvedValue([])
    api.createStatementLayout.mockResolvedValue(layout('new', 'Lotus card'))
    api.setCardLayout.mockResolvedValue({})
    api.checkStatementLayout.mockResolvedValue(CHECKED)
    await render(base)
    await click(button('Teach this statement')!)
    expect(host.textContent).toContain('Only the label words are saved, never the amounts.')
    type('Layout name', 'Lotus card')
    expect(button('Save layout')!.disabled).toBe(true)
    await click(byLabel('Figure 15,999.00'))
    choose('This figure is', 'credits')
    expect(byLabel<HTMLInputElement>('Label for Payments & credits').value).toBe('payments')
    expect(button('Save layout')!.disabled).toBe(true)
    await click(byLabel('Figure 4,152.05'))
    choose('This figure is', 'total_due')
    expect(byLabel<HTMLInputElement>('Label for Total amount due').value).toBe('total amount due')
    await click(button('Save layout')!)
    expect(api.createStatementLayout).toHaveBeenCalledWith({
      name: 'Lotus card', bank: '',
      anchors: {
        credits: { label: 'payments', where: 'below', index: 0 },
        total_due: { label: 'total amount due', where: 'same_line', index: 0 },
      },
    })
    expect(JSON.stringify(api.createStatementLayout.mock.calls)).not.toContain('4,152.05')
    expect(api.setCardLayout).toHaveBeenCalledWith('card', 'new')
    expect(chosen).toHaveBeenCalledWith(CHECKED)
  })

  it('lets importers pick a suggested layout for this statement but not teach', async () => {
    api.listStatementLayouts.mockResolvedValue([layout('l1', 'Lotus card', false)])
    api.checkStatementLayout.mockResolvedValue(CHECKED)
    await render({ ...base, rows: [{ row_number: 1, date: '2026-11-02', amount: '10.00', payee_name: 'Shop', notes: null, account_id: null }], suggested_layouts: [{ id: 'l1', name: 'Lotus card', bank: 'Lotus' }] }, false)
    expect(button('Teach this statement')).toBeUndefined()
    await click(button('Use Lotus card')!)
    expect(api.setCardLayout).not.toHaveBeenCalled()
    expect(api.checkStatementLayout).toHaveBeenCalledWith('l1', { other_lines: base.other_lines, amounts: ['10.00'] })
    expect(chosen).toHaveBeenCalledWith(CHECKED)
  })
})
