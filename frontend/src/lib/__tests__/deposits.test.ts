import { describe, expect, it } from 'vitest'
import { depositUpcoming, eventTitle, isDepositKind, showsEstimate, tdsProblem, validateDeposit, type DepositForm } from '@/lib/deposits'
import type { DepositUpcoming } from '@/lib/api'

const item = (over: Partial<DepositUpcoming> = {}): DepositUpcoming => ({
  holding_id: 'h1', holding_name: 'HDFC FD', event_id: 'e1', kind: 'interest', due_date: '2026-12-31',
  expected: '1250.00', currency: 'INR', overdue: false, last_error: null, ...over,
})

describe('isDepositKind', () => {
  it('is true for the two deposit kinds only', () => {
    expect(isDepositKind('fixed_deposit')).toBe(true)
    expect(isDepositKind('recurring_deposit')).toBe(true)
    expect(isDepositKind('stock')).toBe(false)
  })
})

describe('eventTitle', () => {
  it('names each kind in plain words', () => {
    expect(eventTitle({ kind: 'instalment' })).toBe('RD instalment')
    expect(eventTitle({ kind: 'interest' })).toBe('Interest to confirm')
    expect(eventTitle({ kind: 'maturity' })).toBe('Maturity')
  })
})

describe('depositUpcoming', () => {
  it('maps an interest event to a draft item', () => {
    expect(depositUpcoming([item()])).toEqual([
      { id: 'e1', name: 'HDFC FD: Interest to confirm', date: '2026-12-31', amount: '1250.00', currency: 'INR', mode: 'draft', overdue: false, estimate: true },
    ])
  })
  it('maps an instalment to a post item and keeps overdue', () => {
    const [u] = depositUpcoming([item({ kind: 'instalment', holding_name: 'Post RD', overdue: true })])
    expect(u.mode).toBe('post')
    expect(u.name).toBe('Post RD: RD instalment')
    expect(u.overdue).toBe(true)
  })
  it('carries the error of a failed item', () => {
    const [u] = depositUpcoming([item({ kind: 'instalment', last_error: 'Not enough money in the account' })])
    expect(u.name).toBe('HDFC FD: RD instalment')
    expect(u.error).toBe('RD instalment failed: Not enough money in the account')
  })
  it('maps a maturity to a draft item', () => {
    expect(depositUpcoming([item({ kind: 'maturity' })])[0].mode).toBe('draft')
  })
})

describe('validateDeposit', () => {
  const ok: DepositForm = { start: '2026-01-01', maturity: '2027-01-01', amount: '100000', instalment: '', payAccountId: 'bank', running: false }
  it('is null for a valid FD and a valid RD', () => {
    expect(validateDeposit('fixed_deposit', ok)).toBeNull()
    expect(validateDeposit('recurring_deposit', { ...ok, instalment: '5000' })).toBeNull()
  })
  it('asks for a maturity date after the start date', () => {
    expect(validateDeposit('fixed_deposit', { ...ok, maturity: '2026-01-01' })).toBe('Choose the maturity date after the start date')
    expect(validateDeposit('fixed_deposit', { ...ok, maturity: '' })).toBe('Choose the maturity date after the start date')
  })
  it('asks for the monthly instalment of an RD', () => {
    expect(validateDeposit('recurring_deposit', ok)).toBe('Enter the monthly instalment')
    expect(validateDeposit('recurring_deposit', { ...ok, instalment: '0' })).toBe('Enter the monthly instalment')
  })
  it('asks for the pay account unless a running FD', () => {
    expect(validateDeposit('fixed_deposit', { ...ok, payAccountId: '' })).toBe('Choose the account the money comes from')
    expect(validateDeposit('fixed_deposit', { ...ok, payAccountId: '', running: true })).toBeNull()
    expect(validateDeposit('recurring_deposit', { ...ok, instalment: '5000', payAccountId: '', running: true })).toBe('Choose the account the money comes from')
  })
})

describe('showsEstimate', () => {
  it('is true only for waiting interest and maturity', () => {
    expect(showsEstimate({ kind: 'interest', status: 'waiting' })).toBe(true)
    expect(showsEstimate({ kind: 'maturity', status: 'waiting' })).toBe(true)
    expect(showsEstimate({ kind: 'instalment', status: 'waiting' })).toBe(false)
    expect(showsEstimate({ kind: 'interest', status: 'skipped' })).toBe(false)
    expect(showsEstimate({ kind: 'interest', status: 'confirmed' })).toBe(false)
  })
})

describe('tdsProblem', () => {
  it('accepts empty and valid amounts', () => {
    expect(tdsProblem('')).toBeNull()
    expect(tdsProblem('  ')).toBeNull()
    expect(tdsProblem('125.50')).toBeNull()
  })
  it('blocks anything else', () => {
    expect(tdsProblem('abc')).toBe('Enter TDS as an amount, or leave it empty')
    expect(tdsProblem('12x')).toBe('Enter TDS as an amount, or leave it empty')
    expect(tdsProblem('-5')).toBe('Enter TDS as an amount, or leave it empty')
  })
})
