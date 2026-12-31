import { describe, expect, it } from 'vitest'
import { chartColumn, columnHeading, currencyColumns, drillTitle, headerGroupClass, headerGroups, partLabel } from '@/components/reports/format'
import type { ReportColumn, ReportData } from '@/lib/api'

const col = (key: string, label: string, kind: string, currency: string | null): ReportColumn => ({
  key, label, kind, currency, date_from: null, date_to: '2026-12-31', project_id: kind === 'project' ? key : null, part: null, group: null,
})
const part = (group: string, label: string, p: 'primary' | 'secondary' | 'total'): ReportColumn => ({
  ...col(p === 'total' ? group : `${group}~${p}`, label, p === 'total' ? 'total' : 'part', 'INR'), part: p, group,
})

const report = (currency: string | null, columns: ReportColumn[]) => ({ currency, columns }) as unknown as ReportData

describe('report column headings', () => {
  it('says projects side by side are converted, so they add up to the Total', () => {
    const side = report('INR', [col('uae', 'UAE - Accounts', 'project', 'INR'), col('total', 'Total', 'total', 'INR')])
    expect(side.columns.map((c) => columnHeading(side, c))).toEqual(['UAE - Accounts (in INR)', 'Total (INR)'])
  })

  it('stays plain with one total or with periods', () => {
    const one = report('INR', [col('total', 'Total', 'total', 'INR')])
    expect(columnHeading(one, one.columns[0])).toBe('Total')
    const months = report('INR', [col('m:2026-01-01', 'Jan 2026', 'period', 'INR'), col('total', 'Total', 'total', 'INR')])
    expect(months.columns.map((c) => columnHeading(months, c))).toEqual(['Jan 2026', 'Total'])
  })

  it('keeps each project in its own currency, and currency columns, as before', () => {
    const byProject = report(null, [col('uae', 'UAE', 'project', 'AED')])
    expect(columnHeading(byProject, byProject.columns[0])).toBe('UAE (AED)')
    const entered = report(null, [col('AED', 'AED', 'currency', 'AED')])
    expect(columnHeading(entered, entered.columns[0])).toBe('AED')
  })
})

describe('split column headers', () => {
  const split = report('INR', [
    part('total', 'Total', 'primary'), part('total', 'Total', 'secondary'), part('total', 'Total', 'total'),
    col('change', 'Change', 'change', 'INR'),
  ])
  it('groups split columns under one heading', () => {
    expect(headerGroups(split).map((g) => [g.label, g.span, g.split])).toEqual([['Total', 3, true], ['Change', 1, false]])
  })
  it('names each part', () => expect(split.columns.map(partLabel)).toEqual(['Primary', 'Secondary', 'Total', '']))
})

describe('split group headings sit over their columns', () => {
  it('centres a split group heading and does not also right-align it', () => {
    const cls = headerGroupClass({ split: true }).split(/\s+/)
    expect(cls).toContain('text-center')
    expect(cls).not.toContain('text-right')
  })
  it('keeps a single column heading right-aligned', () => {
    const cls = headerGroupClass({ split: false }).split(/\s+/)
    expect(cls).toContain('text-right')
    expect(cls).not.toContain('text-center')
  })
})

describe('surplus drill in the as-entered view', () => {
  const cur = (code: string, p: 'primary' | 'secondary' | 'total'): ReportColumn => ({
    ...col(p === 'total' ? code : `${code}~${p}`, code, p === 'total' ? 'currency' : 'part', code), part: p, group: code,
  })
  const entered = {
    currency: null,
    columns: [cur('AED', 'primary'), cur('AED', 'secondary'), cur('AED', 'total'), cur('USD', 'primary'), cur('USD', 'secondary'), cur('USD', 'total')],
    rows: [{ key: 'net', label: 'Net', kind: 'surplus', section: 's', depth: 0, account_id: null, has_children: false,
      values: ['1', '2', '3', '4', '5', '9'], drill: [null, null, null, null, null, null] }],
  } as unknown as ReportData

  it('keeps Primary, Secondary and Total of the clicked currency', () => {
    const r = currencyColumns(entered, 'USD')
    expect(r.columns.map((c) => c.key)).toEqual(['USD~primary', 'USD~secondary', 'USD'])
    expect(r.rows[0].values).toEqual(['4', '5', '9'])
    expect(r.rows[0].drill).toHaveLength(3)
  })
  it('keeps a plain currency column without parts', () => {
    const plain = { ...entered, columns: [col('AED', 'AED', 'currency', 'AED'), col('USD', 'USD', 'currency', 'USD')],
      rows: [{ ...entered.rows[0], values: ['3', '9'], drill: [null, null] }] } as unknown as ReportData
    expect(currencyColumns(plain, 'USD').rows[0].values).toEqual(['9'])
  })
  it('shows nothing for a currency that is not there', () => {
    const r = currencyColumns(entered, 'EUR')
    expect(r.columns).toEqual([])
    expect(r.rows).toEqual([])
  })
})

describe('chartColumn', () => {
  const months = report(null, [part('m1', 'Jan 2026', 'primary'), part('m1', 'Jan 2026', 'secondary'), part('m1', 'Jan 2026', 'total')])
  it('takes the chosen column', () => {
    expect(chartColumn(months, 'm1~secondary')).toBe(1)
  })
  it('falls back to a total, never a Primary-only part', () => {
    expect(chartColumn(months, 'total')).toBe(2)
    const plain = report('INR', [col('a', 'A', 'project', 'INR'), col('total', 'Total', 'total', 'INR')])
    expect(chartColumn(plain, 'missing')).toBe(1)
    expect(chartColumn(report('INR', [col('a', 'A', 'project', 'INR')]), 'missing')).toBe(0)
  })
})

describe('drillTitle', () => {
  it('names the part that was clicked', () => {
    expect(drillTitle('Groceries', part('m1', 'Jan 2026', 'secondary'))).toBe('Groceries — Jan 2026, Secondary')
    expect(drillTitle('Groceries', part('m1', 'Jan 2026', 'total'))).toBe('Groceries — Jan 2026, Total')
    expect(drillTitle('Groceries', col('total', 'Total', 'total', 'INR'))).toBe('Groceries — Total')
  })
})

describe('headerGroupClass padding', () => {
  it('leaves vertical padding to the cell, so the two never clash', () => {
    expect(headerGroupClass({ split: true }).split(/\s+/).filter((c) => c.startsWith('py-'))).toEqual([])
  })
})
