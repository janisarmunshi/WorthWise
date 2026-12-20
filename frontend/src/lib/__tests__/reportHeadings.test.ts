import { describe, expect, it } from 'vitest'
import { columnHeading, headerGroups, partLabel } from '@/components/reports/format'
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
