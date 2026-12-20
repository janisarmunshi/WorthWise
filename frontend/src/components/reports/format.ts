import type { ReportColumn, ReportData, ReportRow } from '@/lib/api'
import { formatMoney, plainDecimal } from '@/lib/money'

export function cellText(report: ReportData, row: ReportRow, index: number): string {
  const value = row.values[index]
  if (value === null) return ''
  const column = report.columns[index]
  if (column.kind === 'change_pct' || row.percent || row.key === 'savings_rate' || row.key === 'net_worth_pct') {
    return `${formatMoney(plainDecimal(value), null, 1)}%`
  }
  return formatMoney(plainDecimal(value), column.currency ?? report.currency)
}

export function columnHeading(report: ReportData, column: ReportColumn): string {
  if (report.currency) {
    // projects side by side in one currency: say each is converted, so they add up to the Total
    if (!report.columns.some((c) => c.kind === 'project')) return column.label
    return column.kind === 'project' ? `${column.label} (in ${report.currency})` : `${column.label} (${report.currency})`
  }
  if (!column.currency || column.kind === 'currency') return column.label
  return `${column.label} (${column.currency})`
}

export const amount = (value: string, currency: string | null) => formatMoney(plainDecimal(value), currency)

const PART_LABELS = { primary: 'Primary', secondary: 'Secondary', total: 'Total' } as const

export function partLabel(c: ReportColumn): string {
  return c.part ? PART_LABELS[c.part] : ''
}

/** Consecutive columns of one group share a heading; a column without parts is its own span. */
export function headerGroups(report: ReportData): { key: string; label: string; span: number; split: boolean }[] {
  const groups: { key: string; label: string; span: number; split: boolean }[] = []
  let last: string | null = null
  for (const c of report.columns) {
    if (c.part && c.group && c.group === last) {
      groups[groups.length - 1].span += 1
      if (c.part === 'total') groups[groups.length - 1].label = columnHeading(report, c)
      continue
    }
    groups.push({ key: c.group ?? c.key, label: columnHeading(report, c), span: 1, split: !!c.part })
    last = c.part ? c.group : null
  }
  return groups
}
