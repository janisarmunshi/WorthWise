import type { Project } from '@/lib/api'
import { PRESETS, type Preset } from '@/lib/periods'
import type { Columns, Compare, CurrencyView, ReportFilters } from '@/lib/reportParams'
import { chooseProjects, projectChoice } from '@/lib/reportParams'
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
  const choice = projectChoice(f)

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
      <Label text="Projects">
        <select className={`${field} max-w-[16rem]`} value={choice} onChange={(e) => onChange(chooseProjects(f, e.target.value))}>
          <option value="side">All projects, side by side</option>
          <option value="combined">All projects combined</option>
          {choice === 'some' && <option value="some">{f.projects.length} projects combined</option>}
          {projects.map((p) => (
            <option key={p.id} value={p.id}>{p.name} ({p.base_currency})</option>
          ))}
        </select>
      </Label>
      <Label text="Columns">
        <select
          className={field}
          disabled={multi}
          value={multi || f.columns === 'project' ? 'total' : f.columns}
          onChange={(e) => onChange({ columns: e.target.value as Columns })}
          title={f.columns === 'project' ? 'Choosing months, quarters or years shows all projects combined' : undefined}
        >
          <option value="total">{f.columns === 'project' ? 'One per project' : 'Total only'}</option>
          <option value="month">By month</option>
          <option value="quarter">By quarter</option>
          <option value="year">By year</option>
        </select>
      </Label>
      <Label text="Currency view">
        <select
          className={field}
          value={f.view}
          onChange={(e) => {
            const view = e.target.value as CurrencyView
            // one total in a currency of your choice: start from your own so the report loads at once
            onChange(view === 'other' && !f.currency ? { view, currency: myCurrency } : { view })
          }}
        >
          <option value="mine">One total in my currency{myCurrency ? ` (${myCurrency})` : ''}</option>
          <option value="other">One total in another currency</option>
          <option value="project">Each project in its own currency</option>
          <option value="entered">As entered</option>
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
      {multi && (
        <p className="basis-full text-xs text-slate-500">
          These projects use different currencies, so this view has no combined total. For one total across all projects,
          choose &ldquo;One total in my currency&rdquo; or &ldquo;One total in another currency&rdquo;. Each currency needs an
          exchange rate to the one you choose (Exchange rates tab).
        </p>
      )}
    </div>
  )
}
