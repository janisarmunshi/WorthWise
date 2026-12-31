import { describe, expect, it } from 'vitest'
import { depositUpcoming, renewalLinks, termsChanges, emptyLaterTerms, payoutProblem, rateProblem, termsProblem, eventTitle, interestSoFar, laterTermsProblem, toLaterTerms, type LaterTerms, holdingValue, isDepositKind, payAccountLabel, rdBalanceNote, rdPaidTwiceNote, recordedInDeposit, showsEstimate, showsUnits, tdsProblem, validateDeposit, type DepositForm } from '@/lib/deposits'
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
  it('says what happened once an event is done', () => {
    expect(eventTitle({ kind: 'interest', status: 'waiting' })).toBe('Interest to confirm')
    expect(eventTitle({ kind: 'interest', status: 'confirmed' })).toBe('Interest')
    expect(eventTitle({ kind: 'interest', status: 'skipped' })).toBe('Interest')
    expect(eventTitle({ kind: 'maturity', status: 'waiting' })).toBe('Maturity')
    expect(eventTitle({ kind: 'maturity', status: 'confirmed' })).toBe('Matured')
    expect(eventTitle({ kind: 'maturity', status: 'skipped' })).toBe('Maturity')
    expect(eventTitle({ kind: 'instalment', status: 'confirmed' })).toBe('RD instalment')
  })
})

describe('depositUpcoming', () => {
  it('maps an interest event to a draft item', () => {
    expect(depositUpcoming([item()])).toEqual([
      { id: 'e1', name: 'HDFC FD: Interest to confirm', date: '2026-12-31', amount: '1250.00', currency: 'INR', mode: 'draft', overdue: false, estimate: true, confirm: { holdingId: 'h1', eventId: 'e1' } },
    ])
  })
  it('lets a maturity be confirmed from the list, but not an instalment', () => {
    expect(depositUpcoming([item({ kind: 'maturity' })])[0].confirm).toEqual({ holdingId: 'h1', eventId: 'e1' })
    expect(depositUpcoming([item({ kind: 'instalment' })])[0].confirm).toBeUndefined()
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
  it('asks a running FD that pays its interest out where the interest goes', () => {
    expect(validateDeposit('fixed_deposit', { ...ok, payAccountId: '', running: true, interestMode: 'paid_quarterly' })).toBe('Choose the account the interest is paid to')
    expect(validateDeposit('fixed_deposit', { ...ok, payAccountId: '', running: true, interestMode: 'kept' })).toBeNull()
  })
})

describe('payAccountLabel', () => {
  it('calls the account optional only when nothing needs it', () => {
    expect(payAccountLabel('fixed_deposit', true, 'kept')).toBe('Account the maturity is paid into (optional)')
    expect(payAccountLabel('fixed_deposit', true, 'paid_monthly')).toBe('Account the interest and the maturity are paid into')
    expect(payAccountLabel('fixed_deposit', false, 'kept')).toBe('Paid from')
    expect(payAccountLabel('recurring_deposit', true, 'kept')).toBe('Instalments are paid from')
  })
})

describe('rdPaidTwiceNote', () => {
  it('warns about a recurring entry only for an RD', () => {
    expect(rdPaidTwiceNote('recurring_deposit')).toBe('If a recurring entry already pays this RD, stop it under Recurring, or it will be paid twice.')
    expect(rdPaidTwiceNote('fixed_deposit')).toBeNull()
  })
})

describe('showsUnits', () => {
  it('hides units for a deposit, where they only repeat the amount', () => {
    expect(showsUnits({ deposit: null })).toBe(true)
    expect(showsUnits({ deposit: { closed_on: null } })).toBe(false)
  })
})

describe('holdingValue', () => {
  it('shows a closed deposit as closed, not as an estimate of nothing', () => {
    expect(holdingValue({ market_value: '0', estimated: true, deposit: { closed_on: '2026-03-01' } })).toEqual({ amount: null, note: 'Closed on 2026-03-01' })
  })
  it('keeps the estimate note on an open deposit and none on a priced holding', () => {
    expect(holdingValue({ market_value: '100611.51', estimated: true, deposit: { closed_on: null } })).toEqual({ amount: '100611.51', note: 'estimated' })
    expect(holdingValue({ market_value: '10', estimated: false, deposit: null })).toEqual({ amount: '10', note: null })
    expect(holdingValue({ market_value: null, estimated: false, deposit: null })).toEqual({ amount: null, note: null })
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

describe('adding details to a deposit entered before deposits had them', () => {
  const today = '2026-12-21'
  const fd = (over: Partial<LaterTerms> = {}): LaterTerms => ({ ...emptyLaterTerms(), rate: '7.1', maturity: '2027-06-30', ...over })

  it('asks only for what is missing, in plain words', () => {
    expect(laterTermsProblem('fixed_deposit', fd({ rate: '' }), today)).toBe('Enter the interest rate')
    expect(laterTermsProblem('fixed_deposit', fd({ rate: '0' }), today)).toBe('Enter the interest rate')
    expect(laterTermsProblem('fixed_deposit', fd({ maturity: '' }), today)).toBe('Choose a maturity date after today')
    expect(laterTermsProblem('fixed_deposit', fd({ maturity: today }), today)).toBe('Choose a maturity date after today')
    expect(laterTermsProblem('fixed_deposit', fd({ start: '2026-12-22' }), today)).toBe('The start date can’t be after today')
    expect(laterTermsProblem('fixed_deposit', fd(), today)).toBeNull()
  })
  it('needs an account when money will move: every RD, and an FD that pays out its interest', () => {
    expect(laterTermsProblem('recurring_deposit', fd({ instalment: '' }), today)).toBe('Enter the monthly instalment')
    expect(laterTermsProblem('recurring_deposit', fd({ instalment: '1000' }), today)).toBe('Choose the account the instalments are paid from')
    expect(laterTermsProblem('recurring_deposit', fd({ instalment: '1000', payAccountId: 'a1' }), today)).toBeNull()
    expect(laterTermsProblem('fixed_deposit', fd({ interestMode: 'paid_monthly' }), today)).toBe('Choose the account the interest is paid to')
  })
  it('sends only the terms its kind takes, and leaves the start date out when none is given', () => {
    expect(toLaterTerms('fixed_deposit', fd({ ref: ' 0042 ', rate: ' 7.10', instalment: '500' }))).toEqual({
      deposit_ref: '0042', rate: '7.10', maturity_date: '2027-06-30', compounding: 'quarterly', interest_mode: 'kept', pay_account_id: null,
    })
    expect(toLaterTerms('recurring_deposit', fd({ instalment: '1,000', start: '2026-01-05', payAccountId: 'a1' }))).toMatchObject({
      start_date: '2026-01-05', instalment: '1000', pay_account_id: 'a1',
    })
  })
})

describe('the balance the bank shows today', () => {
  const t = (balance: string): LaterTerms => ({ ...emptyLaterTerms(), rate: '7.2', maturity: '2027-01-01', balance })
  it('is optional, and may not be below what is recorded', () => {
    expect(laterTermsProblem('fixed_deposit', t(''), '2026-09-01', '50000')).toBeNull()
    expect(laterTermsProblem('fixed_deposit', t('49,000'), '2026-09-01', '50000')).toBe('The bank’s balance can’t be less than the 50,000.00 recorded')
    expect(laterTermsProblem('fixed_deposit', t('abc'), '2026-09-01', '50000')).toBe('Enter the bank’s balance as an amount, or leave it empty')
  })
  it('tells you the interest it will record', () => {
    expect(interestSoFar(t('51,800'), '50000')).toBe('1800.00')
    expect(interestSoFar(t('50000'), '50000')).toBeNull()
    expect(interestSoFar(t(''), '50000')).toBeNull()
    expect(toLaterTerms('fixed_deposit', t('51,800'))).toMatchObject({ balance_today: '51800' })
    expect(toLaterTerms('fixed_deposit', t(''))).not.toHaveProperty('balance_today')
  })
})

describe('the bank balance is compared with what was paid in, not with units', () => {
  it('uses the cost, since a Buy of 1 unit for 50,000 holds 50,000', () => {
    expect(recordedInDeposit({ units: '1', cost: '50000' })).toBe('50000')
    expect(interestSoFar({ ...emptyLaterTerms(), balance: '51800' }, recordedInDeposit({ units: '51800', cost: '50000' }))).toBe('1800.00')
  })
  it('warns an RD that unrecorded instalments would count as interest', () => {
    expect(rdBalanceNote('recurring_deposit')).toBe('Record every instalment already paid as a Buy first: anything above what is recorded is booked as interest.')
    expect(rdBalanceNote('fixed_deposit')).toBeNull()
  })
})

describe('rateProblem', () => {
  it('takes a rate above 0 and up to 50% a year', () => {
    expect(rateProblem('7.1')).toBeNull()
    expect(rateProblem('50')).toBeNull()
    expect(rateProblem('')).toBe('Enter the interest rate')
    expect(rateProblem('0')).toBe('Enter the interest rate')
    expect(rateProblem('abc')).toBe('Enter the interest rate')
    expect(rateProblem('50.01')).toBe('The rate can’t be more than 50% a year')
  })
  it('is checked on a new deposit and on terms added later', () => {
    const ok: DepositForm = { start: '2026-01-01', maturity: '2027-01-01', amount: '100000', instalment: '', payAccountId: 'bank', running: false }
    expect(validateDeposit('fixed_deposit', { ...ok, rate: '60' })).toBe('The rate can’t be more than 50% a year')
    expect(validateDeposit('fixed_deposit', { ...ok, rate: '' })).toBe('Enter the interest rate')
    expect(validateDeposit('fixed_deposit', { ...ok, rate: '7' })).toBeNull()
    const later: LaterTerms = { ...emptyLaterTerms(), rate: '51', maturity: '2027-01-01' }
    expect(laterTermsProblem('fixed_deposit', later, '2026-06-01')).toBe('The rate can’t be more than 50% a year')
  })
})

describe('payoutProblem', () => {
  const ok = { on: '2026-04-01', today: '2026-04-02', amount: '1800', tds: '', maturity: false, payId: '', renew: '', rate: '7', until: '' }
  it('is null for a plain interest confirmation', () => {
    expect(payoutProblem(ok)).toBeNull()
  })
  it('refuses a date after today', () => {
    expect(payoutProblem({ ...ok, on: '2026-04-03' })).toBe('The date can’t be after today')
  })
  it('checks the renewed deposit’s rate', () => {
    const mat = { ...ok, maturity: true, payId: 'bank', renew: '1000', until: '2027-04-01' }
    expect(payoutProblem(mat)).toBeNull()
    expect(payoutProblem({ ...mat, rate: '0' })).toBe('Enter a rate above 0 and up to 50% for the renewed deposit')
    expect(payoutProblem({ ...mat, rate: '75' })).toBe('Enter a rate above 0 and up to 50% for the renewed deposit')
    expect(payoutProblem({ ...mat, renew: '5000' })).toBe('You can renew at most what the bank paid')
  })
})

describe('termsProblem', () => {
  const ok = { rate: '7', maturity: '2027-01-01', instalment: '', payId: 'bank', mode: 'kept' as const }
  it('is null for valid terms', () => {
    expect(termsProblem(false, ok, '2026-01-01')).toBeNull()
  })
  it('checks the rate is up to 50%', () => {
    expect(termsProblem(false, { ...ok, rate: '55' }, '2026-01-01')).toBe('The rate can’t be more than 50% a year')
  })
  it('keeps an RD’s instalment account', () => {
    expect(termsProblem(true, { ...ok, instalment: '1000', payId: '' }, '2026-01-01')).toBe('Choose the account the instalments are paid from')
  })
  it('needs an account when interest is paid out', () => {
    expect(termsProblem(false, { ...ok, payId: '', mode: 'paid_quarterly' }, '2026-01-01')).toBe('Choose the account the interest is paid to')
    expect(termsProblem(false, { ...ok, payId: '' }, '2026-01-01')).toBeNull()
  })
})

describe('renewalLinks', () => {
  const h = (id: string, name: string, from: string | null = null) => ({ id, name, deposit: { renewed_from_id: from } })
  it('names the deposit this one renewed, and the one it was renewed into', () => {
    const list = [h('a', 'SBI FD'), h('b', 'SBI FD (renewed)', 'a'), h('c', 'Other')]
    expect(renewalLinks('b', 'a', list)).toEqual({ from: 'SBI FD', into: [] })
    expect(renewalLinks('a', null, list)).toEqual({ from: null, into: ['SBI FD (renewed)'] })
    expect(renewalLinks('c', null, list)).toEqual({ from: null, into: [] })
  })
  it('says nothing about a deposit it cannot see', () => {
    expect(renewalLinks('b', 'gone', [h('b', 'X', 'gone')])).toEqual({ from: null, into: [] })
  })
})

describe('termsChanges', () => {
  const dep = { deposit_ref: 'SBI 1', rate: '7.200', maturity_date: '2027-01-01', compounding: 'quarterly', interest_mode: 'kept', instalment: null, pay_account_id: 'bank' }
  const form = { ref: 'SBI 1', rate: '7.2', maturity: '2027-01-01', compounding: 'quarterly' as const, mode: 'kept' as const, instalment: '', payId: 'bank' }
  it('is empty when nothing changed, however the rate is written', () => {
    expect(termsChanges(false, dep, form)).toEqual({})
  })
  it('sends only what changed', () => {
    expect(termsChanges(false, dep, { ...form, ref: ' SBI 2 ' })).toEqual({ deposit_ref: 'SBI 2' })
    expect(termsChanges(false, dep, { ...form, rate: '7.5', payId: 'other' })).toEqual({ rate: '7.5', pay_account_id: 'other' })
    expect(termsChanges(false, dep, { ...form, ref: '' })).toEqual({ deposit_ref: null })
  })
  it('compares an RD’s instalment as an amount', () => {
    const rd = { ...dep, instalment: '1000.0000' }
    expect(termsChanges(true, rd, { ...form, instalment: '1000' })).toEqual({})
    expect(termsChanges(true, rd, { ...form, instalment: '1500' })).toEqual({ instalment: '1500' })
  })
})
