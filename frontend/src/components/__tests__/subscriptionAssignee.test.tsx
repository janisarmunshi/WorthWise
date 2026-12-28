import { afterEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import type { RecurringEntry, RecurringPayload } from '@/lib/api'
import { useSession } from '@/lib/store'
import { emptyForm, emptyRow } from '@/lib/txnForm'

const api = {
  recurringPeople: vi.fn<(projectId: string) => Promise<{ user_id: string; name: string }[]>>(),
  createRecurring: vi.fn<(b: RecurringPayload) => Promise<RecurringEntry>>(),
  listRecurring: vi.fn<() => Promise<RecurringEntry[]>>(),
}
vi.mock('@/lib/api', async (orig) => ({ ...(await orig<typeof import('@/lib/api')>()), wwApi: api }))

const { RepeatPanel } = await import('@/components/RepeatPanel')
const { AssigneeSelect } = await import('@/components/AssigneeSelect')
const { Subscriptions } = await import('@/components/Subscriptions')

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

let root: Root
let host: HTMLDivElement
const settle = async () => { for (let i = 0; i < 6; i++) await act(async () => { await new Promise((r) => setTimeout(r, 0)) }) }
async function render(ui: ReactNode) {
  useSession.setState({ orgId: 'o1', viewingAs: null })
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
async function choose(select: HTMLSelectElement, value: string) {
  act(() => { select.value = value; select.dispatchEvent(new Event('change', { bubbles: true })) })
  await settle()
}

const people = [{ user_id: 'u1', name: 'Me' }, { user_id: 'u2', name: 'Asha' }]
function form() {
  const f = emptyForm('p1', 'USD')
  f.description = 'Streaming'
  f.lines = [{ ...emptyRow('debit'), account_id: 'a1', primary: '15' }, { ...emptyRow('credit'), account_id: 'a2', primary: '15' }]
  return f
}
const entry = (over: Partial<RecurringEntry> = {}): RecurringEntry => ({
  id: 'r1', name: 'Streaming', project_id: 'p1', currency: 'USD', description: null, notes: null, payee_id: null,
  lines: [{ account_id: 'a1', direction: 'debit', amount: '15' }, { account_id: 'a2', direction: 'credit', amount: '15' }],
  mode: 'post', kind: 'subscription', frequency: 'monthly', interval: 1, start_date: '2027-01-05', end_date: null, max_count: null,
  next_index: 0, active: true, next_due: '2027-01-05', last_due: null, generated_count: 0, last_run_at: null, last_error: null,
  upcoming: [], status: 'active', assignee_id: null, assignee_name: null, assignee_has_access: false, ...over,
} as RecurringEntry)

describe('Assigned to on subscriptions', () => {
  it('shows Assigned to only for subscriptions', async () => {
    api.recurringPeople.mockResolvedValue(people)
    await render(<RepeatPanel form={form()} onDone={() => {}} onClose={() => {}} />)
    expect(byLabel('Assigned to')).toBeUndefined()
    await choose(byLabel<HTMLSelectElement>('Kind of recurring entry')!, 'subscription')
    const pick = byLabel<HTMLSelectElement>('Assigned to')!
    expect([...pick.options].map((o) => o.textContent)).toEqual(['Nobody', 'Me', 'Asha'])
    expect(api.recurringPeople).toHaveBeenCalledWith('p1')
  })

  it('sends the chosen assignee', async () => {
    api.recurringPeople.mockResolvedValue(people)
    api.createRecurring.mockResolvedValue(entry({ assignee_id: 'u2' }))
    await render(<RepeatPanel form={form()} onDone={() => {}} onClose={() => {}} />)
    await choose(byLabel<HTMLSelectElement>('Kind of recurring entry')!, 'subscription')
    await choose(byLabel<HTMLSelectElement>('Assigned to')!, 'u2')
    act(() => { button('Save recurring entry').click() })
    await settle()
    expect(api.createRecurring.mock.calls[0][0]).toMatchObject({ kind: 'subscription', assignee_id: 'u2' })
  })

  it('drops the assignee when the kind changes away', async () => {
    api.recurringPeople.mockResolvedValue(people)
    api.createRecurring.mockResolvedValue(entry({ kind: 'bill' }))
    await render(<RepeatPanel form={form()} onDone={() => {}} onClose={() => {}} />)
    await choose(byLabel<HTMLSelectElement>('Kind of recurring entry')!, 'subscription')
    await choose(byLabel<HTMLSelectElement>('Assigned to')!, 'u2')
    await choose(byLabel<HTMLSelectElement>('Kind of recurring entry')!, 'bill')
    act(() => { button('Save recurring entry').click() })
    await settle()
    expect(api.createRecurring.mock.calls[0][0].assignee_id ?? null).toBeNull()
  })

  it('marks an assignee without access', async () => {
    api.recurringPeople.mockResolvedValue(people)
    await render(<AssigneeSelect projectId="p1" value="u9" stored={{ name: 'Ravi', hasAccess: false }} onChange={() => {}} />)
    const pick = byLabel<HTMLSelectElement>('Assigned to')!
    expect(pick.value).toBe('u9')
    expect([...pick.options].map((o) => o.textContent)).toContain('Ravi (no access)')
  })

  it('lists the assignee on the subscriptions screen', async () => {
    api.listRecurring.mockResolvedValue([entry({ assignee_id: 'u2', assignee_name: 'Asha', assignee_has_access: true })])
    await render(<Subscriptions />)
    expect(host.textContent).toContain('Assigned to Asha')
  })
})

describe('Assigned to after a project change', () => {
  it('clears the assignee when the entry moves to another project', async () => {
    const { useState } = await import('react')
    function Harness() {
      const [f, setF] = useState(form)
      return (<>
        <button type="button" onClick={() => setF({ ...f, project_id: 'p2' })}>switch project</button>
        <RepeatPanel form={f} onDone={() => {}} onClose={() => {}} />
      </>)
    }
    api.recurringPeople.mockResolvedValue(people)
    api.createRecurring.mockResolvedValue(entry())
    await render(<Harness />)
    await choose(byLabel<HTMLSelectElement>('Kind of recurring entry')!, 'subscription')
    await choose(byLabel<HTMLSelectElement>('Assigned to')!, 'u2')
    act(() => { button('switch project').click() })
    await settle()
    expect(byLabel<HTMLSelectElement>('Assigned to')!.value).toBe('')
    act(() => { button('Save recurring entry').click() })
    await settle()
    expect(api.createRecurring.mock.calls[0][0]).toMatchObject({ project_id: 'p2', assignee_id: null })
  })
})
