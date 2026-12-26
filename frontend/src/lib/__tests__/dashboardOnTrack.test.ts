import { describe, expect, it } from 'vitest'
import type { Budget, Goal, ReportData } from '@/lib/api'
import type { GoalProgress } from '@/lib/plan'
import { budgetRing, debtChange, goalOrder, monthFlows, projectValues, rangeStart, savingsRate, seriesChange } from '@/lib/dashboard'

const pt = (date: string, net_worth: string, liabilities = '0') => ({ date, assets: net_worth, liabilities, net_worth })

describe('rangeStart', () => {
  it('goes back whole months from today', () => {
    expect(rangeStart('2026-12-20', '1Y')).toBe('2025-12-20')
    expect(rangeStart('2026-12-20', '3M')).toBe('2026-09-20')
    expect(rangeStart('2026-12-20', '5Y')).toBe('2021-12-20')
  })
  it('clamps to the end of a shorter month', () => expect(rangeStart('2026-03-31', '1M')).toBe('2026-02-28'))
})

describe('seriesChange', () => {
  it('is zero with no points', () => expect(seriesChange([])).toEqual({ start: '0', end: '0', change: '0', percent: null }))
  it('compares the first and last point', () =>
    expect(seriesChange([pt('2026-01-01', '100000'), pt('2026-06-01', '105000'), pt('2026-12-20', '112000')]))
      .toEqual({ start: '100000', end: '112000', change: '12000', percent: 12 }))
  it('has no percent from zero or below', () => {
    expect(seriesChange([pt('2026-01-01', '0'), pt('2026-12-20', '500')]).percent).toBeNull()
    expect(seriesChange([pt('2026-01-01', '-200'), pt('2026-12-20', '500')])).toMatchObject({ change: '700', percent: null })
  })
  it('rounds the percent to one decimal', () =>
    expect(seriesChange([pt('2026-01-01', '300'), pt('2026-12-20', '301')]).percent).toBe(0.3))
})

describe('debtChange', () => {
  it('measures debt paid down since the month began', () =>
    expect(debtChange([pt('2026-11-23', '0', '320'), pt('2026-11-30', '0', '300'), pt('2026-12-20', '0', '250')], '2026-12-01'))
      .toEqual({ owed: '250', paidDown: '50' }))
  it('uses the first point when none is before the month', () =>
    expect(debtChange([pt('2026-12-05', '0', '100'), pt('2026-12-20', '0', '130')], '2026-12-01')).toEqual({ owed: '130', paidDown: '-30' }))
  it('is zero with no points', () => expect(debtChange([], '2026-12-01')).toEqual({ owed: '0', paidDown: '0' }))
})

describe('savingsRate', () => {
  it('is the share of income kept', () => expect(savingsRate('31000', '18600')).toBe(60))
  it('is unknown without income', () => expect(savingsRate('0', '-5')).toBeNull())
})

const budget = (over: Partial<Budget>): Budget => ({
  id: Math.random().toString(), household_id: 'o', project_id: null, name: 'Food', kind: 'expense', currency: 'GHS', period: '2026-12',
  limit_amount: '1000', notes: null, carry_forward: false, spent: '400', is_over_budget: false, missing_rates: [], ...over,
})

describe('budgetRing', () => {
  it('adds up this month in the main currency and works out a daily allowance', () => {
    const r = budgetRing([budget({}), budget({ currency: 'GBP' }), budget({ spent: null }), budget({ period: '2026-11' })], [], '2026-12', 'GHS', '2026-12-20')
    expect(r).toMatchObject({ limit: '1000', spent: '400', left: '600', perDay: '50', over: 0, near: 0, onTrack: 1 })
    expect(r.others.map((b) => b.currency)).toEqual(['GBP'])
  })
  it('has no allowance once the limit is used up', () => {
    const r = budgetRing([budget({ spent: '1200', is_over_budget: true }), budget({ spent: '850' })], [], '2026-12', 'GHS', '2026-12-20')
    expect(r).toMatchObject({ limit: '2000', spent: '2050', left: '-50', perDay: null, over: 1, near: 1, onTrack: 0 })
  })
  it('uses planned spending as the limit of a project that has none this month', () => {
    const plans = [
      { project_id: 'house', currency: 'GHS', planned_spending: '500', spent: '450' },
      { project_id: 'shop', currency: 'GHS', planned_spending: '9000', spent: '100' },
    ]
    const r = budgetRing([budget({ project_id: 'shop' })], plans, '2026-12', 'GHS', '2026-12-20')
    expect(r).toMatchObject({ limit: '1500', spent: '850', near: 1, onTrack: 1 })
  })
})

describe('goalOrder', () => {
  const g = (name: string, target_date: string | null, reached = false) => ({
    goal: { id: name, name, target_amount: '1', currency: 'GHS', target_date, account_id: null, notes: null } as Goal,
    progress: { reached } as GoalProgress,
  })
  it('puts the nearest open goal first, undated next, reached last', () =>
    expect(goalOrder([g('done', '2026-01-01', true), g('undated', null), g('later', '2028-01-01'), g('soon', '2027-01-01')], 3).map((x) => x.goal.name))
      .toEqual(['soon', 'later', 'undated']))
})

const col = (key: string, date_from: string, date_to: string) =>
  ({ key, label: key, kind: 'amount', currency: 'GHS', date_from, date_to, project_id: null, part: null, group: null })
const row = (key: string, values: string[]) =>
  ({ key, label: key, kind: 'total' as const, section: '', depth: 0, account_id: null, has_children: false, values, drill: values.map(() => null) })
const report = (over: Partial<ReportData>): ReportData => ({
  report: 'x', currency: 'GHS', currency_view: 'mine', restricted: false, complete: true, missing_rates: [], columns: [], rows: [], balanced: null, ...over,
})

describe('monthFlows', () => {
  it('reads income, spending and the net per month, leaving out the total', () => {
    const r = report({
      columns: [col('2026-11', '2026-11-01', '2026-11-30'), col('2026-12', '2026-12-01', '2026-12-20'), col('total', '2026-11-01', '2026-12-20')],
      rows: [row('total:income', ['3000', '3100', '6100']), row('total:expense', ['1000', '1240', '2240']), row('net', ['2000', '1860', '3860'])],
    })
    expect(monthFlows(r)).toEqual([
      { month: '2026-11', income: '3000', spent: '1000', saved: '2000' },
      { month: '2026-12', income: '3100', spent: '1240', saved: '1860' },
    ])
  })
  it('is empty without a report', () => expect(monthFlows(undefined)).toEqual([]))
})

describe('projectValues', () => {
  it('takes the latest value of each project, largest first', () => {
    const r = report({
      series: [
        { key: 'p1', label: 'House Fund', currency: 'GHS', points: [pt('2026-12-01', '100'), pt('2026-12-20', '184800')] },
        { key: 'p2', label: 'Land', currency: 'GHS', points: [pt('2026-12-20', '180000')] },
        { key: 'p3', label: 'Empty', currency: 'GHS', points: [] },
        { key: 'total', label: 'Total', currency: 'GHS', points: [pt('2026-12-20', '364800')] },
      ],
    })
    expect(projectValues(r)).toEqual([
      { key: 'p1', label: 'House Fund', value: '184800' },
      { key: 'p2', label: 'Land', value: '180000' },
    ])
  })
})
