import { useState } from 'react'
import type { DrillRef, ReportData, ReportRow } from '@/lib/api'
import { visibleRows } from '@/lib/rows'
import { GROUP_PALETTE, changeTone, groupColors, isPeriod } from '@/lib/reportLook'
import { useIsDark } from '@/lib/theme'
import { cellText, drillTitle, headerGroupClass, headerGroups, partLabel } from './format'

interface Props {
  report: ReportData
  onDrill: (ref: DrillRef, title: string) => void
  /** Rows to leave out of the table. */
  hide?: (row: ReportRow) => boolean
  /** Headings below the top level start closed and open on click. */
  collapsible?: boolean
  /** The figures are changes from the period before: signed and coloured. */
  changes?: boolean
}

const STRONG = new Set(['total', 'computed', 'surplus'])
/** The bottom line of a report gets the strongest tint. */
const BOTTOM = new Set(['net_worth', 'net', 'total:equity_and_liabilities'])
const SECTION_LABELS: Record<string, string> = {
  asset: 'Assets', liability: 'Liabilities', equity: 'Equity', income: 'Income', expense: 'Expenses',
}

export function ReportTable({ report, onDrill, hide, collapsible, changes = false }: Props) {
  const [open, setOpen] = useState<Set<string>>(new Set())
  const dark = useIsDark()
  const split = report.columns.some((c) => c.part)
  const all = report.rows.filter((r) => !hide?.(r))
  const rows = collapsible ? visibleRows(all, open) : all
  const chips = groupColors(all)
  // the latest period, or the total, is the column people read first
  const lastIndex = (() => {
    const t = report.columns.findIndex((c) => c.kind === 'total' && !c.part)
    if (t >= 0) return t
    const periods = report.columns.map((c, i) => [c, i] as const).filter(([c]) => isPeriod(c.kind))
    return periods.length > 1 ? periods[periods.length - 1][1] : -1
  })()
  const toggle = (key: string) =>
    setOpen((s) => {
      const next = new Set(s)
      if (!next.delete(key)) next.add(key)
      return next
    })
  // one table body per section, so printing breaks the page between sections
  const sections: ReportRow[][] = []
  for (const row of rows) {
    const current = sections[sections.length - 1]
    if (current && current[0].section === row.section) current.push(row)
    else sections.push([row])
  }
  if (!rows.length) return <p className="text-sm text-slate-500">Nothing to show for this period and these projects.</p>
  const width = report.columns.length + 1
  // a year of months (or more) packs its figures closer, so it fits a laptop screen without scrolling
  const dense = report.columns.length > 8
  const pad = dense ? 'pl-2 pr-2' : 'pl-3 pr-4'
  return (
    <div className="overflow-x-auto rounded-xl border border-slate-200 print:border-0">
      <table className="w-full text-sm tabular-nums">
        <thead>
          <tr className="text-xs text-slate-500 border-b border-slate-200">
            <th rowSpan={split ? 2 : 1} scope="col" className="py-2.5 pl-4 pr-2 text-left font-medium sticky left-0 z-10 bg-white">{report.currency ? `Amounts in ${report.currency}` : ''}</th>
            {headerGroups(report).map((g) => (
              <th
                key={g.key}
                scope={g.split ? 'colgroup' : 'col'}
                colSpan={g.span}
                rowSpan={split && !g.split ? 2 : 1}
                className={`${headerGroupClass(g)} py-2.5 ${dense ? 'pr-2' : 'pr-4'}`}
              >
                {g.label}
              </th>
            ))}
          </tr>
          {split && (
            <tr className="text-xs text-slate-500 border-b border-slate-200">
              {report.columns.filter((c) => c.part).map((c) => (
                <th key={c.key} scope="col" className={`py-1.5 ${dense ? 'pl-2' : 'pl-3'} text-right font-medium whitespace-nowrap`}>{partLabel(c)}</th>
              ))}
            </tr>
          )}
        </thead>
        {sections.map((section) => (
        <tbody key={section[0].key} className="report-section">
          {SECTION_LABELS[section[0].section] && sections.length > 1 && (
            <tr>
              <th colSpan={width} scope="colgroup" className="pt-4 pb-1 pl-4 text-left text-xs font-semibold text-slate-500 sticky left-0 bg-white">
                {SECTION_LABELS[section[0].section]}
              </th>
            </tr>
          )}
          {section.map((row) => {
            const strong = STRONG.has(row.kind)
            const bottom = BOTTOM.has(row.key)
            const tint = bottom ? 'bg-emerald-50' : strong ? 'bg-slate-50' : 'bg-white'
            const slot = chips.get(row.key)
            return (
            <tr key={row.key} className={`border-b border-slate-100 hover:bg-slate-50 ${strong || bottom ? 'font-semibold' : ''} ${tint}`}>
              {/* the row name stays in view while wide tables scroll sideways on a phone */}
              <td className={`py-2 pr-2 min-w-[9rem] sticky left-0 z-10 ${tint} ${row.has_children ? 'font-medium' : ''} ${row.kind === 'direct' ? 'italic text-slate-500' : ''}`} style={{ paddingLeft: 16 + (row.depth - 1) * 16 }}>
                <span className="flex items-center gap-2">
                  {slot !== undefined && (
                    <span aria-hidden="true" className="inline-block h-2.5 w-2.5 shrink-0 rounded-sm"
                      style={{ background: GROUP_PALETTE[slot][dark ? 'dark' : 'light'] }} />
                  )}
                  {collapsible && row.has_children && row.depth > 1 ? (
                    <button onClick={() => toggle(row.key)} aria-expanded={open.has(row.key)} className="hover:text-emerald-700">
                      {open.has(row.key) ? '▾' : '▸'} {row.label}
                    </button>
                  ) : (
                    row.label
                  )}
                </span>
              </td>
              {report.columns.map((c, i) => {
                const raw = row.values[i]
                const text = cellText(report, row, i)
                const ref = row.drill[i]
                const neg = raw !== null && raw.trim().startsWith('-')
                const news = changes ? changeTone(row.section, raw) : null
                const tone = news === 'good' ? 'text-gain' : news === 'bad' || (!changes && neg) ? 'text-rose-600' : ''
                const shown = changes && text && raw !== null && !neg && !/^-?0(\.0*)?$/.test(raw) ? `+${text}` : changes && raw === null ? '—' : text
                return (
                  <td key={c.key} className={`py-2 ${pad} text-right whitespace-nowrap ${dense ? 'text-xs' : ''} ${tone} ${i === lastIndex && !bottom && !strong ? 'bg-slate-50/70' : ''}`}>
                    {ref && text ? (
                      <button onClick={() => onDrill(ref, drillTitle(row.label, c))} className="hover:underline hover:text-emerald-700" title="Show the entries behind this figure">
                        {shown}
                      </button>
                    ) : (
                      shown
                    )}
                  </td>
                )
              })}
            </tr>
            )
          })}
        </tbody>
        ))}
      </table>
    </div>
  )
}
