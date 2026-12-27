import { afterEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useSession } from '@/lib/store'

const api = {
  restorePossible: vi.fn(async () => ({ possible: true })),
  restoreBackup: vi.fn(async () => ({ restored: { transaction: 3 }, notes: ['Statement passwords saved on cards are not in backups; save them again on each card.'] })),
}
vi.mock('@/lib/api', async (orig) => ({ ...(await orig<typeof import('@/lib/api')>()), wwApi: api }))
const { RestoreBackup } = await import('@/components/RestoreBackup')
;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

let root: Root
let host: HTMLDivElement
const settle = async () => { for (let i = 0; i < 6; i++) await act(async () => { await new Promise((r) => setTimeout(r, 0)) }) }
afterEach(() => { act(() => root.unmount()); host.remove() })

describe('restoring a backup', () => {
  it('passes on what the restore could not bring back', async () => {
    useSession.setState({ orgId: 'o1', permissions: [] })
    host = document.createElement('div')
    document.body.appendChild(host)
    root = createRoot(host)
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    act(() => root.render(<QueryClientProvider client={qc}><RestoreBackup /></QueryClientProvider>))
    await settle()
    const input = host.querySelector('[aria-label="Backup file"]') as HTMLInputElement
    Object.defineProperty(input, 'files', { value: [new File(['{}'], 'b.json')], configurable: true })
    act(() => { input.dispatchEvent(new Event('change', { bubbles: true })) })
    act(() => { (host.querySelector('section button') as HTMLButtonElement).click() })
    await settle()
    expect(host.textContent).toContain('Restored: 3 entries')
    expect(host.textContent).toContain('save them again on each card')
  })
})
