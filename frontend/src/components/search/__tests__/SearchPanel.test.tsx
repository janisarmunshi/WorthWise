import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { SearchResponse } from '@/lib/api'

const search = vi.fn<(q: string) => Promise<SearchResponse>>()
vi.mock('@/lib/api', async (orig) => ({ ...(await orig<typeof import('@/lib/api')>()), wwApi: { search: (q: string) => search(q) } }))
const open = vi.fn()
vi.mock('@/lib/openRecord', async (orig) => {
  const real = await orig<typeof import('@/lib/openRecord')>()
  return { ...real, useOpenRecord: (pick: (s: { open: typeof open }) => unknown) => pick({ open }) }
})

const { SearchPanel } = await import('@/components/search/SearchPanel')
const { SearchButton } = await import('@/components/search/SearchButton')

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const KINDS = ['transactions', 'loans', 'lendings', 'recurring', 'holdings', 'accounts', 'payees', 'todos']
const answer = (title: string, more = false): SearchResponse => ({
  words: ['kofi', 'inv12'], amount_min: '450.0', amount_max: '550.0',
  groups: KINDS.map((kind) => ({
    kind, more: kind === 'transactions' && more,
    hits: kind === 'transactions' ? [{ kind, id: `id-${title}`, title, subtitle: '', project_name: 'Book', date: '2026-03-01',
      amount: '520.0000', currency: 'USD', status: 'posted', folder_id: null }] : [],
  })),
})

let root: Root
let host: HTMLDivElement
function mount(ui: React.ReactNode) {
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  act(() => root.render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>))
}
function type(text: string) {
  const input = host.querySelector('input') as HTMLInputElement
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!
  act(() => {
    setter.call(input, text)
    input.dispatchEvent(new Event('input', { bubbles: true }))
  })
}
async function flush(ms = 0) {
  await act(async () => { vi.advanceTimersByTime(ms); await Promise.resolve(); await Promise.resolve() })
}

describe('SearchPanel', () => {
  beforeEach(() => { vi.useFakeTimers(); search.mockReset(); open.mockReset() })
  afterEach(() => { act(() => root.unmount()); host.remove(); vi.useRealTimers() })

  it('says what it searches and gives an example before anything is typed', () => {
    mount(<SearchPanel onClose={() => {}} />)
    expect(host.textContent).toContain('Try a name and an amount, like Kofi 500')
    expect(host.textContent).toContain('entries, loans, money lent, recurring entries, deposits, accounts, payees and to-dos')
  })

  it('asks the server once, 300 ms after typing stops, and shows grouped results', async () => {
    search.mockResolvedValue(answer('Paid Kofi'))
    mount(<SearchPanel onClose={() => {}} />)
    type('kofi 500')
    await flush(299)
    expect(search).not.toHaveBeenCalled()
    await flush(1)
    await flush()
    expect(search).toHaveBeenCalledTimes(1)
    expect(search).toHaveBeenCalledWith('kofi 500')
    expect(host.textContent).toContain('Entries')
    expect(host.textContent).toContain('Paid Kofi')
    expect(host.textContent).not.toContain('Money lent') // empty groups are left out
  })

  it('opens a result on its own screen', async () => {
    search.mockResolvedValue(answer('Paid Kofi'))
    const onClose = vi.fn()
    mount(<SearchPanel onClose={onClose} />)
    type('kofi')
    await flush(300)
    await flush()
    const button = [...host.querySelectorAll('button')].find((b) => b.textContent?.includes('Paid Kofi'))!
    act(() => button.click())
    expect(open).toHaveBeenCalledWith({ kind: 'transaction', id: 'id-Paid Kofi' })
    expect(onClose).toHaveBeenCalled()
  })

  it('a slow answer for an older query never replaces the newer results', async () => {
    let slow!: (r: SearchResponse) => void
    search.mockImplementation((q) => (q === 'ko' ? new Promise((res) => { slow = res }) : Promise.resolve(answer('Kofi newer'))))
    mount(<SearchPanel onClose={() => {}} />)
    type('ko')
    await flush(300)
    type('kofi')
    await flush(300)
    await flush()
    expect(host.textContent).toContain('Kofi newer')
    await act(async () => { slow(answer('Ko older')); await Promise.resolve() })
    expect(host.textContent).toContain('Kofi newer')
    expect(host.textContent).not.toContain('Ko older')
  })
})

describe('SearchPanel keys and See all', () => {
  beforeEach(() => { vi.useFakeTimers(); search.mockReset(); open.mockReset() })
  afterEach(() => { act(() => root.unmount()); host.remove(); vi.useRealTimers() })
  const enterOn = (el: Element) => act(() => { el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })) })

  it('See all opens Transactions with the words and amount range the server used', async () => {
    search.mockResolvedValue(answer('Paid Kofi', true))
    const onClose = vi.fn()
    mount(<SearchPanel onClose={onClose} />)
    type('Kofi INV12 500')
    await flush(300)
    await flush()
    const seeAll = [...host.querySelectorAll('button')].find((b) => b.textContent === 'See all in Transactions')!
    act(() => seeAll.click())
    expect(open).toHaveBeenCalledWith({ kind: 'transactions-filter', q: 'kofi inv12', amountMin: '450.0', amountMax: '550.0' })
    expect(onClose).toHaveBeenCalled()
  })

  it('Enter while new words are still being typed does not open an old result', async () => {
    search.mockResolvedValue(answer('Paid Kofi'))
    mount(<SearchPanel onClose={() => {}} />)
    type('kofi')
    await flush(300)
    await flush()
    type('kofi rent')
    enterOn(host.querySelector('input')!)
    expect(open).not.toHaveBeenCalled()
  })

  it('Enter on the Close button closes instead of opening a result', async () => {
    search.mockResolvedValue(answer('Paid Kofi'))
    const onClose = vi.fn()
    mount(<SearchPanel onClose={onClose} />)
    type('kofi')
    await flush(300)
    await flush()
    enterOn(host.querySelector('button[aria-label="Close search"]')!)
    expect(open).not.toHaveBeenCalled()
  })
})

describe('SearchButton', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => { act(() => root.unmount()); host.remove(); vi.useRealTimers() })

  it('opens the panel with Ctrl+K', () => {
    mount(<SearchButton />)
    expect(host.querySelector('[role="dialog"]')).toBeNull()
    act(() => { window.dispatchEvent(new KeyboardEvent('keydown', { key: 'k', ctrlKey: true })) })
    expect(host.querySelector('[role="dialog"]')).not.toBeNull()
  })
})
