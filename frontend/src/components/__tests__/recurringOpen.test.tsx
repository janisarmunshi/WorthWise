import { afterEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

vi.mock('@/lib/api', async (orig) => ({
  ...(await orig<typeof import('@/lib/api')>()),
  wwApi: { listRecurring: async () => [], listProjects: async () => [], listAccounts: async () => [] },
}))
vi.mock('@/components/Subscriptions', () => ({ Subscriptions: () => <p>subscriptions view</p> }))
vi.mock('@/components/BillsCalendar', () => ({ BillsCalendar: () => <p>calendar view</p> }))

const { Recurring } = await import('@/components/Recurring')
const { useOpenRecord } = await import('@/lib/openRecord')
;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

let root: Root
let host: HTMLDivElement
afterEach(() => { act(() => root.unmount()); host.remove() })

describe('Recurring opened from search', () => {
  it('switches back to the list so the entry can open there', () => {
    host = document.createElement('div')
    document.body.appendChild(host)
    root = createRoot(host)
    act(() => root.render(<QueryClientProvider client={new QueryClient()}><Recurring /></QueryClientProvider>))
    const tab = (label: string) => [...host.querySelectorAll('[role="tab"]')].find((b) => b.textContent?.trim() === label) as HTMLButtonElement
    act(() => tab('Calendar').click())
    expect(host.textContent).toContain('calendar view')
    act(() => useOpenRecord.getState().open({ kind: 'recurring', id: 'r1' }))
    expect(tab('All').getAttribute('aria-selected')).toBe('true')
  })
})
