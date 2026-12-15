import { afterEach, describe, expect, it, vi } from 'vitest'
import { agreeWhatsapp, borrowerActions, fetchBorrower, fullDate, stopReminders, tokenFrom } from '@/lib/borrower'

const view = { lender: 'Asha', person: 'Ravi', currency: 'INR', owed: '500.00', due_on: '2026-12-20', reminders_on: true, stopped: false, whatsapp_available: true, whatsapp_agreed: false }

afterEach(() => vi.unstubAllGlobals())

describe('borrower link', () => {
  it('reads the token from the query string', () => {
    expect(tokenFrom('?token=abc.def')).toBe('abc.def')
    expect(tokenFrom('')).toBeNull()
    expect(tokenFrom('?token=')).toBeNull()
    expect(tokenFrom('?other=1')).toBeNull()
  })

  it('formats a due date in full', () => {
    expect(fullDate('2026-12-20')).toBe('20 Dec 2026')
  })

  it('says the link is not valid on any failure', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{"detail":"x"}', { status: 404 })))
    await expect(fetchBorrower('a.b')).rejects.toThrow('This link is not valid any more.')
    await expect(stopReminders('a.b')).rejects.toThrow('This link is not valid any more.')
    await expect(agreeWhatsapp('a.b')).rejects.toThrow('This link is not valid any more.')
  })

  it('calls the public endpoints with the encoded token', async () => {
    const f = vi.fn(async () => new Response(JSON.stringify(view), { status: 200 }))
    vi.stubGlobal('fetch', f)
    expect((await fetchBorrower('a.b/c')).lender).toBe('Asha')
    await stopReminders('a.b')
    await agreeWhatsapp('a.b')
    expect(f.mock.calls[0]).toEqual(['/api/v1/borrower/a.b%2Fc'])
    expect(f.mock.calls[1]).toEqual(['/api/v1/borrower/a.b/stop', { method: 'POST' }])
    expect(f.mock.calls[2]).toEqual(['/api/v1/borrower/a.b/whatsapp', { method: 'POST' }])
  })

  it('offers stopping whatever the method, WhatsApp only while automatic', () => {
    expect(borrowerActions(view)).toEqual({ stop: true, whatsapp: true })
    expect(borrowerActions({ ...view, reminders_on: false })).toEqual({ stop: true, whatsapp: false })
    expect(borrowerActions({ ...view, whatsapp_agreed: true })).toEqual({ stop: true, whatsapp: false })
    expect(borrowerActions({ ...view, whatsapp_available: false })).toEqual({ stop: true, whatsapp: false })
    expect(borrowerActions({ ...view, stopped: true, reminders_on: false })).toEqual({ stop: false, whatsapp: false })
  })

  it('treats a network failure the same way', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('offline') }))
    await expect(fetchBorrower('a.b')).rejects.toThrow('This link is not valid any more.')
  })
})
