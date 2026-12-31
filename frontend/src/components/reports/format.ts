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
/** Classes for a top heading cell: a split group is centred over its parts, a single column right-aligned. */
export function headerGroupClass(g: { split: boolean }): string {
  return `pl-3 font-medium whitespace-nowrap ${g.split ? 'text-center' : 'text-right'}`
}

/** Only one currency's columns of an as-entered report: its Primary, Secondary and Total, or its plain column. */
export function currencyColumns(report: ReportData, currency: string): ReportData {
  const keep = report.columns.flatMap((c, i) => ((c.group ?? c.key) === currency ? [i] : []))
  return {
    ...report,
    columns: keep.map((i) => report.columns[i]),
    rows: keep.length ? report.rows.map((r) => ({ ...r, values: keep.map((i) => r.values[i]), drill: keep.map((i) => r.drill[i]) })) : [],
  }
}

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

/** The title above a drill-down: the row, the column, and the part when the column is split. */
export function drillTitle(rowLabel: string, column: ReportColumn): string {
  return `${rowLabel} — ${column.label}${column.part ? `, ${partLabel(column)}` : ''}`
}

/** The column a chart draws: the chosen one, else a total (never a Primary- or Secondary-only part), else the first. */
export function chartColumn(report: ReportData, choice: string): number {
  const cols = report.columns
  const chosen = cols.findIndex((c) => c.key === choice)
  if (chosen >= 0) return chosen
  const whole = (c: ReportColumn) => !c.part || c.part === 'total'
  const total = cols.findIndex((c) => c.kind === 'total' && whole(c))
  if (total >= 0) return total
  const anyWhole = cols.findIndex((c) => c.part === 'total')
  return anyWhole >= 0 ? anyWhole : Math.max(0, cols.findIndex(whole))
}
