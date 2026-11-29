import type { Project } from '@/lib/api'
import { PRESETS, type Preset } from '@/lib/periods'
import type { Columns, Compare, CurrencyView, ReportFilters } from '@/lib/reportParams'
import { CurrencySelect } from '@/components/CurrencySelect'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1 bg-white'

interface Props {
  filters: ReportFilters
  onChange: (patch: Partial<ReportFilters>) => void
  projects: Project[]
  /** No single total in this view, so compare and columns don't apply. */
  multi: boolean
  /** The member's reading currency (falls back to the organization's). */
  myCurrency: string
  onChangeMyCurrency: (code: string) => void
  canSeeFullAmounts: boolean
}

function Label({ text, children }: { text: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-0.5 text-[11px] text-slate-500">
      {text}
      {children}
    </label>
  )
}

export function FilterBar({ filters: f, onChange, projects, multi, myCurrency, onChangeMyCurrency, canSeeFullAmounts }: Props) {
  const toggle = (id: string) =>
    onChange({ projects: f.projects.includes(id) ? f.projects.filter((x) => x !== id) : [...f.projects, id] })
  const chosen = f.projects.length === 0 ? 'All projects' : `${f.projects.length} of ${projects.length}`

  return (
    <div className="flex flex-wrap items-end gap-2 mb-3 no-print">
      <Label text="Period">
        <select className={field} value={f.preset} onChange={(e) => onChange({ preset: e.target.value as Preset })}>
          {PRESETS.map(([value, label]) => (
            <option key={value} value={value}>{label}</option>
          ))}
        </select>
      </Label>
      {f.preset === 'custom' && (
        <>
          <Label text="From">
            <input type="date" className={field} value={f.from} onChange={(e) => onChange({ from: e.target.value })} />
          </Label>
          <Label text="To">
            <input type="date" className={field} value={f.to} onChange={(e) => onChange({ to: e.target.value })} />
          </Label>
        </>
      )}
      <Label text="Compare with">
        <select
          className={field}
          disabled={multi || f.columns !== 'total'}
          value={multi || f.columns !== 'total' ? 'none' : f.compare}
          onChange={(e) => onChange({ compare: e.target.value as Compare })}
        >
          <option value="none">Nothing</option>
          <option value="previous">Previous period</option>
          <option value="year">Same period last year</option>
        </select>
      </Label>
      <Label text="Columns">
        <select className={field} disabled={multi} value={multi ? 'total' : f.columns} onChange={(e) => onChange({ columns: e.target.value as Columns })}>
          <option value="total">Total only</option>
          <option value="month">By month</option>
          <option value="quarter">By quarter</option>
          <option value="year">By year</option>
          <option value="project">By project</option>
        </select>
      </Label>
      <div className="flex flex-col gap-0.5 text-[11px] text-slate-500">
        Projects
        <details className="relative">
          <summary className={`${field} cursor-pointer list-none text-slate-800`}>{chosen}</summary>
          <div className="absolute z-10 mt-1 w-56 max-h-64 overflow-auto bg-white border border-slate-200 rounded-lg shadow p-2 text-sm text-slate-800">
            {projects.map((p) => (
              <label key={p.id} className="flex items-center gap-2 py-0.5">
                <input type="checkbox" checked={f.projects.includes(p.id)} onChange={() => toggle(p.id)} />
                <span className="truncate">{p.name}</span>
                <span className="ml-auto text-xs text-slate-400">{p.base_currency}</span>
              </label>
            ))}
            {f.projects.length > 0 && (
              <button onClick={() => onChange({ projects: [] })} className="mt-1 text-xs text-emerald-700">Show all</button>
            )}
          </div>
        </details>
      </div>
      <Label text="Currency view">
        <select className={field} value={f.view} onChange={(e) => onChange({ view: e.target.value as CurrencyView })}>
          <option value="mine">My currency{myCurrency ? ` (${myCurrency})` : ''}</option>
          <option value="project">Project currency</option>
          <option value="entered">As entered</option>
          <option value="other">Another currency</option>
        </select>
      </Label>
      {f.view === 'mine' && (
        <Label text="My currency">
          <CurrencySelect value={myCurrency} onChange={(code) => code && onChangeMyCurrency(code)} title="My currency" className={`${field} max-w-[9rem]`} />
        </Label>
      )}
      {f.view === 'other' && (
        <Label text="Currency">
          <CurrencySelect value={f.currency} onChange={(currency) => onChange({ currency })} className={`${field} max-w-[9rem]`} />
        </Label>
      )}
      <Label text="Depth">
        <select className={field} value={f.depth ?? ''} onChange={(e) => onChange({ depth: e.target.value ? Number(e.target.value) : null })}>
          <option value="">All levels</option>
          <option value="1">1</option>
          <option value="2">2</option>
          <option value="3">3</option>
        </select>
      </Label>
      <label className="flex items-center gap-1 text-xs text-slate-600 pb-1.5">
        <input type="checkbox" checked={f.showZero} onChange={(e) => onChange({ showZero: e.target.checked })} />
        Show zero rows
      </label>
      {canSeeFullAmounts && (
        <label className="flex items-center gap-1 text-xs text-slate-600 pb-1.5" title="Hide the shadow part, for showing the screen to someone else">
          <input type="checkbox" checked={f.primaryOnly} onChange={(e) => onChange({ primaryOnly: e.target.checked })} />
          Primary amounts only
        </label>
      )}
    </div>
  )
}
