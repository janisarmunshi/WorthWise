import { describe, expect, it } from 'vitest'
import { LOCKED_ENTRY, errorText } from '@/lib/errors'

const fail = (detail: unknown) => ({ response: { data: { detail } } })

describe('errorText', () => {
  it('passes a plain-text detail through unchanged', () => {
    expect(errorText(fail("automatic reminders need a due date and the borrower's email"), 'x')).toBe("automatic reminders need a due date and the borrower's email")
  })
  it('gives a field error message without the pydantic prefix', () => {
    const detail = [{ type: 'value_error', loc: ['body', 'contact_phone'], msg: 'Value error, enter the mobile number with its country code, starting with +', input: '98765 43210' }]
    expect(errorText(fail(detail), 'x')).toBe('enter the mobile number with its country code, starting with +')
  })
  it('joins several field errors', () => {
    const detail = [
      { loc: ['body', 'contact_phone'], msg: 'Value error, enter the mobile number with its country code, starting with +' },
      { loc: ['body', 'amount'], msg: 'Input should be greater than 0' },
    ]
    expect(errorText(fail(detail), 'x')).toBe('enter the mobile number with its country code, starting with +; Input should be greater than 0')
  })
  it('falls back to JSON for a list without messages, and to the fallback otherwise', () => {
    expect(errorText(fail([{ code: 1 }]), 'x')).toBe('[{"code":1}]')
    expect(errorText(new Error('network'), 'That did not work.')).toBe('That did not work.')
  })
})

describe('locked entries', () => {
  it('explains the refusal and tells it apart from the lock date, without naming hidden amounts', () => {
    const text = errorText({ response: { data: { detail: 'locked entries' } } }, 'x')
    expect(text).toBe(LOCKED_ENTRY)
    expect(text).toContain('not the books\' lock date')
    expect(text.toLowerCase()).not.toMatch(/hidden|amount|secondary/)
  })
})
