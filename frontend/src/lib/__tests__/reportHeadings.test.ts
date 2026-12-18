import { describe, expect, it } from 'vitest'
import { amountsNote, columnHeading, drillCurrencyView } from '@/components/reports/format'
import type { ReportColumn, ReportData } from '@/lib/api'

const col = (key: string, label: string, kind: string, currency: string | null): ReportColumn => ({
  key, label, kind, currency, date_from: null, date_to: '2026-12-31', project_id: kind === 'project' ? key : null,
})

const report = (currency: string | null, columns: ReportColumn[]) => ({ currency, columns }) as unknown as ReportData

describe('report column headings', () => {
  const sideBySide = report('INR', [col('uae', 'UAE - Accounts', 'project', 'AED'), col('in', 'India', 'project', 'INR'), col('total', 'Total', 'total', 'INR')])

  it('names each column’s currency when projects keep their own', () => {
    expect(sideBySide.columns.map((c) => columnHeading(sideBySide, c))).toEqual([
      'UAE - Accounts (AED)', 'India (INR)', 'Total (INR)',
    ])
    expect(amountsNote(sideBySide)).toBe('')
  })

  it('stays plain when every column is in the report currency', () => {
    const one = report('INR', [col('total', 'Total', 'total', 'INR')])
    expect(columnHeading(one, one.columns[0])).toBe('Total')
    expect(amountsNote(one)).toBe('Amounts in INR')
  })

  it('keeps currency columns and own-currency projects as before', () => {
    const entered = report(null, [col('AED', 'AED', 'currency', 'AED')])
    expect(columnHeading(entered, entered.columns[0])).toBe('AED')
    const byProject = report(null, [col('uae', 'UAE', 'project', 'AED')])
    expect(columnHeading(byProject, byProject.columns[0])).toBe('UAE (AED)')
    expect(amountsNote(byProject)).toBe('')
  })
})

describe('drilling into a figure', () => {
  it('shows a project’s figure in that project’s currency', () => {
    expect(drillCurrencyView('mine', 'uae')).toBe('project')
    expect(drillCurrencyView('other', 'uae')).toBe('project')
  })

  it('keeps the view for totals and other views', () => {
    expect(drillCurrencyView('mine', null)).toBe('mine')
    expect(drillCurrencyView('entered', 'uae')).toBe('entered')
    expect(drillCurrencyView('project', 'uae')).toBe('project')
  })
})
