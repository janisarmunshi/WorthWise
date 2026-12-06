import { describe, expect, it } from 'vitest'
import { buildCalendar, fixedAmount, recurringEvents, subscriptionCosts, timesPerYear, unitsText } from '@/lib/bills'
import type { RecurringEntry } from '@/lib/api'

const entry = (over: Partial<RecurringEntry>): RecurringEntry => ({
  id: 'r', name: 'Netflix', project_id: 'p', currency: 'INR', kind: 'subscription', mode: 'post', frequency: 'monthly', interval: 1,
  start_date: '2026-01-15', end_date: null, max_count: null, next_index: 11, generated_count: 11, active: true,
  next_due: '2026-12-15', last_due: '2026-11-15', last_run_at: null, last_error: null, upcoming: [], status: 'active',
  lines: [{ account_id: 'a', direction: 'debit', amount: '649' }, { account_id: 'b', direction: 'credit', amount: '649' }], ...over,
}) as RecurringEntry

describe('subscriptions', () => {
  it('works out how often an entry repeats in a year', () => {
    expect(timesPerYear({ frequency: 'monthly', interval: 1 })).toBe(12)
    expect(timesPerYear({ frequency: 'monthly', interval: 3 })).toBe(4)
    expect(timesPerYear({ frequency: 'weekly', interval: 2 })).toBe(26)
    expect(timesPerYear({ frequency: 'yearly', interval: 1 })).toBe(1)
  })
  it('adds up the yearly and monthly cost per currency, leaving out paused and variable ones', () => {
    const got = subscriptionCosts([
      entry({}), entry({ id: '2', name: 'Prime', frequency: 'yearly', lines: [{ account_id: 'a', direction: 'debit', amount: '1499' }, { account_id: 'b', direction: 'credit', amount: '1499' }] }),
      entry({ id: '3', active: false }), entry({ id: '4', lines: [{ account_id: 'a', direction: 'debit', amount: null }, { account_id: 'b', direction: 'credit', amount: null }] }),
      entry({ id: '5', kind: 'bill' }), entry({ id: '6', currency: 'AED' }),
    ])
    expect(got.map((c) => [c.currency, unitsText(c.yearly), c.count])).toEqual([['AED', '7788.0000', 1], ['INR', '9287.0000', 2]])
    expect(unitsText(got[1].monthly)).toBe('773.9166')
  })
  it('reads the fixed amount of an entry', () => {
    expect(fixedAmount(entry({}))).toBe(6490000n)
    expect(fixedAmount(entry({ lines: [{ account_id: 'a', direction: 'debit', amount: '0' }] }))).toBeNull()
  })
})

describe('calendar', () => {
  it('lists the due dates falling in a month, from the next one on', () => {
    const got = recurringEvents([entry({})], 2027, 2)
    expect(got.map((e) => [e.date, e.title, e.amount])).toEqual([['2027-02-15', 'Netflix', '649.0000']])
    expect(recurringEvents([entry({})], 2026, 11)).toEqual([])
    expect(recurringEvents([entry({ end_date: '2027-01-31' })], 2027, 2)).toEqual([])
    expect(recurringEvents([entry({ active: false })], 2027, 2)).toEqual([])
  })
  it('lays a month out in weeks starting on Monday', () => {
    const weeks = buildCalendar(2026, 12, [{ date: '2026-12-25', title: 'x', amount: null, currency: null, kind: 'recurring' }])
    expect(weeks.every((w) => w.length === 7)).toBe(true)
    expect(weeks[0].map((c) => c.date)).toEqual([null, '2026-12-01', '2026-12-02', '2026-12-03', '2026-12-04', '2026-12-05', '2026-12-06'])
    expect(weeks.flat().find((c) => c.date === '2026-12-25')?.events).toHaveLength(1)
    expect(weeks.flat().filter((c) => c.date).length).toBe(31)
  })
})
