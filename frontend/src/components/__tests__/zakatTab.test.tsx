import { afterEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { HijriYear, Me, ZakatSettings, ZakatSettingsUpdate } from '@/lib/api'
import { useSession } from '@/lib/store'
import { showZakatTab } from '@/lib/zakat'

const api = {
  getZakatSettings: vi.fn<() => Promise<ZakatSettings>>(),
  saveZakatSettings: vi.fn<(b: ZakatSettingsUpdate) => Promise<ZakatSettings>>(),
  getZakatCalendar: vi.fn<(y: number, c: string, o?: number) => Promise<HijriYear>>(),
  deleteAllZakatData: vi.fn<() => Promise<void>>(),
}
vi.mock('@/lib/api', async (orig) => ({ ...(await orig<typeof import('@/lib/api')>()), wwApi: api }))

const { Zakat } = await import('@/components/zakat/Zakat')

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const MONTHS = ['Muharram', 'Safar', "Rabi' al-awwal", "Rabi' al-thani", 'Jumada al-ula', 'Jumada al-akhirah', 'Rajab', "Sha'ban", 'Ramadan', 'Shawwal', "Dhu al-Qi'dah", 'Dhu al-Hijjah']
const blank: ZakatSettings = {
  rule_set: null, calendar: 'umm_al_qura', day_offset: 0, anniversary_month: null, anniversary_day: null,
  currency: 'INR', anniversary: null, today_hijri: "5 Sha'ban 1448 AH",
}
const calendar: HijriYear = { year: 1448, month_lengths: [30, 29, 30, 29, 30, 29, 30, 29, 29, 30, 29, 30], month_names: MONTHS }

let root: Root
let host: HTMLDivElement
const settle = async () => { for (let i = 0; i < 8; i++) await act(async () => { await new Promise((r) => setTimeout(r, 0)) }) }
async function render() {
  useSession.setState({ orgId: 'o1', viewingAs: null })
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  act(() => root.render(<QueryClientProvider client={qc}><Zakat /></QueryClientProvider>))
  await settle()
}
afterEach(() => { if (host) { act(() => root.unmount()); host.remove() } vi.clearAllMocks() })
const button = (text: string) => [...host.querySelectorAll('button')].find((b) => b.textContent?.trim() === text) as HTMLButtonElement | undefined
const click = async (el: HTMLElement) => { act(() => { el.click() }); await settle() }
const field = <T extends HTMLElement>(label: string) => host.querySelector(`[aria-label="${label}"]`) as T
function choose(select: HTMLSelectElement, value: string) {
  const set = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')!.set!
  act(() => { set.call(select, value); select.dispatchEvent(new Event('change', { bubbles: true })) })
}
function type(input: HTMLInputElement, value: string) {
  const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!
  act(() => { set.call(input, value); input.dispatchEvent(new Event('input', { bubbles: true })) })
}
const me = (zakat_enabled?: boolean): Me => ({ id: 'u1', email: null, display_name: null, default_household_id: null, zakat_enabled })

describe('the Zakat tab', () => {
  it('is listed only for someone who switched Zakat Manager on, never in a nominee view', () => {
    expect(showZakatTab(undefined, null)).toBe(false)
    expect(showZakatTab(me(), null)).toBe(false)
    expect(showZakatTab(me(false), null)).toBe(false)
    expect(showZakatTab(me(true), null)).toBe(true)
    expect(showZakatTab(me(true), { orgId: 'o2', name: 'Someone' })).toBe(false)
  })

  it('starts with today’s Hijri date, a way to set your Zakat date, and the disclaimer', async () => {
    api.getZakatSettings.mockResolvedValue(blank)
    api.getZakatCalendar.mockResolvedValue(calendar)
    await render()
    const text = host.textContent ?? ''
    expect(text).toContain("5 Sha'ban 1448 AH")
    expect(text).toContain('Hawl')
    expect(text).toContain('Nisab')
    expect(text).toContain('Please check your calculation with your local scholar.')
    await click(button('Set your Zakat date')!)
    expect(field('Rule set')).not.toBeNull()
  })

  it('saves the chosen settings', async () => {
    api.getZakatSettings.mockResolvedValue(blank)
    api.getZakatCalendar.mockResolvedValue(calendar)
    api.saveZakatSettings.mockResolvedValue({ ...blank, rule_set: 'hanafi' })
    await render()
    await click(button('Settings')!)
    choose(field('Rule set'), 'hanafi')
    choose(field('Calendar'), 'tabular')
    choose(field('Local adjustment'), '1')
    choose(field('Hijri month'), '9')
    choose(field('Hijri day'), '27')
    type(field('Currency'), 'aed')
    await click(button('Save')!)
    expect(api.saveZakatSettings).toHaveBeenCalledWith({
      rule_set: 'hanafi', calendar: 'tabular', day_offset: 1, anniversary_month: 9, anniversary_day: 27, currency: 'AED',
    })
  })

  it('keeps day 30 and explains when this year’s month has 29 days', async () => {
    api.getZakatSettings.mockResolvedValue(blank)
    api.getZakatCalendar.mockResolvedValue(calendar)
    api.saveZakatSettings.mockResolvedValue({
      ...blank, anniversary_month: 9, anniversary_day: 30,
      anniversary: { hijri: '29 Ramadan 1448 AH', gregorian: '2027-03-08', shortened: true, approximate: false },
    })
    await render()
    await click(button('Settings')!)
    choose(field('Hijri month'), '9')
    const days = [...field<HTMLSelectElement>('Hijri day').options].map((o) => o.value)
    expect(days).toContain('30')
    choose(field('Hijri day'), '30')
    await click(button('Save')!)
    expect(api.saveZakatSettings).toHaveBeenCalledWith(expect.objectContaining({ anniversary_month: 9, anniversary_day: 30 }))
    expect(host.textContent).toContain('has 29 days')
    expect(host.textContent).toContain('29 Ramadan 1448 AH')
  })

  it('offers nothing from later releases yet', async () => {
    api.getZakatSettings.mockResolvedValue({
      ...blank, anniversary_month: 9, anniversary_day: 1,
      anniversary: { hijri: '1 Ramadan 1448 AH', gregorian: '2027-02-08', shortened: false, approximate: false },
    })
    api.getZakatCalendar.mockResolvedValue(calendar)
    await render()
    const seen = [host.textContent ?? '']
    await click(button('Settings')!)
    seen.push(host.textContent ?? '')
    for (const text of seen) {
      for (const word of ['Calculate', 'Distributions', 'History', 'Reminders']) expect(text).not.toContain(word)
    }
  })
})
