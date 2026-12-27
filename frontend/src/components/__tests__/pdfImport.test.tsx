import { afterEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { Account, ImportPreviewResponse, Project } from '@/lib/api'
import { useSession } from '@/lib/store'

const api = {
  listAccounts: vi.fn<() => Promise<Account[]>>(),
  listProjects: vi.fn<() => Promise<Project[]>>(),
  previewImport: vi.fn<(form: FormData) => Promise<ImportPreviewResponse>>(),
  confirmImport: vi.fn(),
  saveStatementPassword: vi.fn<(id: string, password: string) => Promise<Account>>(),
  removeStatementPassword: vi.fn<(id: string) => Promise<Account>>(),
}
vi.mock('@/lib/api', async (orig) => ({ ...(await orig<typeof import('@/lib/api')>()), wwApi: api }))

const { Import } = await import('@/components/Import')
const { StatementPasswordField } = await import('@/components/StatementPasswordField')

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const account = (id: string, name: string, type: string, extra: Partial<Account> = {}): Account => ({
  id, household_id: 'h', code: '', name, type, subtype: null, parent_account_id: null,
  normal_balance: type === 'liability' ? 'credit' : 'debit', currency: null, is_active: true, is_heading: false,
  system_locked: false, opening_balance: '0', current_balance: null, balance_currency: null, balance_approx: false,
  balance_mixed: false, is_cash: false, ...extra,
})
const card = account('card', 'Lotus card', 'liability', { details: { kind: 'card', due_day: 5 } })
const bank = account('bank', 'Bank', 'asset', { details: { kind: 'bank' } })
const project = { id: 'p1', name: 'Home', base_currency: 'INR' } as Project
const read: ImportPreviewResponse = {
  project_id: 'p1', source_account_id: 'card', currency: 'INR', format: 'pdf',
  rows: [{ row_number: 1, date: '2026-11-02', amount: '1245.50', payee_name: 'SUNRISE GROCERS', notes: null, account_id: null, reference_no: '1', duplicate: false }],
  unread_lines: ['13/11/2026 EMI CONVERSION - SEE DETAILS OVERLEAF'],
}
const locked = (wrong = false) => ({
  isAxiosError: true,
  response: { status: 409, data: { detail: { code: 'password_needed', wrong, saved_wrong: false, message: wrong ? 'That password did not open the statement' : 'This statement is locked; enter its password' } } },
})

let root: Root
let host: HTMLDivElement
let qc: QueryClient
/** Everything react-query still remembers about finished mutations, as text. */
const remembered = () => JSON.stringify(qc.getMutationCache().getAll().map((m) => m.state.variables ?? null))
const settle = async () => { for (let i = 0; i < 6; i++) await act(async () => { await new Promise((r) => setTimeout(r, 0)) }) }
async function render(node: React.ReactNode) {
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
  qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  act(() => root.render(<QueryClientProvider client={qc}>{node}</QueryClientProvider>))
  await settle()
}
afterEach(() => { act(() => root.unmount()); host.remove(); vi.clearAllMocks() })

const byLabel = <T extends HTMLElement>(label: string) => host.querySelector(`[aria-label="${label}"]`) as T
function choose(label: string, value: string) {
  const el = byLabel<HTMLSelectElement>(label)
  act(() => { el.value = value; el.dispatchEvent(new Event('change', { bubbles: true })) })
}
function type(label: string, value: string) {
  const el = byLabel<HTMLInputElement>(label)
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!
  act(() => { setter.call(el, value); el.dispatchEvent(new Event('input', { bubbles: true })) })
}
function pickFile(name: string) {
  const el = byLabel<HTMLInputElement>('Statement file')
  Object.defineProperty(el, 'files', { value: [new File(['%PDF-1.4'], name, { type: 'application/pdf' })], configurable: true })
  act(() => { el.dispatchEvent(new Event('change', { bubbles: true })) })
}
const button = (text: string) => [...host.querySelectorAll('button')].find((b) => b.textContent?.trim() === text) as HTMLButtonElement
const click = async (el: HTMLElement) => { act(() => { el.click() }); await settle() }

async function ready(accountId: string, permissions = ['transaction.create', 'account.manage']) {
  useSession.setState({ orgId: 'o1', permissions })
  api.listAccounts.mockResolvedValue([card, bank])
  api.listProjects.mockResolvedValue([project])
  await render(<Import />)
  choose('Project', 'p1')
  choose('Statement account', accountId)
  pickFile('statement.pdf')
}

describe('PDF card statements on the Import screen', () => {
  it('accepts PDF files', async () => {
    await ready('card')
    expect(byLabel<HTMLInputElement>('Statement file').accept).toContain('.pdf')
  })

  it('says PDFs are for card accounts only and does not send one for a bank account', async () => {
    await ready('bank')
    expect(host.textContent).toContain('PDF statements are read only for credit card accounts')
    expect(button('Preview').disabled).toBe(true)
  })

  it('asks for the password of a locked statement, sends it once and keeps nothing', async () => {
    await ready('card')
    api.previewImport.mockRejectedValueOnce(locked()).mockResolvedValueOnce(read)
    await click(button('Preview'))
    expect(host.textContent).toContain('This statement is locked')
    expect(byLabel('Save on this card')).not.toBeNull()
    type('Statement password', 'secret-123')
    await click(button('Open statement'))
    const sent = api.previewImport.mock.calls[1][0]
    expect(sent.get('password')).toBe('secret-123')
    expect(sent.get('save_password')).toBeNull()
    expect(byLabel('Statement password')).toBeNull()
    expect(host.innerHTML).not.toContain('secret-123')
    expect(host.textContent).toContain('1 line could not be read')
    expect(host.textContent).toContain('EMI CONVERSION')
  })

  it('offers Save on this card only to people who manage accounts, and sends the choice', async () => {
    await ready('card', ['transaction.create'])
    api.previewImport.mockRejectedValueOnce(locked())
    await click(button('Preview'))
    expect(byLabel('Save on this card')).toBeNull()
    act(() => root.unmount()); host.remove()

    await ready('card')
    api.previewImport.mockRejectedValueOnce(locked()).mockResolvedValueOnce(read)
    await click(button('Preview'))
    type('Statement password', 'secret-123')
    act(() => { byLabel<HTMLInputElement>('Save on this card').click() })
    await click(button('Open statement'))
    const last = api.previewImport.mock.calls.at(-1)![0]
    expect(last.get('password')).toBe('secret-123')
    expect(last.get('save_password')).toBe('true')
  })

  it('keeps no copy of the typed password after the statement opens', async () => {
    await ready('card')
    api.previewImport.mockRejectedValueOnce(locked()).mockResolvedValueOnce(read)
    await click(button('Preview'))
    type('Statement password', 'secret-123')
    await click(button('Open statement'))
    expect(api.previewImport.mock.calls[1][0].get('password')).toBe('secret-123')
    expect(remembered()).not.toContain('secret-123')
  })

  it('closes the popup and shows the problem when the unlocked statement cannot be read', async () => {
    await ready('card')
    api.previewImport.mockRejectedValueOnce(locked()).mockRejectedValueOnce({
      isAxiosError: true, response: { status: 422, data: { detail: 'No card transactions were found in this PDF.' } },
    })
    await click(button('Preview'))
    type('Statement password', 'secret-123')
    await click(button('Open statement'))
    expect(byLabel('Statement password')).toBeNull()
    expect(host.querySelector('[role="alert"]')?.textContent).toContain('No card transactions were found')
  })

  it('closes the password popup with Escape and keeps Tab inside it', async () => {
    await ready('card')
    api.previewImport.mockRejectedValueOnce(locked())
    await click(button('Preview'))
    const dialog = host.querySelector('[role="dialog"]') as HTMLElement
    const focusable = [...dialog.querySelectorAll<HTMLElement>('input, button')].filter((el) => !(el as HTMLButtonElement).disabled)
    const first = focusable[0], last = focusable[focusable.length - 1]
    act(() => last.focus())
    act(() => { last.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', bubbles: true, cancelable: true })) })
    expect(document.activeElement).toBe(first)
    act(() => first.focus())
    act(() => { first.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', shiftKey: true, bubbles: true, cancelable: true })) })
    expect(document.activeElement).toBe(last)
    type('Statement password', 'half-typed')
    act(() => { byLabel('Statement password').dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })) })
    expect(byLabel('Statement password')).toBeNull()
    expect(host.innerHTML).not.toContain('half-typed')
  })

  it('says when the typed password was wrong', async () => {
    await ready('card')
    api.previewImport.mockRejectedValueOnce(locked()).mockRejectedValueOnce(locked(true))
    await click(button('Preview'))
    type('Statement password', 'nope')
    await click(button('Open statement'))
    expect(host.textContent).toContain('That password did not open the statement')
    expect(byLabel<HTMLInputElement>('Statement password').value).toBe('')
  })
})

describe('the card statement password in the card details', () => {
  it('shows only that one is saved, with Replace and Remove', async () => {
    useSession.setState({ orgId: 'o1', permissions: ['account.manage'] })
    api.removeStatementPassword.mockResolvedValue({ ...card, has_statement_password: false })
    await render(<StatementPasswordField account={{ ...card, has_statement_password: true }} />)
    expect(host.textContent).toContain('Statement password: saved')
    expect(button('Replace')).toBeTruthy()
    expect(host.querySelector('input[type="password"]')).toBeNull()
    await click(button('Remove'))
    expect(api.removeStatementPassword).toHaveBeenCalledWith('card')
  })

  it('saves a new password and clears the field', async () => {
    useSession.setState({ orgId: 'o1', permissions: ['account.manage'] })
    api.saveStatementPassword.mockResolvedValue({ ...card, has_statement_password: true })
    await render(<StatementPasswordField account={card} />)
    expect(host.textContent).toContain('Statement password: not saved')
    await click(button('Save a password'))
    type('New statement password', 'pw-9')
    await click(button('Save password'))
    expect(api.saveStatementPassword).toHaveBeenCalledWith('card', 'pw-9')
    expect(host.innerHTML).not.toContain('pw-9')
    expect(remembered()).not.toContain('pw-9')
  })
})
