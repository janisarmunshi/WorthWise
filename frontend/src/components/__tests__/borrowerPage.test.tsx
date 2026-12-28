import { afterEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { BorrowerPage } from '@/components/BorrowerPage'

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const base = { lender: 'Asha', person: 'Kofi', due_on: null, reminders_on: true, stopped: false, whatsapp_available: false, whatsapp_agreed: false }

let root: Root
let host: HTMLDivElement

async function mount(view: object) {
  window.history.replaceState(null, '', '/borrower?token=a.b')
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(view), { status: 200 })))
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
  await act(async () => { root.render(<BorrowerPage />) })
  await act(async () => { await new Promise((r) => setTimeout(r, 0)) })
}

describe('BorrowerPage', () => {
  afterEach(() => { act(() => root.unmount()); host.remove(); vi.unstubAllGlobals() })

  it('names the amount still owed', async () => {
    await mount({ ...base, currency: 'USD', owed: '100.00' })
    expect(host.textContent).toContain('is still owed')
    expect(host.textContent).toContain('Money owed to Asha')
  })

  it('shows no amount when none can be given (entries in more than one currency)', async () => {
    await mount({ ...base, currency: null, owed: null })
    expect(host.textContent).toContain('Money owed to Asha')
    expect(host.textContent).not.toContain('is still owed')
    expect(host.textContent).not.toContain('0.00')
    expect(host.textContent).toContain('Stop these reminders')
  })

  it('reads naturally for anyone who owes (rent or a customer), with the CountPanda line', async () => {
    await mount({ ...base, person: 'Kofi', currency: 'GHS', owed: '1200.00' })
    expect(host.textContent).not.toMatch(/lent|loan|borrow/i)
    expect(host.textContent).toContain('These reminders were sent by CountPanda for Asha.')
  })
})
