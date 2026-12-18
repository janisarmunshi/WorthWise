import type { ReportColumn, ReportData, ReportRow } from '@/lib/api'
import { formatMoney, plainDecimal } from '@/lib/money'

export function cellText(report: ReportData, row: ReportRow, index: number): string {
  const value = row.values[index]
  if (value === null) return ''
  const column = report.columns[index]
  if (column.kind === 'change_pct' || row.key === 'savings_rate' || row.key === 'net_worth_pct') {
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
