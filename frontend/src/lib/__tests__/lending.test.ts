import { describe, expect, it } from 'vitest'
import { METHOD_HELP, dayMonth, mailtoLink, reminderLabel, waLink } from '@/lib/lending'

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
  it('explains both choices the loan keeps (automatic sending is the reminders panel)', () => {
    expect(Object.keys(METHOD_HELP).sort()).toEqual(['manual', 'off'])
    for (const v of Object.values(METHOD_HELP)) expect(v.length).toBeGreaterThan(10)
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
