import { afterEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { Account, AdminStatementLayout, StatementLayout } from '@/lib/api'
import { useSession } from '@/lib/store'

const api = {
  listStatementLayouts: vi.fn<() => Promise<StatementLayout[]>>(),
  offerStatementLayout: vi.fn(),
  withdrawLayoutOffer: vi.fn(),
  deleteStatementLayout: vi.fn(),
  updateStatementLayout: vi.fn(),
  setCardLayout: vi.fn(),
  adminListLayouts: vi.fn<(s: 'offered' | 'shared') => Promise<AdminStatementLayout[]>>(),
  adminShareLayout: vi.fn(),
  adminDeclineLayout: vi.fn(),
  adminEditLayout: vi.fn(),
  adminWithdrawLayout: vi.fn(),
}
vi.mock('@/lib/api', async (orig) => ({ ...(await orig<typeof import('@/lib/api')>()), wwApi: api }))

const { StatementLayouts, CardLayoutField } = await import('@/components/StatementLayouts')
const { AdminLayouts } = await import('@/components/AdminLayouts')

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const anchors = { total_due: { label: 'total amount due', where: 'same_line' as const, index: 0 } }
const mine = (id: string, status: StatementLayout['status'], note: string | null = null): StatementLayout =>
  ({ id, name: `Layout ${id}`, bank: 'Lotus', status, own: true, anchors, admin_note: note })

let root: Root
let host: HTMLDivElement
const settle = async () => { for (let i = 0; i < 6; i++) await act(async () => { await new Promise((r) => setTimeout(r, 0)) }) }
async function render(node: React.ReactNode) {
  useSession.setState({ orgId: 'o1' })
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  act(() => root.render(<QueryClientProvider client={qc}>{node}</QueryClientProvider>))
  await settle()
}
afterEach(() => { if (host) { act(() => root.unmount()); host.remove() } vi.clearAllMocks() })
const byLabel = <T extends HTMLElement>(label: string) => [...host.querySelectorAll('[aria-label]')].find((el) => el.getAttribute('aria-label') === label) as T
const buttons = (text: string) => [...host.querySelectorAll('button')].filter((b) => b.textContent?.trim() === text)
const click = async (el: HTMLElement) => { act(() => { el.click() }); await settle() }

describe('your statement layouts', () => {
  it('offers, withdraws an offer and shows a declined note', async () => {
    api.listStatementLayouts.mockResolvedValue([
      mine('a', 'private'), mine('b', 'offered'), mine('c', 'declined', 'Label is a card number'),
      { ...mine('s', 'shared'), own: false },
    ])
    api.offerStatementLayout.mockResolvedValue(mine('a', 'offered'))
    api.withdrawLayoutOffer.mockResolvedValue(mine('b', 'private'))
    await render(<StatementLayouts />)
    expect(buttons('Offer to everyone')).toHaveLength(2)  // private and declined
    expect(buttons('Withdraw offer')).toHaveLength(1)
    expect(host.textContent).toContain('Label is a card number')
    expect(host.textContent).not.toContain('Layout s')  // shared ones are not yours to manage
    await click(buttons('Offer to everyone')[0])
    expect(api.offerStatementLayout).toHaveBeenCalledWith('a')
    await click(buttons('Withdraw offer')[0])
    expect(api.withdrawLayoutOffer).toHaveBeenCalledWith('b')
  })
})

describe('a card’s statement layout', () => {
  const card = { id: 'card', statement_layout_id: 'gone' } as Account
  it('says when the card’s layout was withdrawn and lets a manager choose or remove', async () => {
    api.listStatementLayouts.mockResolvedValue([mine('a', 'private')])
    api.setCardLayout.mockResolvedValue({ ...card, statement_layout_id: 'a' })
    await render(<CardLayoutField account={card} />)
    expect(host.textContent).toContain('This layout was withdrawn; choose another')
    const pick = byLabel<HTMLSelectElement>('Statement layout')
    act(() => { pick.value = 'a'; pick.dispatchEvent(new Event('change', { bubbles: true })) })
    await settle()
    expect(api.setCardLayout).toHaveBeenCalledWith('card', 'a')
  })
})

describe('the admin’s layout review', () => {
  it('shares and declines offered layouts', async () => {
    api.adminListLayouts.mockImplementation(async (s) => s === 'offered'
      ? [{ id: 'o1', name: 'Lotus card', bank: 'Lotus', status: 'offered', anchors, org_name: 'Home', offered_at: null, admin_note: null }]
      : [])
    api.adminShareLayout.mockResolvedValue({})
    api.adminDeclineLayout.mockResolvedValue({})
    await render(<AdminLayouts />)
    expect(host.textContent).toContain('total amount due')
    await click(buttons('Share with everyone')[0])
    expect(api.adminShareLayout).toHaveBeenCalledWith('o1')
    const note = byLabel<HTMLInputElement>('Note for Lotus card')
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!
    act(() => { setter.call(note, 'Label is a card number'); note.dispatchEvent(new Event('input', { bubbles: true })) })
    await click(buttons('Decline')[0])
    expect(api.adminDeclineLayout).toHaveBeenCalledWith('o1', 'Label is a card number')
  })
})
