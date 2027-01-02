import { afterEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { OptionalFeatures as Features } from '@/lib/api'
import { useSession, type NomineeView } from '@/lib/store'

const api = {
  getOptionalFeatures: vi.fn<() => Promise<Features>>(),
  setOptionalFeatures: vi.fn<(b: Features) => Promise<Features>>(),
  deleteAllZakatData: vi.fn<() => Promise<void>>(),
}
vi.mock('@/lib/api', async (orig) => ({ ...(await orig<typeof import('@/lib/api')>()), wwApi: api }))

const { OptionalFeatures } = await import('@/components/OptionalFeatures')

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const DISCLAIMER = 'Zakat calculations may differ according to Islamic scholarly interpretations. CountPanda provides a financial calculation and recordkeeping tool, not a religious ruling. Please check your calculation with your local scholar.'
const DESCRIPTION = 'Calculate your annual Zakat, record distributions, track your remaining balance and manage reminders using the Hijri calendar.'
const NOTE = 'Free for everyone. Only you see it, and only if you switch it on. Switching off hides it and keeps your records.'

let root: Root
let host: HTMLDivElement
let qc: QueryClient
const settle = async () => { for (let i = 0; i < 6; i++) await act(async () => { await new Promise((r) => setTimeout(r, 0)) }) }
async function render(viewingAs: NomineeView | null = null) {
  useSession.setState({ orgId: 'o1', viewingAs })
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
  qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  act(() => root.render(<QueryClientProvider client={qc}><OptionalFeatures /></QueryClientProvider>))
  await settle()
}
afterEach(() => { if (host) { act(() => root.unmount()); host.remove() } vi.clearAllMocks() })
const button = (text: string) => [...host.querySelectorAll('button')].find((b) => b.textContent?.trim() === text) as HTMLButtonElement | undefined
const click = async (el: HTMLElement) => { act(() => { el.click() }); await settle() }
function type(input: HTMLInputElement, value: string) {
  const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!
  act(() => { set.call(input, value); input.dispatchEvent(new Event('input', { bubbles: true })) })
}

describe('Optional features on Profile', () => {
  it('shows the Zakat Manager texts and Switch on while it is off', async () => {
    api.getOptionalFeatures.mockResolvedValue({ zakat_manager: false })
    await render()
    const text = host.textContent ?? ''
    expect(text).toContain('Optional features')
    expect(text).toContain('Zakat Manager')
    expect(text).toContain(DESCRIPTION)
    expect(text).toContain(NOTE)
    expect(text).toContain(DISCLAIMER)
    expect(button('Switch on')).toBeDefined()
    expect(button('Switch off')).toBeUndefined()
  })

  it('switches it on and refreshes who you are, so the tab appears', async () => {
    api.getOptionalFeatures.mockResolvedValue({ zakat_manager: false })
    api.setOptionalFeatures.mockResolvedValue({ zakat_manager: true })
    await render()
    const spy = vi.spyOn(qc, 'invalidateQueries')
    await click(button('Switch on')!)
    expect(api.setOptionalFeatures).toHaveBeenCalledWith({ zakat_manager: true })
    expect(spy).toHaveBeenCalledWith({ queryKey: ['me'] })
    expect(button('Switch off')).toBeDefined()
  })

  it('deletes Zakat data only after DELETE is typed', async () => {
    api.getOptionalFeatures.mockResolvedValue({ zakat_manager: true })
    api.deleteAllZakatData.mockResolvedValue(undefined)
    await render()
    await click(button('Delete my Zakat data')!)
    expect(host.textContent).toContain('cannot be undone')
    const confirm = button('Delete everything')!
    expect(confirm.disabled).toBe(true)
    const input = host.querySelector('input[aria-label="Type DELETE to confirm"]') as HTMLInputElement
    type(input, 'delete')
    expect(confirm.disabled).toBe(true)
    type(input, 'DELETE')
    expect(button('Delete everything')!.disabled).toBe(false)
    await click(button('Delete everything')!)
    expect(api.deleteAllZakatData).toHaveBeenCalledTimes(1)
    expect(host.textContent).toContain('Your Zakat data was deleted')
  })

  it('is not shown while viewing someone else’s organization', async () => {
    api.getOptionalFeatures.mockResolvedValue({ zakat_manager: false })
    await render({ orgId: 'o2', name: 'Someone' })
    expect(host.textContent).toBe('')
    expect(api.getOptionalFeatures).not.toHaveBeenCalled()
  })
})
