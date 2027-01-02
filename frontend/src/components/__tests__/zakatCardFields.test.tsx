import { afterEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { Me } from '@/lib/api'
import { useSession } from '@/lib/store'

// anything not listed stays loading, so the screen renders without a server
const mocked: Record<string, ReturnType<typeof vi.fn>> = {
  me: vi.fn(),
  listHoldings: vi.fn(),
  listProjects: vi.fn(),
  createHolding: vi.fn(),
  saveZakatCard: vi.fn(),
}
const api = new Proxy(mocked, { get: (t, p: string) => t[p] ?? (() => new Promise(() => {})) })
vi.mock('@/lib/api', async (orig) => ({ ...(await orig<typeof import('@/lib/api')>()), wwApi: api }))

const { Investments } = await import('@/components/Investments')
const { emptyZakatDraft, toCardSave } = await import('@/components/zakat/ZakatCardFields')

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

let root: Root
let host: HTMLDivElement
const settle = async () => { for (let i = 0; i < 8; i++) await act(async () => { await new Promise((r) => setTimeout(r, 0)) }) }
const me = (zakat_enabled: boolean): Me => ({ id: 'u1', email: null, display_name: null, default_household_id: null, zakat_enabled })
async function render(zakatOn: boolean) {
  mocked.me.mockResolvedValue(me(zakatOn))
  mocked.listHoldings.mockResolvedValue([])
  mocked.listProjects.mockResolvedValue([{ id: 'p1', name: 'Home', base_currency: 'INR' }])
  mocked.createHolding.mockResolvedValue({ id: 'h1', name: 'Bangles', kind: 'gold', currency: 'INR' })
  useSession.setState({ orgId: 'o1', viewingAs: null, permissions: ['transaction.create'] })
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  act(() => root.render(<QueryClientProvider client={qc}><Investments /></QueryClientProvider>))
  await settle()
}
afterEach(() => { if (host) { act(() => root.unmount()); host.remove() } vi.clearAllMocks() })
const button = (text: string) => [...host.querySelectorAll('button')].find((b) => b.textContent?.trim() === text) as HTMLButtonElement
const field = <T extends HTMLElement>(label: string) => host.querySelector(`[aria-label="${label}"]`) as T
const click = async (el: HTMLElement) => { act(() => { el.click() }); await settle() }
function choose(select: HTMLSelectElement, value: string) {
  const set = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')!.set!
  act(() => { set.call(select, value); select.dispatchEvent(new Event('change', { bubbles: true })) })
}
function type(input: HTMLInputElement, value: string) {
  const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!
  act(() => { set.call(input, value); input.dispatchEvent(new Event('input', { bubbles: true })) })
}
async function newGold() {
  await click(button('Add a holding'))
  type(field('Holding name'), 'Bangles')
  choose(field('Kind of holding'), 'gold')
  choose(field('Project'), 'p1')
}
const HOLDING = { name: 'Bangles', kind: 'gold', project_id: 'p1', currency: 'INR' }
function openZakat() {
  const summary = [...host.querySelectorAll('summary')].find((s) => s.textContent === 'Zakat details (only you see this)')!
  act(() => { (summary.parentElement as HTMLDetailsElement).open = true; summary.parentElement!.dispatchEvent(new Event('toggle')) })
}
async function fillGold() {
  openZakat()
  await settle()
  choose(field('Zakat usage'), 'personal')
  type(field('Your share'), '50')
  type(field('Weight in grams'), '20')
  choose(field('Purity'), '22K')
  choose(field('Form'), 'jewellery')
  choose(field('Weight allowance'), '2')
}

describe('Zakat details in the asset form', () => {
  it('is not there while Zakat Manager is off, and the holding is saved exactly as before', async () => {
    await render(false)
    await newGold()
    expect(host.textContent).not.toContain('Zakat')
    await click(button('Save'))
    expect(mocked.createHolding).toHaveBeenCalledWith(HOLDING)
    expect(mocked.saveZakatCard).not.toHaveBeenCalled()
  })

  it('is there, collapsed, while it is on', async () => {
    await render(true)
    await newGold()
    const summary = [...host.querySelectorAll('summary')].find((s) => s.textContent === 'Zakat details (only you see this)')
    expect(summary).toBeDefined()
    expect((summary!.parentElement as HTMLDetailsElement).open).toBe(false)
  })

  it('saves the holding first, then your card on it', async () => {
    mocked.saveZakatCard.mockResolvedValue({})
    await render(true)
    await newGold()
    await fillGold()
    await click(button('Save'))
    expect(mocked.createHolding).toHaveBeenCalledWith(HOLDING)
    expect(mocked.saveZakatCard).toHaveBeenCalledWith({
      holding_id: 'h1', usage: 'personal', detail: null, share_pct: '50', metal: 'gold',
      weight_g: '20', purity: '22K', purity_fraction: null, form: 'jewellery', weight_allowance_pct: '2',
    })
    expect(mocked.createHolding.mock.invocationCallOrder[0]).toBeLessThan(mocked.saveZakatCard.mock.invocationCallOrder[0])
  })

  it('saves no card when the Zakat part was left alone', async () => {
    await render(true)
    await newGold()
    await click(button('Save'))
    expect(mocked.createHolding).toHaveBeenCalledWith(HOLDING)
    expect(mocked.saveZakatCard).not.toHaveBeenCalled()
  })

  it('keeps the holding when the card cannot be saved, and says so', async () => {
    mocked.saveZakatCard.mockRejectedValue({ response: { data: { detail: 'weight, purity, form and weight allowance are only for gold or silver' } } })
    await render(true)
    await newGold()
    await fillGold()
    await click(button('Save'))
    expect(mocked.createHolding).toHaveBeenCalledTimes(1)
    expect(host.textContent).toContain('The holding was saved')
    expect(host.textContent).toContain('only for gold or silver')
  })
})

describe('the card sent for a holding', () => {
  it('drops gold fields for a holding that is not gold or silver', () => {
    const d = { ...emptyZakatDraft('stock'), usage: 'investment', weight: '5', purity: '22K' as const }
    expect(toCardSave(d, 'stock', 'h9')).toEqual({ holding_id: 'h9', usage: 'investment', detail: null, share_pct: '100' })
  })

  it('sends your own purity fraction only with purity "other", and silver only on an "other" holding', () => {
    const d = { ...emptyZakatDraft('other'), metal: 'silver' as const, purity: 'other' as const, fraction: '0.925', weight: '400', form: 'utensil' as const, detail: 'other' }
    expect(toCardSave(d, 'other', 'h2')).toMatchObject({ metal: 'silver', purity: 'other', purity_fraction: '0.925', detail: 'other', weight_allowance_pct: '0' })
  })
})
