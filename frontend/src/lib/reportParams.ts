import { localToday } from './dates'
import { periodRange, type Preset } from './periods'

export type CurrencyView = 'entered' | 'project' | 'mine' | 'other'
export type Compare = 'none' | 'previous' | 'year'
export type Columns = 'total' | 'month' | 'quarter' | 'year' | 'project'

export interface ReportFilters {
  preset: Preset
  /** Used when the preset is "custom". */
  from: string
  to: string
  compare: Compare
  columns: Columns
  /** Empty = every project. */
  projects: string[]
  view: CurrencyView
  currency: string
  depth: number | null
  showZero: boolean
  /** Balance sheet only: months side by side (default) or projects side by side. */
  balanceLayout?: 'months' | 'project'
}

export const DEFAULT_FILTERS: ReportFilters = {
  preset: 'this-fy',
  from: '',
  to: '',
  compare: 'none',
  // every project side by side, with the combined total last
  columns: 'project',
  projects: [],
  view: 'mine',
  currency: '',
  depth: null,
  showZero: false,
}

/** What the Show control offers: every project side by side, all combined, or one project. */
export type ProjectChoice = 'side' | 'combined' | 'some' | string

export function projectChoice(f: Pick<ReportFilters, 'projects' | 'columns'>): ProjectChoice {
  if (f.projects.length === 1) return f.projects[0]
  if (f.projects.length > 1) return 'some'
  return f.columns === 'project' ? 'side' : 'combined'
}

/** The filter change for a Show choice. One project or the combined view drops project columns. */
export function chooseProjects(f: Pick<ReportFilters, 'columns'>, choice: ProjectChoice): Partial<ReportFilters> {
  if (choice === 'side') return { projects: [], columns: 'project' }
  const columns = f.columns === 'project' ? 'total' : f.columns
  if (choice === 'combined' || choice === 'some') return { projects: [], columns }
  return { projects: [choice], columns }
}

interface ProjectLike {
  id: string
  base_currency?: string | null
}

/** True when the view shows one column per currency or per project, with no total across them. */
export function hasNoSingleTotal(view: CurrencyView, projects: ProjectLike[], selected: string[]): boolean {
  if (view === 'entered') return true
  if (view !== 'project') return false
  const chosen = selected.length ? projects.filter((p) => selected.includes(p.id)) : projects
  return new Set(chosen.map((p) => p.base_currency)).size > 1
}

export interface ReportQuery {
  date_from?: string
  date_to: string
  currency_view: CurrencyView
  currency?: string
  project_ids?: string[]
  compare: Compare
  columns: Columns
  depth?: number
  show_zero?: boolean
}

export function reportQuery(
  f: ReportFilters,
  projects: ProjectLike[],
  today: Date,
  fiscalStartMonth: number,
): ReportQuery {
  const range =
    f.preset === 'custom'
      ? { from: f.from || null, to: f.to || localToday(today) }
      : periodRange(f.preset, today, fiscalStartMonth)
  const multi = hasNoSingleTotal(f.view, projects, f.projects)
  const columns = multi ? 'total' : f.columns
  const q: ReportQuery = {
    date_to: range.to,
    // another currency with none chosen yet reads in the member's own currency
    currency_view: f.view === 'other' && !f.currency ? 'mine' : f.view,
    columns,
    // comparison and split columns can't be shown together
    compare: multi || columns !== 'total' ? 'none' : f.compare,
  }
  if (range.from) q.date_from = range.from
  if (f.view === 'other' && f.currency) q.currency = f.currency
  if (f.projects.length) q.project_ids = f.projects
  if (f.depth) q.depth = f.depth
  if (f.showZero) q.show_zero = true
  return q
}
