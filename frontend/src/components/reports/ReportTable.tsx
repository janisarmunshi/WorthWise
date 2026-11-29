import type { DrillRef, ReportData, ReportRow } from '@/lib/api'
import { cellText, columnHeading } from './format'

interface Props {
  report: ReportData
  onDrill: (ref: DrillRef, title: string) => void
  /** Replaces the label of the total rows etc. is not needed; hides rows. */
  hide?: (row: ReportRow) => boolean
}

const STRONG = new Set(['total', 'computed'])

export function ReportTable({ report, onDrill, hide }: Props) {
  const rows = report.rows.filter((r) => !hide?.(r))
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
            <th className="py-1 pr-2 text-left font-medium">{report.currency ? `Amounts in ${report.currency}` : ''}</th>
            {report.columns.map((c) => (
              <th key={c.key} className="py-1 pl-3 text-right font-medium whitespace-nowrap">{columnHeading(report, c)}</th>
            ))}
          </tr>
        </thead>
        {sections.map((section) => (
        <tbody key={section[0].key} className="report-section">
          {section.map((row) => (
            <tr key={row.key} className={`border-b border-slate-100 hover:bg-slate-50 ${STRONG.has(row.kind) ? 'font-semibold border-slate-300' : ''}`}>
              <td className={`py-1 pr-2 ${row.has_children ? 'font-medium' : ''} ${row.kind === 'direct' ? 'italic text-slate-500' : ''}`} style={{ paddingLeft: (row.depth - 1) * 16 }}>
                {row.label}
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
