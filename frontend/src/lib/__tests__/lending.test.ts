import { describe, expect, it } from 'vitest'
import { METHOD_HELP, dayMonth, mailtoLink, reminderLabel, statusLines, waLink } from '@/lib/lending'
import type { Lending } from '@/lib/api'

const loan: Lending = {
  id: 'l1', person: 'Ravi', project_id: 'p', account_id: 'a', currency: 'INR', lent_on: '2026-11-01', due_on: '2026-12-20',
  interest_rate: null, notes: null, lent: '25000', repaid: '0', written_off: '0', interest_received: '0', outstanding: '25000',
  closed: false, overdue: false, last_activity: '2026-11-01', contact_phone: null, contact_email: null, reminder_mode: 'manual',
  stopped: false, stopped_on: null, whatsapp_agreed: false, whatsapp_available: false, next_reminder_on: null,
}

describe('waLink', () => {
  it('keeps only the digits of the number and encodes the whole message', () => {
    expect(waLink('+44 20 7946 0958', 'Hello Zoë & Co\n#1?')).toBe('https://wa.me/442079460958?text=Hello%20Zo%C3%AB%20%26%20Co%0A%231%3F')
  })
})

describe('mailtoLink', () => {
  it('encodes &, ? and newlines in the subject and body, with spaces as %20', () => {
    expect(mailtoLink('ravi@example.com', 'Money & you?', 'Hi Ravi,\nQ&A?')).toBe(
      'mailto:ravi@example.com?subject=Money%20%26%20you%3F&body=Hi%20Ravi%2C%0AQ%26A%3F',
    )
  })
})

describe('dayMonth', () => {
  it('is the day and short English month, without a leading zero', () => {
    expect(dayMonth('2026-12-05')).toBe('5 Dec')
    expect(dayMonth('2027-01-17')).toBe('17 Jan')
  })
})

describe('METHOD_HELP', () => {
  it('explains each of the three methods', () => {
    expect(Object.keys(METHOD_HELP).sort()).toEqual(['auto', 'manual', 'off'])
    for (const v of Object.values(METHOD_HELP)) expect(v.length).toBeGreaterThan(10)
  })
})

describe('statusLines', () => {
  it('is empty for an ordinary loan the owner reminds by hand', () => {
    expect(statusLines(loan)).toEqual([])
  })
  it('says when the borrower asked to stop', () => {
    expect(statusLines({ ...loan, stopped: true, stopped_on: '2026-12-12' })).toEqual(['Borrower asked to stop reminders on 12 Dec'])
  })
  it('says automatic reminders need a due date and an email', () => {
    expect(statusLines({ ...loan, reminder_mode: 'auto', whatsapp_available: true, contact_email: null })).toEqual(['Automatic reminders need a due date and an email'])
    expect(statusLines({ ...loan, reminder_mode: 'auto', whatsapp_available: true, contact_email: 'r@x.com', due_on: null })).toEqual(['Automatic reminders need a due date and an email'])
  })
  it('gives the next automatic reminder', () => {
    expect(statusLines({ ...loan, reminder_mode: 'auto', whatsapp_available: true, contact_email: 'r@x.com', next_reminder_on: '2026-12-17' })).toEqual(['Next automatic reminder: 17 Dec'])
  })
  it('says automatic WhatsApp is not available yet when automatic reminders are on', () => {
    expect(statusLines({ ...loan, reminder_mode: 'auto', contact_email: 'r@x.com', next_reminder_on: '2026-12-17' })).toEqual([
      'Next automatic reminder: 17 Dec',
      'Automatic WhatsApp is not available yet; automatic reminders go by email',
    ])
    expect(statusLines({ ...loan, reminder_mode: 'manual' })).toEqual([])
  })
})

describe('reminderLabel', () => {
  it('says when an automatic reminder is still waiting or not confirmed', () => {
    expect(reminderLabel({ how: 'auto', status: 'queued' })).toBe('waiting to be sent')
    expect(reminderLabel({ how: 'auto', status: 'sending' })).toBe('not confirmed')
  })
  it('names how each reminder went', () => {
    expect(reminderLabel({ how: 'auto', status: 'sent' })).toBe('sent automatically')
    expect(reminderLabel({ how: 'manual', status: 'prepared' })).toBe('prepared by you')
    expect(reminderLabel({ how: 'auto', status: 'failed' })).toBe('failed')
  })
})
