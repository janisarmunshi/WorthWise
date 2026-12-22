import { describe, expect, it } from 'vitest'
import type { ReportColumn, ReportData, ReportRow } from '@/lib/api'
import { GROUP_PALETTE, QUICK, canShowChanges, changesOf, groupColors, trendPoints } from '@/lib/reportLook'

const col = (key: string, kind: string, part: ReportColumn['part'] = null): ReportColumn =>
  ({ key, label: key, kind, currency: 'GHS', date_from: null, date_to: null, project_id: null, part, group: part ? key.split(':')[0] : null })
const row = (key: string, values: (string | null)[], depth = 1, has_children = false): ReportRow =>
  ({ key, label: key, kind: 'account', section: 'asset', depth, account_id: null, has_children, values, drill: values.map(() => ({ account_id: 'a', include_descendants: false }) as never) })
const report = (columns: ReportColumn[], rows: ReportRow[]): ReportData =>
  ({ report: 'balance-sheet', currency: 'GHS', currency_view: 'mine', restricted: false, complete: true, missing_rates: [], balanced: null, columns, rows })

describe('quick period chips', () => {
  it('are 1M, 3M, 6M, 1Y and All', () =>
    expect(QUICK.map((q) => [q.label, q.preset])).toEqual([['1M', 'this-month'], ['3M', 'last-3'], ['6M', 'last-6'], ['1Y', 'last-12'], ['All', 'all']]))
})

describe('groupColors', () => {
  it('colours the top groups in report order and wraps round the palette', () => {
    const rows = [row('h1', [], 1, true), row('a', [], 2), row('h2', [], 1, true), row('sub', [], 2, true), ...Array.from({ length: 8 }, (_, i) => row(`x${i}`, [], 1, true))]
    const c = groupColors(rows)
    expect(c.get('h1')).toBe(0)
    expect(c.get('h2')).toBe(1)
    expect(c.has('sub')).toBe(false)
    expect(c.has('a')).toBe(false)
    expect(c.get('x7')).toBe(9 % GROUP_PALETTE.length)
  })
  it('under a single root, colours the root\'s children, headings or not', () => {
    const rows = [row('root', [], 1, true), row('food', [], 2, true), row('groceries', [], 3), row('rent', [], 2), { ...row('direct', [], 2), kind: 'direct' as const }]
    const c = groupColors(rows)
    expect([...c.entries()]).toEqual([['food', 0], ['rent', 1], ['direct', 2]])
  })
})

describe('changes', () => {
  const months = [col('2026-10', 'period'), col('2026-11', 'period'), col('2026-12', 'period')]
  it('needs at least two periods', () => {
    expect(canShowChanges(report(months, []))).toBe(true)
    expect(canShowChanges(report([col('total', 'total')], []))).toBe(false)
    expect(canShowChanges(report([col('p1', 'project'), col('p2', 'project'), col('total', 'total')], []))).toBe(false)
  })
  it('is only for month, quarter or year columns, not debit and credit or start and end', () => {
    expect(canShowChanges(report([col('total:debit', 'debit'), col('total:credit', 'credit')], []))).toBe(false)
    expect(canShowChanges(report([col('total:start', 'start'), col('total:end', 'end'), col('total:change', 'change')], []))).toBe(false)
  })
  it('subtracts the previous period and leaves the first and the total empty', () => {
    const r = changesOf(report([...months, col('total', 'total')], [row('cash', ['100', '150', '120.5', '370.5'])]))
    expect(r.rows[0].values).toEqual([null, '50', '-29.5', null])
    expect(r.rows[0].drill.every((d) => d === null)).toBe(true)
  })
  it('keeps unknown values unknown', () =>
    expect(changesOf(report(months, [row('land', [null, '200', '260'])])).rows[0].values).toEqual([null, null, '60']))
  it('compares like part with like part', () => {
    const split = [col('2026-11:p', 'period', 'primary'), col('2026-11:t', 'period', 'total'), col('2026-12:p', 'period', 'primary'), col('2026-12:t', 'period', 'total')]
    expect(changesOf(report(split, [row('cash', ['10', '15', '12', '20'])])).rows[0].values).toEqual([null, null, '2', '5'])
  })
})

describe('trendPoints', () => {
  it('needs at least three prices, oldest first', () => {
    expect(trendPoints([{ as_of: '2026-01-01', price: '1' }, { as_of: '2026-02-01', price: '2' }])).toBeNull()
    expect(trendPoints([{ as_of: '2026-03-01', price: '3' }, { as_of: '2026-01-01', price: '1' }, { as_of: '2026-02-01', price: '2.5' }]))
      .toEqual([{ date: '2026-01-01', value: 1 }, { date: '2026-02-01', value: 2.5 }, { date: '2026-03-01', value: 3 }])
  })
})

describe('gainPercent', () => {
  it('is the unrealised gain over cost', async () => {
    const { gainPercent } = await import('@/lib/investments')
    expect(gainPercent('25', '100')).toBe('+25.0%')
    expect(gainPercent('-12.5', '50')).toBe('-25.0%')
    expect(gainPercent('0', '100')).toBe('0.0%')
    expect(gainPercent(null, '100')).toBeNull()
    expect(gainPercent('5', '0')).toBeNull()
  })
})

describe('changeTone', () => {
  it('is good when assets or income rise and when debt or spending fall', async () => {
    const { changeTone } = await import('@/lib/reportLook')
    expect(changeTone('asset', '50')).toBe('good')
    expect(changeTone('asset', '-50')).toBe('bad')
    expect(changeTone('liability', '-1960')).toBe('good')
    expect(changeTone('expense', '300')).toBe('bad')
    expect(changeTone('income', '0.00')).toBeNull()
    expect(changeTone('asset', null)).toBeNull()
  })
})
