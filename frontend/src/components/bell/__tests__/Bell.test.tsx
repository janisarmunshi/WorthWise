import { afterEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { InboxItem, InboxPage } from '@/lib/api'
import { useSession } from '@/lib/store'

const api = {
  inbox: vi.fn<(before?: string) => Promise<InboxPage>>(),
  inboxCount: vi.fn<() => Promise<{ unread: number }>>(),
  markInboxRead: vi.fn<(body: { items?: { source: string; id: string }[]; all?: boolean }) => Promise<void>>(),
  promoOff: vi.fn<() => Promise<void>>(),
}
vi.mock('@/lib/api', async (orig) => ({ ...(await orig<typeof import('@/lib/api')>()), wwApi: api }))

const { Bell } = await import('@/components/bell/Bell')

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const item = (over: Partial<InboxItem> = {}): InboxItem => ({
  id: 'a1', source: 'announcement', kind: 'service', title: 'Planned maintenance', body: 'Down 22:00-23:00 IST.',
  link_url: null, link_label: null, at: '2027-01-01T10:00:00Z', read: false, pinned: false, ...over,
})

let root: Root
let host: HTMLDivElement
const onOpenPath = vi.fn<(path: string) => void>()
const settle = async () => { for (let i = 0; i < 6; i++) await act(async () => { await new Promise((r) => setTimeout(r, 0)) }) }
async function render(viewingAs: { orgId: string; name: string } | null = null) {
  useSession.setState({ orgId: 'o1', viewingAs })
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  act(() => root.render(<QueryClientProvider client={qc}><Bell onOpenPath={onOpenPath} /></QueryClientProvider>))
  await settle()
}
afterEach(() => { if (host) { act(() => root.unmount()); host.remove() } vi.clearAllMocks() })
const bell = () => host.querySelector('button[aria-haspopup="dialog"]') as HTMLButtonElement
const badge = () => host.querySelector('[data-testid="bell-badge"]')
const buttonByText = (text: string) => [...document.querySelectorAll('button')].find((b) => b.textContent?.trim() === text) as HTMLButtonElement | undefined
const click = async (el: HTMLElement) => { act(() => { el.click() }); await settle() }

describe('bell badge', () => {
  it('is hidden at 0', async () => {
    api.inboxCount.mockResolvedValue({ unread: 0 })
    await render()
    expect(badge()).toBeNull()
    expect(bell().getAttribute('aria-label')).toBe('Notifications, 0 unread')
  })

  it('shows 7 and reads "Notifications, 7 unread"', async () => {
    api.inboxCount.mockResolvedValue({ unread: 7 })
    await render()
    expect(badge()?.textContent).toBe('7')
    expect(bell().getAttribute('aria-label')).toBe('Notifications, 7 unread')
  })

  it('caps at 99+', async () => {
    api.inboxCount.mockResolvedValue({ unread: 120 })
    await render()
    expect(badge()?.textContent).toBe('99+')
  })

  it('is not rendered for a nominee, and never calls the API', async () => {
    await render({ orgId: 'o2', name: 'Someone' })
    expect(bell()).toBeNull()
    expect(api.inboxCount).not.toHaveBeenCalled()
    expect(api.inbox).not.toHaveBeenCalled()
  })
})

describe('bell panel', () => {
  it('opening does not mark anything read; clicking an item does and follows its link', async () => {
    api.inboxCount.mockResolvedValue({ unread: 1 })
    api.inbox.mockResolvedValue({ items: [item({ id: 't1', source: 'alert', kind: 'todo_due', title: 'To-do due 10 Mar 2027', body: 'Pay rent · Family (Home)', link_url: '/todos', link_label: 'Open' })], next: null })
    await render()
    await click(bell())
    expect(api.inbox).toHaveBeenCalled()
    expect(api.markInboxRead).not.toHaveBeenCalled()
    await click(buttonByText('Open')!)
    expect(api.markInboxRead).toHaveBeenCalledWith({ items: [{ source: 'alert', id: 't1' }] })
    expect(onOpenPath).toHaveBeenCalledWith('/todos')
  })

  it('shows the empty state', async () => {
    api.inboxCount.mockResolvedValue({ unread: 0 })
    api.inbox.mockResolvedValue({ items: [], next: null })
    await render()
    await click(bell())
    expect(document.body.textContent).toContain('Nothing new. Alerts and notices from CountPanda will show here.')
  })

  it('renders a pinned service notice first', async () => {
    api.inboxCount.mockResolvedValue({ unread: 2 })
    api.inbox.mockResolvedValue({ items: [item({ id: 's1', title: 'Maintenance', pinned: true }), item({ id: 'p1', kind: 'promo', title: 'New guide' })], next: null })
    await render()
    await click(bell())
    const titles = [...document.querySelectorAll('[data-testid="inbox-title"]')].map((el) => el.textContent)
    expect(titles).toEqual(['Maintenance', 'New guide'])
  })

  it('"Don\'t show offers" hides promotional items', async () => {
    api.inboxCount.mockResolvedValue({ unread: 1 })
    api.inbox.mockResolvedValueOnce({ items: [item({ id: 's1' }), item({ id: 'p1', kind: 'promo', title: 'New guide' })], next: null })
    api.inbox.mockResolvedValue({ items: [item({ id: 's1' })], next: null })
    api.promoOff.mockResolvedValue()
    await render()
    await click(bell())
    await click(buttonByText("Don't show offers")!)
    expect(api.promoOff).toHaveBeenCalled()
    expect(document.body.textContent).not.toContain('New guide')
  })

  it('"Mark all read" marks all', async () => {
    api.inboxCount.mockResolvedValue({ unread: 1 })
    api.inbox.mockResolvedValue({ items: [item()], next: null })
    api.markInboxRead.mockResolvedValue()
    await render()
    await click(bell())
    await click(buttonByText('Mark all read')!)
    expect(api.markInboxRead).toHaveBeenCalledWith({ all: true })
  })

  it('loads more with the cursor', async () => {
    api.inboxCount.mockResolvedValue({ unread: 0 })
    api.inbox.mockResolvedValueOnce({ items: [item({ id: 'x1', title: 'First' })], next: 'cur1' })
    api.inbox.mockResolvedValueOnce({ items: [item({ id: 'x2', title: 'Second' })], next: null })
    await render()
    await click(bell())
    await click(buttonByText('Load more')!)
    expect(api.inbox).toHaveBeenLastCalledWith('cur1')
    expect(document.body.textContent).toContain('Second')
    expect(buttonByText('Load more')).toBeUndefined()
  })

  it('Esc closes and returns focus to the bell', async () => {
    api.inboxCount.mockResolvedValue({ unread: 0 })
    api.inbox.mockResolvedValue({ items: [], next: null })
    await render()
    await click(bell())
    expect(document.querySelector('[role="dialog"]')).not.toBeNull()
    act(() => { document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })) })
    await settle()
    expect(document.querySelector('[role="dialog"]')).toBeNull()
    expect(document.activeElement).toBe(bell())
  })

  it('opens an announcement link in a new tab, safely', async () => {
    api.inboxCount.mockResolvedValue({ unread: 1 })
    api.inbox.mockResolvedValue({ items: [item({ kind: 'promo', link_url: 'https://countpanda.com/india/', link_label: 'Read' })], next: null })
    await render()
    await click(bell())
    const a = document.querySelector('a[href="https://countpanda.com/india/"]') as HTMLAnchorElement
    expect(a.textContent).toBe('Read')
    expect(a.target).toBe('_blank')
    expect(a.rel).toContain('noopener')
  })
})
