import { afterEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { Me, NotificationSettings as Settings } from '@/lib/api'
import { useSession } from '@/lib/store'

const api = {
  me: vi.fn<() => Promise<Me>>(),
  myNotifications: vi.fn<() => Promise<Settings>>(),
  setMyNotifications: vi.fn<(b: Partial<Settings>) => Promise<Settings>>(),
}
vi.mock('@/lib/api', async (orig) => ({ ...(await orig<typeof import('@/lib/api')>()), wwApi: api }))

const { NotificationSettings } = await import('@/components/NotificationSettings')

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const base: Settings = { whatsapp_number: null, whatsapp_opt_in: false, todo_alert_email: true, todo_alert_whatsapp: true, subscription_alert_email: true, subscription_alert_whatsapp: true, whatsapp_available: false, todo_alert_inapp: true, subscription_alert_inapp: true, promo_messages: true }
const me = (phone: string | null = null): Me => ({ id: 'u1', email: 'a@example.test', display_name: 'A', default_household_id: null, phone })

let root: Root
let host: HTMLDivElement
const settle = async () => { for (let i = 0; i < 6; i++) await act(async () => { await new Promise((r) => setTimeout(r, 0)) }) }
async function render() {
  useSession.setState({ orgId: 'o1', viewingAs: null })
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  act(() => root.render(<QueryClientProvider client={qc}><NotificationSettings /></QueryClientProvider>))
  await settle()
}
afterEach(() => { if (host) { act(() => root.unmount()); host.remove() } vi.clearAllMocks() })
const byLabel = <T extends HTMLElement>(label: string) => [...host.querySelectorAll('[aria-label]')].find((el) => el.getAttribute('aria-label') === label) as T | undefined
const button = (text: string) => [...host.querySelectorAll('button')].find((b) => b.textContent?.trim() === text) as HTMLButtonElement
const click = async (el: HTMLElement) => { act(() => { el.click() }); await settle() }
function type(input: HTMLInputElement, value: string) {
  const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!
  act(() => { set.call(input, value); input.dispatchEvent(new Event('input', { bubbles: true })) })
}

describe('to-do alerts on Profile', () => {
  it('saves the email switch', async () => {
    api.me.mockResolvedValue(me())
    api.myNotifications.mockResolvedValue(base)
    api.setMyNotifications.mockResolvedValue({ ...base, todo_alert_email: false })
    await render()
    const email = byLabel<HTMLInputElement>('Email me')!
    expect(email.checked).toBe(true)
    await click(email)
    expect(api.setMyNotifications).toHaveBeenCalledWith({ todo_alert_email: false })
  })

  it('shows no WhatsApp controls while it is off', async () => {
    api.me.mockResolvedValue(me('+919800000000'))
    api.myNotifications.mockResolvedValue(base)
    await render()
    expect(byLabel('WhatsApp number')).toBeUndefined()
    expect(host.textContent).not.toContain('WhatsApp')
  })

  it('prefills the number from the sign-in phone', async () => {
    api.me.mockResolvedValue(me('+919800000000'))
    api.myNotifications.mockResolvedValue({ ...base, whatsapp_available: true })
    await render()
    expect(byLabel<HTMLInputElement>('WhatsApp number')!.value).toBe('+919800000000')
  })

  it('needs a saved number before opting in', async () => {
    api.me.mockResolvedValue(me())
    api.myNotifications.mockResolvedValue({ ...base, whatsapp_available: true })
    api.setMyNotifications.mockResolvedValue({ ...base, whatsapp_available: true, whatsapp_number: '+919811111111' })
    await render()
    expect(byLabel<HTMLInputElement>('Send me notifications on WhatsApp')!.disabled).toBe(true)
    expect(byLabel<HTMLInputElement>('WhatsApp me')!.disabled).toBe(true)
    type(byLabel<HTMLInputElement>('WhatsApp number')!, '+919811111111')
    await click(button('Save number'))
    expect(api.setMyNotifications).toHaveBeenCalledWith({ whatsapp_number: '+919811111111' })
    expect(byLabel<HTMLInputElement>('Send me notifications on WhatsApp')!.disabled).toBe(false)
  })

  it('shows the server message for a bad number', async () => {
    api.me.mockResolvedValue(me())
    api.myNotifications.mockResolvedValue({ ...base, whatsapp_available: true })
    api.setMyNotifications.mockRejectedValue({ isAxiosError: true, response: { status: 422, data: { detail: 'enter the mobile number with its country code, starting with +' } } })
    await render()
    type(byLabel<HTMLInputElement>('WhatsApp number')!, '12345')
    await click(button('Save number'))
    expect(host.textContent).toContain('enter the mobile number with its country code')
  })

  it('saves the subscription email switch', async () => {
    api.me.mockResolvedValue(me())
    api.myNotifications.mockResolvedValue(base)
    api.setMyNotifications.mockResolvedValue({ ...base, subscription_alert_email: false })
    await render()
    expect(host.textContent).toContain('Subscription alerts')
    await click(byLabel<HTMLInputElement>('Email me about subscriptions')!)
    expect(api.setMyNotifications).toHaveBeenCalledWith({ subscription_alert_email: false })
  })

  it('offers WhatsApp for subscriptions once agreed', async () => {
    api.me.mockResolvedValue(me())
    api.myNotifications.mockResolvedValue({ ...base, whatsapp_available: true, whatsapp_number: '+919811111111', whatsapp_opt_in: true })
    api.setMyNotifications.mockResolvedValue({ ...base, whatsapp_available: true, whatsapp_number: '+919811111111', whatsapp_opt_in: true, subscription_alert_whatsapp: false })
    await render()
    const wa = byLabel<HTMLInputElement>('WhatsApp me about subscriptions')!
    expect(wa.disabled).toBe(false)
    await click(wa)
    expect(api.setMyNotifications).toHaveBeenCalledWith({ subscription_alert_whatsapp: false })
  })
})


describe('the bell on Profile', () => {
  it('saves the in-app switches', async () => {
    api.me.mockResolvedValue(me())
    api.myNotifications.mockResolvedValue(base)
    api.setMyNotifications.mockResolvedValue(base)
    await render()
    await click(byLabel<HTMLInputElement>('Show to-do alerts in the bell')!)
    expect(api.setMyNotifications).toHaveBeenCalledWith({ todo_alert_inapp: false })
    await click(byLabel<HTMLInputElement>('Show subscription alerts in the bell')!)
    expect(api.setMyNotifications).toHaveBeenCalledWith({ subscription_alert_inapp: false })
  })

  it('offers switch saves promo_messages false', async () => {
    api.me.mockResolvedValue(me())
    api.myNotifications.mockResolvedValue(base)
    api.setMyNotifications.mockResolvedValue({ ...base, promo_messages: false })
    await render()
    const offers = byLabel<HTMLInputElement>('Show offers from CountPanda')!
    expect(offers.checked).toBe(true)
    await click(offers)
    expect(api.setMyNotifications).toHaveBeenCalledWith({ promo_messages: false })
    expect(host.textContent).toContain('Service notices, such as planned downtime, always show.')
  })
})
