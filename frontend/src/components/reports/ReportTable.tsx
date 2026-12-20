import { useState } from 'react'
import type { DrillRef, ReportData, ReportRow } from '@/lib/api'
import { visibleRows } from '@/lib/rows'
import { cellText, headerGroups, partLabel } from './format'

interface Props {
  report: ReportData
  onDrill: (ref: DrillRef, title: string) => void
  /** Rows to leave out of the table. */
  hide?: (row: ReportRow) => boolean
  /** Headings below the top level start closed and open on click. */
  collapsible?: boolean
}

const STRONG = new Set(['total', 'computed'])

export function ReportTable({ report, onDrill, hide, collapsible }: Props) {
  const [open, setOpen] = useState<Set<string>>(new Set())
  const split = report.columns.some((c) => c.part)
  const all = report.rows.filter((r) => !hide?.(r))
  const rows = collapsible ? visibleRows(all, open) : all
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
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-xs text-slate-500 border-b border-slate-200">
            <th rowSpan={split ? 2 : 1} scope="col" className="py-1 pr-2 text-left font-medium sticky left-0 bg-white">{report.currency ? `Amounts in ${report.currency}` : ''}</th>
            {headerGroups(report).map((g) => (
              <th
                key={g.key}
                scope={g.split ? 'colgroup' : 'col'}
                colSpan={g.span}
                rowSpan={split && !g.split ? 2 : 1}
                className={`py-1 pl-3 text-right font-medium whitespace-nowrap ${g.split ? 'text-center' : ''}`}
              >
                {g.label}
              </th>
            ))}
          </tr>
          {split && (
            <tr className="text-xs text-slate-500 border-b border-slate-200">
              {report.columns.filter((c) => c.part).map((c) => (
                <th key={c.key} scope="col" className="py-1 pl-3 text-right font-medium whitespace-nowrap">{partLabel(c)}</th>
              ))}
            </tr>
          )}
        </thead>
        {sections.map((section) => (
        <tbody key={section[0].key} className="report-section">
          {section.map((row) => (
            <tr key={row.key} className={`border-b border-slate-100 hover:bg-slate-50 ${STRONG.has(row.kind) ? 'font-semibold border-slate-300' : ''}`}>
              {/* the row name stays in view while wide tables scroll sideways on a phone */}
              <td className={`py-1 pr-2 min-w-[8rem] sticky left-0 bg-white ${row.has_children ? 'font-medium' : ''} ${row.kind === 'direct' ? 'italic text-slate-500' : ''}`} style={{ paddingLeft: (row.depth - 1) * 16 }}>
                {collapsible && row.has_children && row.depth > 1 ? (
                  <button onClick={() => toggle(row.key)} aria-expanded={open.has(row.key)} className="hover:text-emerald-700">
                    {open.has(row.key) ? '▾' : '▸'} {row.label}
                  </button>
                ) : (
                  row.label
                )}
              </td>
              {report.columns.map((c, i) => {
                const text = cellText(report, row, i)
                const ref = row.drill[i]
                return (
                  <td key={c.key} className="py-1 pl-3 text-right font-mono whitespace-nowrap">
                    {ref && text ? (
                      <button onClick={() => onDrill(ref, `${row.label} — ${c.label}`)} className="hover:underline hover:text-emerald-700" title="Show the entries behind this figure">
                        {text}
                      </button>
                    ) : (
                      text
                    )}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
        ))}
      </table>
    </div>
  )
}
