import { afterEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import type { Account, DebtorSetup, DebtorSetupIn, Lending, LendingDetail, Project } from '@/lib/api'
import { useSession } from '@/lib/store'

const api = {
  accountReminders: vi.fn<(id: string) => Promise<DebtorSetup>>(),
  saveAccountReminders: vi.fn<(id: string, b: DebtorSetupIn) => Promise<DebtorSetup>>(),
  listAccounts: vi.fn<() => Promise<Account[]>>(),
  listLendings: vi.fn<() => Promise<Lending[]>>(),
  getLending: vi.fn<(id: string) => Promise<LendingDetail>>(),
  addLendingEntry: vi.fn<(id: string, b: object) => Promise<LendingDetail>>(),
  listProjects: vi.fn<() => Promise<Project[]>>(),
}
vi.mock('@/lib/api', async (orig) => ({ ...(await orig<typeof import('@/lib/api')>()), wwApi: api }))

const { DebtorPanel } = await import('@/components/DebtorPanel')
const { MoneyLent } = await import('@/components/MoneyLent')

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

let root: Root
let host: HTMLDivElement
const settle = async () => { for (let i = 0; i < 6; i++) await act(async () => { await new Promise((r) => setTimeout(r, 0)) }) }
async function render(ui: ReactNode, permissions: string[] = ['account.manage', 'transaction.create']) {
  useSession.setState({ orgId: 'o1', viewingAs: null, permissions })
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  act(() => root.render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>))
  await settle()
}
afterEach(() => { if (host) { act(() => root.unmount()); host.remove() } vi.clearAllMocks() })
const byLabel = <T extends HTMLElement>(label: string) => [...host.querySelectorAll('[aria-label]')].find((el) => el.getAttribute('aria-label') === label) as T | undefined
const button = (text: string) => [...host.querySelectorAll('button')].find((b) => b.textContent?.trim() === text) as HTMLButtonElement
function type(el: HTMLInputElement | HTMLSelectElement, value: string) {
  const proto = el instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype
  act(() => {
    Object.getOwnPropertyDescriptor(proto, 'value')!.set!.call(el, value)
    el.dispatchEvent(new Event(el instanceof HTMLSelectElement ? 'change' : 'input', { bubbles: true }))
  })
}
const click = async (el: HTMLElement) => { act(() => { el.click() }); await settle() }

const setup = (over: Partial<DebtorSetup> = {}): DebtorSetup => ({
  account_id: 'acc1', is_loan: false, name: 'Kofi', email: 'kofi@example.com', phone: null, whatsapp_agreed: false,
  enabled: false, term_days: 5, owed_since: null, hold: false, raised_level: null, paused_until: null,
  level: 1, why: 'oldest unpaid: 1 Nov 2026, 27 days late', next_on: '2027-01-04', ended: false, stopped: false,
  owed: '1200.00', currency: 'GHS', history: [], ...over,
})
const account = (over: Partial<Account> = {}): Account => ({
  id: 'acc1', household_id: 'h', code: '1310', name: 'Tenant Kofi', type: 'asset', subtype: null, parent_account_id: 'rec',
  normal_balance: 'debit', currency: 'GHS', is_active: true, is_heading: false, system_locked: false, opening_balance: '0',
  current_balance: '1200', balance_currency: 'GHS', balance_approx: false, balance_mixed: false, is_cash: false, ...over,
})

describe('DebtorPanel', () => {
  it('shows the level and why', async () => {
    api.accountReminders.mockResolvedValue(setup({ enabled: true }))
    api.listAccounts.mockResolvedValue([account()])
    await render(<DebtorPanel accountId="acc1" whatsappAvailable={false} />)
    expect(api.accountReminders).toHaveBeenCalledWith('acc1')
    expect(host.textContent).toContain('Level 1: oldest unpaid: 1 Nov 2026, 27 days late')
    expect(host.textContent).toContain('Next reminder 4 Jan 2027')
  })

  it('a new setup on a rent account starts with an empty name, needed only to switch on', async () => {
    api.accountReminders.mockResolvedValue(setup({ name: '', email: null }))
    api.listAccounts.mockResolvedValue([account({ name: 'Rent: Flat 4B Esi' })])
    api.saveAccountReminders.mockImplementation(async (_id, b) => setup({ name: b.name, email: b.email }))
    await render(<DebtorPanel accountId="acc1" whatsappAvailable={false} />)
    const name = byLabel<HTMLInputElement>('Name the reminders greet')!
    expect(name.value).toBe('')
    expect(host.textContent).not.toContain('Flat 4B')
    // off, the email can be kept without a name yet
    type(byLabel<HTMLInputElement>('Email')!, 'esi@example.com')
    expect(button('Save reminders').disabled).toBe(false)
    // on, the name is needed
    await click(byLabel<HTMLInputElement>('Send reminders automatically')!)
    expect(host.textContent).toContain("Add the person's name before switching reminders on")
    expect(button('Save reminders').disabled).toBe(true)
    type(name, 'Esi')
    expect(button('Save reminders').disabled).toBe(false)
  })

  it('shows the server refusing to switch on without a name', async () => {
    api.accountReminders.mockResolvedValue(setup({ name: 'Esi' }))
    api.listAccounts.mockResolvedValue([account()])
    api.saveAccountReminders.mockRejectedValue({ response: { status: 422, data: { detail: "add the person's name before switching reminders on" } } })
    await render(<DebtorPanel accountId="acc1" whatsappAvailable={false} />)
    await click(button('Save reminders'))
    expect(host.querySelector('[role="alert"]')?.textContent).toBe("add the person's name before switching reminders on")
  })

  it('says when reminders have ended or were stopped', async () => {
    api.accountReminders.mockResolvedValue(setup({ enabled: true, ended: true, next_on: null }))
    api.listAccounts.mockResolvedValue([account()])
    await render(<DebtorPanel accountId="acc1" whatsappAvailable={false} />)
    expect(host.textContent).toContain('Reminders have ended')
    act(() => root.unmount()); host.remove()
    api.accountReminders.mockResolvedValue(setup({ enabled: true, stopped: true, next_on: null }))
    await render(<DebtorPanel accountId="acc1" whatsappAvailable={false} />)
    expect(host.textContent).toContain('Stopped by Kofi')
  })

  it('shows the reason, not 0.00, for an account in more than one currency', async () => {
    api.accountReminders.mockResolvedValue(setup({ level: null, owed: null, currency: null, next_on: null, why: 'entries in more than one currency' }))
    api.listAccounts.mockResolvedValue([account()])
    await render(<DebtorPanel accountId="acc1" whatsappAvailable={false} />)
    expect(host.textContent).toContain('Entries in more than one currency')
    expect(host.textContent).not.toContain('0.00')
    expect(host.textContent).not.toMatch(/Level null|Level \d:/)
  })

  it('saves the switch and term', async () => {
    api.accountReminders.mockResolvedValue(setup())
    api.listAccounts.mockResolvedValue([account()])
    api.saveAccountReminders.mockResolvedValue(setup({ enabled: true, term_days: 10 }))
    await render(<DebtorPanel accountId="acc1" whatsappAvailable={false} />)
    await click(byLabel<HTMLInputElement>('Send reminders automatically')!)
    type(byLabel<HTMLInputElement>('Payment term in days')!, '10')
    await click(button('Save reminders'))
    expect(api.saveAccountReminders).toHaveBeenCalledWith('acc1', {
      name: 'Kofi', email: 'kofi@example.com', phone: null, enabled: true, term_days: 10, owed_since: null,
      hold: false, raised_level: null, paused_until: null,
    })
  })

  it('asks for owed since only when the account has an opening balance', async () => {
    api.accountReminders.mockResolvedValue(setup())
    api.listAccounts.mockResolvedValue([account()])
    await render(<DebtorPanel accountId="acc1" whatsappAvailable={false} />)
    expect(byLabel('Owed since')).toBeUndefined()
    act(() => root.unmount()); host.remove()
    api.listAccounts.mockResolvedValue([account({ opening_balance: '500' })])
    await render(<DebtorPanel accountId="acc1" whatsappAvailable={false} />)
    expect(byLabel('Owed since')).toBeDefined()
  })

  it('hold and raise are sent', async () => {
    api.accountReminders.mockResolvedValue(setup({ enabled: true }))
    api.listAccounts.mockResolvedValue([account()])
    api.saveAccountReminders.mockResolvedValue(setup({ enabled: true, hold: true, raised_level: 2 }))
    await render(<DebtorPanel accountId="acc1" whatsappAvailable={false} />)
    await click(byLabel<HTMLInputElement>('Hold at this level')!)
    type(byLabel<HTMLSelectElement>('Raise to level')!, '2')
    type(byLabel<HTMLInputElement>('Pause until')!, '2027-02-01')
    await click(button('Save reminders'))
    expect(api.saveAccountReminders.mock.calls[0][1]).toMatchObject({ hold: true, raised_level: 2, paused_until: '2027-02-01' })
  })

  it('WhatsApp hidden when not available', async () => {
    api.accountReminders.mockResolvedValue(setup({ phone: '+233200000000' }))
    api.listAccounts.mockResolvedValue([account()])
    api.saveAccountReminders.mockResolvedValue(setup())
    await render(<DebtorPanel accountId="acc1" whatsappAvailable={false} />)
    expect(byLabel('WhatsApp number')).toBeUndefined()
    expect(host.textContent).not.toContain('WhatsApp')
    // the stored number is kept, not cleared
    await click(button('Save reminders'))
    expect(api.saveAccountReminders.mock.calls[0][1].phone).toBe('+233200000000')
    act(() => root.unmount()); host.remove()
    await render(<DebtorPanel accountId="acc1" whatsappAvailable />)
    expect(byLabel('WhatsApp number')).toBeDefined()
    expect(host.textContent).toContain('Not agreed to WhatsApp yet')
  })

  it('server 422 is shown', async () => {
    api.accountReminders.mockResolvedValue(setup({ level: null, owed: null, currency: null, why: 'entries in more than one currency' }))
    api.listAccounts.mockResolvedValue([account()])
    api.saveAccountReminders.mockRejectedValue({ response: { status: 422, data: { detail: 'reminders need an account kept in one currency' } } })
    await render(<DebtorPanel accountId="acc1" whatsappAvailable={false} />)
    await click(byLabel<HTMLInputElement>('Send reminders automatically')!)
    await click(button('Save reminders'))
    expect(host.textContent).toContain('reminders need an account kept in one currency')
  })

  it('lists what was sent', async () => {
    api.accountReminders.mockResolvedValue(setup({ history: [
      { at: '2026-12-20T09:00:00Z', level: 1, label: 'level 1', channel: 'email', status: 'sent' },
      { at: '2026-12-13T09:00:00Z', level: 1, label: 'level 1', channel: 'email', status: 'failed' },
    ] }))
    api.listAccounts.mockResolvedValue([account()])
    await render(<DebtorPanel accountId="acc1" whatsappAvailable={false} />)
    const list = byLabel('Reminders sent')!
    expect(list.textContent).toContain('20 Dec 2026')
    expect(list.textContent).toContain('failed')
  })
})

const loan = {
  id: 'l1', person: 'Ravi', project_id: 'p1', account_id: 'loanacc', currency: 'INR', lent_on: '2026-11-01', due_on: '2026-12-20',
  interest_rate: null, notes: null, lent: '25000', repaid: '0', written_off: '0', interest_received: '0', outstanding: '25000',
  closed: false, overdue: true, last_activity: '2026-11-01', contact_phone: '+919800000000', contact_email: 'ravi@example.com',
  reminder_mode: 'manual', stopped: false, stopped_on: null, whatsapp_agreed: false, whatsapp_available: false, next_reminder_on: null,
} as Lending

describe('MoneyLent', () => {
  it('loan screen shows the same panel', async () => {
    api.listLendings.mockResolvedValue([loan])
    api.getLending.mockResolvedValue({ ...loan, entries: [], documents: [], reminders: [] })
    api.listProjects.mockResolvedValue([])
    api.listAccounts.mockResolvedValue([])
    api.accountReminders.mockResolvedValue(setup({ account_id: 'loanacc', is_loan: true, name: 'Ravi', email: 'ravi@example.com', phone: '+919800000000' }))
    await render(<MoneyLent />, ['transaction.create'])
    await click([...host.querySelectorAll('button')].find((b) => b.textContent?.includes('Ravi'))!)
    expect(api.accountReminders).toHaveBeenCalledWith('loanacc')
    expect(byLabel('Reminders to Ravi')).toBeDefined()
    // the old automatic choice is gone; the payment term is not asked for a loan
    expect(host.textContent).not.toContain('CountPanda sends them')
    expect(byLabel('Payment term in days')).toBeUndefined()
    // a loan keeps its mobile for the owner's own WhatsApp reminder, and the prepare buttons stay
    expect(byLabel('Mobile')).toBeDefined()
    expect(button('Remind on WhatsApp')).toBeDefined()
    expect(button('Remind by email')).toBeDefined()
  })

  it('warns when the person asked to stop, and still lets the owner send one', async () => {
    const stopped = { ...loan, stopped: true, stopped_on: '2026-12-22' } as Lending
    api.listLendings.mockResolvedValue([stopped])
    api.getLending.mockResolvedValue({ ...stopped, entries: [], documents: [], reminders: [] })
    api.listProjects.mockResolvedValue([])
    api.listAccounts.mockResolvedValue([])
    api.accountReminders.mockResolvedValue(setup({ account_id: 'loanacc', is_loan: true, name: 'Ravi', email: 'ravi@example.com', stopped: true }))
    await render(<MoneyLent />, ['transaction.create'])
    await click([...host.querySelectorAll('button')].find((b) => b.textContent?.includes('Ravi'))!)
    expect(byLabel('Asked to stop')!.textContent).toBe('Ravi asked to stop reminders on 22 Dec. You can still send one yourself.')
    expect(button('Remind on WhatsApp').disabled).toBe(false)
    expect(button('Remind by email').disabled).toBe(false)
  })

  it('after a repayment the panel shows the new owed figure', async () => {
    const detail = { ...loan, entries: [], documents: [], reminders: [] } as LendingDetail
    api.listLendings.mockResolvedValue([loan])
    api.getLending.mockResolvedValue(detail)
    api.listProjects.mockResolvedValue([])
    api.listAccounts.mockResolvedValue([account({ id: 'bank', code: '1110', name: 'Bank', parent_account_id: null })])
    api.accountReminders.mockResolvedValue(setup({ account_id: 'loanacc', is_loan: true, name: 'Ravi', owed: '25000.00', currency: 'INR' }))
    api.addLendingEntry.mockResolvedValue(detail)
    await render(<MoneyLent />, ['transaction.create'])
    await click([...host.querySelectorAll('button')].find((b) => b.textContent?.includes('Ravi'))!)
    expect(byLabel('Reminders to Ravi')!.textContent).toContain('25,000.00')
    api.accountReminders.mockResolvedValue(setup({ account_id: 'loanacc', is_loan: true, name: 'Ravi', owed: '24000.00', currency: 'INR' }))
    type(byLabel<HTMLInputElement>('Amount')!, '1000')
    type(byLabel<HTMLSelectElement>('Money went into')!, 'bank')
    await click(button('Record'))
    expect(api.addLendingEntry).toHaveBeenCalled()
    expect(byLabel('Reminders to Ravi')!.textContent).toContain('24,000.00')
  })

  it('switching reminders on hides the manual choice before the loan is read again', async () => {
    api.listLendings.mockResolvedValue([loan])
    api.getLending.mockResolvedValueOnce({ ...loan, entries: [], documents: [], reminders: [] })
    // the loan's refetch never lands in this test
    api.getLending.mockReturnValue(new Promise(() => {}))
    api.listProjects.mockResolvedValue([])
    api.listAccounts.mockResolvedValue([])
    const off = setup({ account_id: 'loanacc', is_loan: true, name: 'Ravi', email: 'ravi@example.com' })
    api.accountReminders.mockResolvedValue(off)
    api.saveAccountReminders.mockResolvedValue({ ...off, enabled: true })
    await render(<MoneyLent />, ['transaction.create'])
    await click([...host.querySelectorAll('button')].find((b) => b.textContent?.includes('Ravi'))!)
    expect(host.textContent).toContain('Reminders you send yourself')
    await click(byLabel<HTMLInputElement>('Send reminders automatically')!)
    api.accountReminders.mockResolvedValue({ ...off, enabled: true })
    await click(button('Save reminders'))
    expect(host.textContent).not.toContain('Reminders you send yourself')
  })
})
