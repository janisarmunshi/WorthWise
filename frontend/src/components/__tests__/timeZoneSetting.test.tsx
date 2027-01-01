import { afterEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { Me } from '@/lib/api'
import { useSession } from '@/lib/store'

const api = {
  me: vi.fn<() => Promise<Me>>(),
  setTimeZone: vi.fn<(tz: string) => Promise<Me>>(),
}
vi.mock('@/lib/api', async (orig) => ({ ...(await orig<typeof import('@/lib/api')>()), wwApi: api }))

const { TimeZoneSetting, SaveBrowserTimeZone, browserTimeZone, resetBrowserZoneSave } = await import('@/components/TimeZoneSetting')

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const me = (time_zone: string | null): Me => ({ id: 'u1', email: 'a@example.test', display_name: 'A', default_household_id: null, time_zone })

let root: Root
let host: HTMLDivElement
const settle = async () => { for (let i = 0; i < 6; i++) await act(async () => { await new Promise((r) => setTimeout(r, 0)) }) }
async function render(node: React.ReactNode) {
  useSession.setState({ orgId: 'o1', viewingAs: null, claims: { sub: 's1' } as never })
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  act(() => root.render(<QueryClientProvider client={qc}>{node}</QueryClientProvider>))
  await settle()
}
afterEach(() => { if (host) { act(() => root.unmount()); host.remove() } vi.clearAllMocks(); resetBrowserZoneSave() })

describe('time zone on Profile', () => {
  it('saves Asia/Kolkata', async () => {
    api.me.mockResolvedValue(me('Europe/London'))
    api.setTimeZone.mockResolvedValue(me('Asia/Kolkata'))
    await render(<TimeZoneSetting />)
    const select = host.querySelector('select[aria-label="Time zone"]') as HTMLSelectElement
    expect(select.value).toBe('Europe/London')
    act(() => { select.value = 'Asia/Kolkata'; select.dispatchEvent(new Event('change', { bubbles: true })) })
    await settle()
    expect(api.setTimeZone).toHaveBeenCalledWith('Asia/Kolkata')
    expect(host.textContent).toContain('Alerts arrive at 9 am in this time zone.')
  })
})

describe('saving the browser zone', () => {
  it('runs once when time_zone is empty', async () => {
    api.me.mockResolvedValue(me(null))
    api.setTimeZone.mockResolvedValue(me(browserTimeZone()))
    await render(<><SaveBrowserTimeZone /><SaveBrowserTimeZone /></>)
    expect(api.setTimeZone).toHaveBeenCalledTimes(1)
    expect(api.setTimeZone).toHaveBeenCalledWith(browserTimeZone())
  })

  it('never overwrites a zone already set', async () => {
    api.me.mockResolvedValue(me('Africa/Accra'))
    await render(<SaveBrowserTimeZone />)
    expect(api.setTimeZone).not.toHaveBeenCalled()
  })

  it('stays quiet when saving fails', async () => {
    api.me.mockResolvedValue(me(null))
    api.setTimeZone.mockRejectedValue(new Error('offline'))
    await render(<SaveBrowserTimeZone />)
    expect(host.textContent).toBe('')
  })
})
