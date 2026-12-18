import type { ReportColumn, ReportData, ReportRow } from '@/lib/api'
import type { CurrencyView } from '@/lib/reportParams'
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

/** True when some column is not in the report's own currency (projects side by side in their own). */
function mixed(report: ReportData): boolean {
  return !report.currency || report.columns.some((c) => c.currency && c.currency !== report.currency)
}

export function columnHeading(report: ReportData, column: ReportColumn): string {
  if (!column.currency || column.kind === 'currency' || !mixed(report)) return column.label
  return `${column.label} (${column.currency})`
}

/** The note above the row names: only when every column is in one currency. */
export function amountsNote(report: ReportData): string {
  return report.currency && !mixed(report) ? `Amounts in ${report.currency}` : ''
}

/** A project's figure in a converting view is in that project's currency, so its entries are too. */
export function drillCurrencyView(view: CurrencyView, projectId: string | null | undefined): CurrencyView {
  return projectId && (view === 'mine' || view === 'other') ? 'project' : view
}

export const amount = (value: string, currency: string | null) => formatMoney(plainDecimal(value), currency)
