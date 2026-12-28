import { afterEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { DebtPreview, DebtSettings, DebtSettingsIn } from '@/lib/api'
import { useSession } from '@/lib/store'

const api = {
  debtSettings: vi.fn<() => Promise<DebtSettings>>(),
  saveDebtSettings: vi.fn<(b: DebtSettingsIn) => Promise<DebtSettings>>(),
  previewDebtEmail: vi.fn<(b: { level: number; subject: string | null; body: string | null }) => Promise<DebtPreview>>(),
}
vi.mock('@/lib/api', async (orig) => ({ ...(await orig<typeof import('@/lib/api')>()), wwApi: api }))

const { DebtReminderLevels } = await import('@/components/DebtReminderLevels')

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

let root: Root
let host: HTMLDivElement
const settle = async () => { for (let i = 0; i < 6; i++) await act(async () => { await new Promise((r) => setTimeout(r, 0)) }) }
async function render() {
  useSession.setState({ orgId: 'o1', viewingAs: null, permissions: ['account.manage'] })
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  act(() => root.render(<QueryClientProvider client={qc}><DebtReminderLevels /></QueryClientProvider>))
  await settle()
}
afterEach(() => { if (host) { act(() => root.unmount()); host.remove() } vi.clearAllMocks() })
const byLabel = <T extends HTMLElement>(label: string) => [...host.querySelectorAll('[aria-label]')].find((el) => el.getAttribute('aria-label') === label) as T | undefined
const button = (text: string) => [...host.querySelectorAll('button')].find((b) => b.textContent?.trim() === text) as HTMLButtonElement
function type(el: HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement, value: string) {
  const proto = el instanceof HTMLSelectElement ? HTMLSelectElement.prototype : el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype
  act(() => {
    Object.getOwnPropertyDescriptor(proto, 'value')!.set!.call(el, value)
    el.dispatchEvent(new Event(el instanceof HTMLSelectElement ? 'change' : 'input', { bubbles: true }))
  })
}

const level = (number: number, start: number, every: number | null, max: number | null) => ({
  number, start_days: start, every_days: every, max_count: max, subject: `Subject ${number}`, body: `Hello {name}, level ${number}`, is_default_wording: true,
})
const settings: DebtSettings = { heads_up: true, saved: false, levels: [level(0, 3, null, 2), level(1, 1, 7, null), level(2, 15, 5, null), level(3, 30, 3, 4)] }
const preview: DebtPreview = {
  subject: 'A reminder from Asha',
  body: 'Hello Kofi,\n\nI have not yet received GHS 1,200.00.\n\n--\nStop these reminders: https://countpanda.com/borrower/…\nAutomated message from countpanda.com, sent for Asha',
  your_name: 'Asha',
}

describe('DebtReminderLevels', () => {
  it('levels editor saves timing', async () => {
    api.debtSettings.mockResolvedValue(settings)
    api.previewDebtEmail.mockResolvedValue(preview)
    api.saveDebtSettings.mockResolvedValue({ ...settings, saved: true })
    await render()
    // the heads-up never repeats
    expect(byLabel('Heads-up repeats every')).toBeUndefined()
    expect(byLabel('Friendly repeats every')).toBeDefined()
    type(byLabel<HTMLInputElement>('Firmer starts')!, '20')
    type(byLabel<HTMLInputElement>('Final at most')!, '6')
    act(() => { byLabel<HTMLInputElement>('Send a heads-up before the due date')!.click() })
    act(() => { button('Save reminder levels').click() })
    await settle()
    const body = api.saveDebtSettings.mock.calls[0][0]
    expect(body.heads_up).toBe(false)
    expect(body.levels.map((l) => [l.start_days, l.every_days, l.max_count])).toEqual([[3, null, 2], [1, 7, null], [20, 5, null], [30, 3, 6]])
    // CountPanda's own wording, untouched, is not saved as the owner's
    expect(body.levels.every((l) => l.subject === null && l.body === null)).toBe(true)
  })

  it('refuses a level that starts before the one below it', async () => {
    api.debtSettings.mockResolvedValue(settings)
    api.previewDebtEmail.mockResolvedValue(preview)
    await render()
    type(byLabel<HTMLInputElement>('Final starts')!, '10')
    expect(host.textContent).toContain('Each level must start later than the one before it')
    expect(button('Save reminder levels').disabled).toBe(true)
    type(byLabel<HTMLInputElement>('Final starts')!, '30')
    type(byLabel<HTMLInputElement>('Heads-up at most')!, '3')
    expect(button('Save reminder levels').disabled).toBe(true)
  })

  it('saves wording the owner changed', async () => {
    api.debtSettings.mockResolvedValue(settings)
    api.previewDebtEmail.mockResolvedValue(preview)
    api.saveDebtSettings.mockResolvedValue({ ...settings, saved: true })
    await render()
    type(byLabel<HTMLSelectElement>('Wording for')!, '1')
    type(byLabel<HTMLInputElement>('Subject')!, 'About the rent')
    act(() => { button('Save reminder levels').click() })
    await settle()
    const body = api.saveDebtSettings.mock.calls[0][0]
    expect(body.levels[1].subject).toBe('About the rent')
    expect(body.levels[0].subject).toBeNull()
  })

  it('preview shows the fixed footer', async () => {
    api.debtSettings.mockResolvedValue(settings)
    api.previewDebtEmail.mockResolvedValue(preview)
    await render()
    await act(async () => { await new Promise((r) => setTimeout(r, 450)) })
    await settle()
    expect(api.previewDebtEmail).toHaveBeenCalledWith({ level: 0, subject: 'Subject 0', body: 'Hello {name}, level 0' })
    const shown = byLabel('Preview')!
    expect(shown.textContent).toContain('A reminder from Asha')
    expect(shown.textContent).toContain('Automated message from countpanda.com, sent for Asha')
    // and the fixed lines show, greyed, under the editor
    const fixed = byLabel('Added to every email')!
    expect(fixed.textContent).toContain('Stop these reminders: {link}')
    expect(fixed.textContent).toContain('Automated message from countpanda.com, sent for Asha')
    expect(fixed.querySelector('input, textarea')).toBeNull()
  })
})
