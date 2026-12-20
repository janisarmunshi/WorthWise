import { describe, expect, it } from 'vitest'
import { backfillCount, defaultSchedule, occurrence, recurringBody, scheduleProblem, scheduleSummary } from '@/lib/recurring'
import { emptyForm, emptyRow, type FormState } from '@/lib/txnForm'

const form = (over: Partial<FormState> = {}): FormState => ({
  ...emptyForm('p1', 'AED'),
  lines: [
    { ...emptyRow('debit'), account_id: 'rent', primary: '3000' },
    { ...emptyRow('credit'), account_id: 'bank', primary: '3000' },
  ],
  ...over,
})
const sched = (over = {}) => ({ ...defaultSchedule('Rent', '2026-12-05'), ...over })

describe('scheduleProblem', () => {
  it('is null for a complete schedule', () => {
    expect(scheduleProblem(sched(), form())).toBeNull()
  })
  it('says what is missing, one thing at a time', () => {
    expect(scheduleProblem(sched({ name: ' ' }), form())).toMatch(/name/i)
    expect(scheduleProblem(sched(), form({ lines: [emptyRow('debit'), emptyRow('credit')] }))).toMatch(/two accounts/i)
    expect(scheduleProblem(sched({ interval: '0' }), form())).toMatch(/whole number/i)
    expect(scheduleProblem(sched({ interval: '1.5' }), form())).toMatch(/whole number/i)
    expect(scheduleProblem(sched({ endKind: 'on', endDate: '2026-01-01' }), form())).toMatch(/end date is before/i)
    expect(scheduleProblem(sched({ endKind: 'after', count: '' }), form())).toMatch(/how many/i)
  })
  it('needs balanced amounts to post automatically, but not for a review draft', () => {
    const open = form({ lines: [{ ...emptyRow('debit'), account_id: 'bill' }, { ...emptyRow('credit'), account_id: 'bank' }] })
    expect(scheduleProblem(sched(), open)).toMatch(/amount on every line/i)
    expect(scheduleProblem(sched({ mode: 'draft' }), open)).toBeNull()
    const off = form({ lines: [{ ...emptyRow('debit'), account_id: 'a', primary: '10' }, { ...emptyRow('credit'), account_id: 'b', primary: '9' }] })
    expect(scheduleProblem(sched(), off)).toMatch(/equal/i)
  })
})

describe('recurringBody', () => {
  it('sends the entry and the schedule', () => {
    const b = recurringBody(sched({ endKind: 'after', count: '12', interval: '3' }), form())
    expect(b).toMatchObject({ name: 'Rent', project_id: 'p1', currency: 'AED', mode: 'post', frequency: 'monthly', interval: 3, start_date: '2026-12-05', end_date: null, max_count: 12 })
    expect(b.lines).toEqual([
      { account_id: 'rent', direction: 'debit', amount: '3000', memo: null },
      { account_id: 'bank', direction: 'credit', amount: '3000', memo: null },
    ])
  })
  it('leaves empty amounts out of a review draft', () => {
    const open = form({ lines: [{ ...emptyRow('debit'), account_id: 'bill', primary: '0' }, { ...emptyRow('credit'), account_id: 'bank' }] })
    expect(recurringBody(sched({ mode: 'draft' }), open).lines.map((l) => l.amount)).toEqual([null, null])
  })
  it('ends on a date', () => {
    expect(recurringBody(sched({ endKind: 'on', endDate: '2027-12-05' }), form())).toMatchObject({ end_date: '2027-12-05', max_count: null })
  })
})

describe('dates', () => {
  it('summarises the rhythm', () => {
    expect(scheduleSummary('monthly', 1)).toBe('Every month')
    expect(scheduleSummary('weekly', 2)).toBe('Every 2 weeks')
    expect(scheduleSummary('yearly', 1)).toBe('Every year')
  })
  it('returns a monthly entry to the 31st after a short month', () => {
    expect([0, 1, 2, 3].map((i) => occurrence('2026-01-31', 'monthly', 1, i))).toEqual(['2026-01-31', '2026-02-28', '2026-03-31', '2026-04-30'])
    expect(occurrence('2026-03-02', 'weekly', 2, 3)).toBe('2026-04-13')
    expect(occurrence('2024-02-29', 'yearly', 1, 1)).toBe('2025-02-28')
  })
  it('counts the entries a past start date would make at once', () => {
    expect(backfillCount('2026-12-10', 'monthly', 1, '2026-12-05')).toBe(0)
    expect(backfillCount('2026-10-05', 'monthly', 1, '2026-12-05')).toBe(3)
  })
})
