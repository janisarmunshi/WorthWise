import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, Printer } from 'lucide-react'
import { useOrgKey, useSession } from '@/lib/store'
import { wwApi, type DrillRef, type ReportData, type ReportName } from '@/lib/api'
import { DEFAULT_FILTERS, hasNoSingleTotal, reportQuery, type ReportFilters } from '@/lib/reportParams'
import { useReportFilters } from '@/lib/reportStore'
import { CategoryBars, FlowDiagram, IncomeExpenseChart, MonthlyTrend, NetWorthChart } from './Charts'
import { DrillDown } from './DrillDown'
import { ExchangeRates } from './ExchangeRates'
import { Revaluation } from './Revaluation'
import { FilterBar } from './FilterBar'
import { MissingRates } from './MissingRates'
import { ReportTable } from './ReportTable'
import { amount } from './format'
import { canShowChanges, changesOf } from '@/lib/reportLook'

// family reports first; the rest sit after a "For accountants" divider
const VIEWS = [
  { key: 'net-worth', label: 'Net worth', report: 'net-worth', balances: true, family: true },
  { key: 'balance-sheet', label: 'Balance sheet', report: 'balance-sheet', balances: true, family: true },
  { key: 'profit-loss', label: 'Income & expenses', report: 'profit-loss', balances: false, family: true },
  { key: 'spending', label: 'Spending', report: 'analysis', balances: false, family: true },
  { key: 'cash-flow', label: 'Cash flow', report: 'cash-flow-statement', balances: true, family: false },
  { key: 'income', label: 'Income', report: 'analysis', balances: false, family: false },
  { key: 'flow', label: 'Where it went', report: 'profit-loss', balances: false, family: false },
  { key: 'trial-balance', label: 'Trial balance', report: 'trial-balance', balances: true, family: false },
  { key: 'revaluation', label: 'Currency gains', report: null, balances: true, family: false },
  { key: 'rates', label: 'Exchange rates', report: null, balances: false, family: false },
] as const

type ViewKey = (typeof VIEWS)[number]['key']
type GroupBy = 'category' | 'payee' | 'project' | 'month'

interface Drill {
  ref: DrillRef
  title: string
}

export function Reports() {
  const k = useOrgKey()
  const qc = useQueryClient()
  const { orgId, orgRole, productAdmin } = useSession()
  const canSeeBalances = orgRole === 'owner' || orgRole === 'admin' || productAdmin
  const canSetUp = orgRole === 'owner' || orgRole === 'admin'
  const views = VIEWS.filter((v) => !v.balances || canSeeBalances)

  const [chosen, setChosen] = useState<ViewKey>('net-worth')
  const view = views.find((v) => v.key === chosen) ?? views[0]
  const [groupBy, setGroupBy] = useState<GroupBy>('category')
  const [drill, setDrill] = useState<Drill | null>(null)
  const scroll = useRef(0)

  const org = orgId ?? ''
  const stored = useReportFilters((s) => s.byOrg[org])
  const setStored = useReportFilters((s) => s.set)
  const filters: ReportFilters = { ...DEFAULT_FILTERS, ...stored }
  const change = (patch: Partial<ReportFilters>) => setStored(org, patch)

  const projects = useQuery({ queryKey: k('projects', 'all'), queryFn: wwApi.listAllProjects })
  const settings = useQuery({ queryKey: k('settings'), queryFn: wwApi.orgSettings })
  const fiscalStart = settings.data?.fiscal_year_start_month ?? 1
  const myCurrency = settings.data?.report_currency ?? settings.data?.base_currency ?? ''

  const saveMine = useMutation({
    mutationFn: (code: string) => wwApi.setReportCurrency(code),
    onSuccess: () => {
      for (const key of ['settings', 'report', 'accounts']) void qc.invalidateQueries({ queryKey: k(key) })
    },
  })
  const saveFiscal = useMutation({
    mutationFn: (month: number) => wwApi.setFiscalYear(month),
    onSuccess: () => {
      for (const key of ['settings', 'report']) void qc.invalidateQueries({ queryKey: k(key) })
    },
  })

  // forget selected projects that no longer exist
  const known = projects.data
  const selected = known ? filters.projects.filter((id) => known.some((p) => p.id === id)) : filters.projects
  const effective = { ...filters, projects: selected }
  // the balance sheet has its own layout switch: months side by side, or projects side by side
  const layout = filters.balanceLayout ?? 'months'
  const forView: ReportFilters = view.key === 'balance-sheet'
    ? { ...effective, columns: layout === 'project' ? 'project' : 'month' }
    : effective
  const query = reportQuery(forView, known ?? [], new Date(), fiscalStart)
  // spending and income share one endpoint
  const extra =
    view.report === 'analysis' ? { kind: view.key === 'income' ? 'income' : 'expense', group_by: groupBy } : {}
  // the flow diagram is drawn from a one-period, top-level income and expense report
  const flowQuery = view.key === 'flow' ? { ...query, columns: 'total', compare: 'none', depth: 2 } : query
  const params = { ...flowQuery, ...extra }

  const open = (ref: DrillRef, title: string) => {
    scroll.current = window.scrollY
    setDrill({ ref, title })
  }
  const close = () => setDrill(null)
  useEffect(() => {
    if (!drill) window.scrollTo(0, scroll.current)
  }, [drill])

  const openRates = () => {
    setDrill(null)
    setChosen('rates')
  }

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-4 print:border-0 print:p-0">
      <nav aria-label="Reports" className="flex gap-1.5 mb-4 flex-wrap items-center no-print">
        {views.map((v, i) => (
          <span key={v.key} className="contents">
            {!v.family && (i === 0 || views[i - 1].family) && (
              <span className="flex items-center gap-1.5 pl-1 pr-0.5 text-xs text-slate-400">
                <span aria-hidden="true" className="hidden h-5 w-px bg-slate-200 sm:inline-block" />
                For accountants
              </span>
            )}
            <button
              onClick={() => { setChosen(v.key); setDrill(null) }}
              aria-current={view.key === v.key ? 'page' : undefined}
              className={`min-h-[36px] px-3.5 text-sm font-medium rounded-full border sm:min-h-0 sm:py-1.5 ${view.key === v.key ? 'border-emerald-600 bg-emerald-600 text-white' : v.family ? 'border-slate-200 text-slate-700 hover:bg-slate-50' : 'border-transparent text-slate-500 hover:bg-slate-50'}`}
            >
              {v.label}
            </button>
          </span>
        ))}
      </nav>

      {view.key === 'revaluation' ? (
        <Revaluation currency={myCurrency} projectIds={selected} onOpenRates={openRates} />
      ) : view.report === null ? (
        <ExchangeRates />
      ) : (
        <>
          {settings.data && canSetUp && !drill && (
            <div
              className={`mb-3 text-sm flex items-center gap-2 flex-wrap no-print ${settings.data.fiscal_year_start_month === null ? 'bg-sky-50 border border-sky-200 rounded-lg px-3 py-2' : 'text-xs text-slate-500'}`}
            >
              {settings.data.fiscal_year_start_month === null ? 'When does your financial year start?' : 'Financial year starts in'}
              <select
                aria-label="Financial year start month"
                value={settings.data.fiscal_year_start_month ?? ''}
                onChange={(e) => e.target.value && saveFiscal.mutate(Number(e.target.value))}
                className="text-sm border border-slate-300 rounded-lg px-2 py-1 bg-white"
              >
                <option value="" disabled>Choose a month…</option>
                {Array.from({ length: 12 }, (_, i) => (
                  <option key={i} value={i + 1}>{new Date(2000, i, 1).toLocaleString(undefined, { month: 'long' })}</option>
                ))}
              </select>
            </div>
          )}
          {drill ? (
            <DrillDown query={query} drill={drill.ref} title={drill.title} onClose={close} onDrill={open} onOpenRates={openRates} />
          ) : (
            <>
              {view.key === 'balance-sheet' && (
                <div role="radiogroup" aria-label="Balance sheet layout" className="mb-2 inline-flex rounded-full border border-slate-200 p-0.5 text-sm no-print">
                  {([['months', 'Across months'], ['project', 'By project']] as const).map(([value, text]) => (
                    <button key={value} type="button" role="radio" aria-checked={layout === value} onClick={() => change({ balanceLayout: value })}
                      className={`rounded-full px-3 py-1 ${layout === value ? 'bg-slate-800 text-white' : 'text-slate-600'}`}>
                      {text}
                    </button>
                  ))}
                </div>
              )}
              <FilterBar
                filters={forView}
                onChange={(patch) => {
                  // on the balance sheet the Columns control picks the layout, leaving other reports alone
                  if (view.key === 'balance-sheet' && patch.columns) {
                    const { columns, ...rest } = patch
                    change({ ...rest, balanceLayout: columns === 'project' ? 'project' : 'months' })
                  } else change(patch)
                }}
                projects={known ?? []}
                multi={hasNoSingleTotal(effective.view, known ?? [], effective.projects)}
                myCurrency={myCurrency}
                onChangeMyCurrency={(code) => saveMine.mutate(code)}
              />
              {view.report === 'analysis' && (
                <div className="flex items-center gap-2 mb-3 text-sm no-print">
                  <span className="text-slate-500 text-xs">Group by</span>
                  {(['category', 'payee', 'project', 'month'] as const).map((g) => (
                    <button key={g} onClick={() => setGroupBy(g)} className={`px-2 py-0.5 rounded capitalize ${groupBy === g ? 'bg-slate-800 text-white' : 'text-slate-600 hover:bg-slate-100'}`}>
                      {g}
                    </button>
                  ))}
                </div>
              )}
              <Report
                viewKey={view.key}
                label={view.label}
                name={view.report}
                params={params}
                organization={settings.data?.name ?? ''}
                projectNames={(known ?? [])
                  .filter((p) => !selected.length || selected.includes(p.id))
                  .map((p) => p.name)
                  .join(', ')}
                onDrill={open}
                onOpenRates={openRates}
              />
            </>
          )}
        </>
      )}
    </div>
  )
}

interface ReportProps {
  viewKey: ViewKey
  label: string
  name: ReportName
  params: Record<string, unknown>
  organization: string
  projectNames: string
  onDrill: (ref: DrillRef, title: string) => void
  onOpenRates: () => void
}

function Report({ viewKey, label, name, params, organization, projectNames, onDrill, onOpenRates }: ReportProps) {
  const k = useOrgKey()
  const q = useQuery({ queryKey: k('report', name, params), queryFn: () => wwApi.getReport(name, params) })
  const [picked, setPicked] = useState('')
  const [showChanges, setShowChanges] = useState(false)
  const [exportError, setExportError] = useState(false)

  const download = async (format: 'csv' | 'xlsx') => {
    setExportError(false)
    try {
      const url = await wwApi.exportReport(name, params, format)
      const a = document.createElement('a')
      a.href = url
      a.download = `${name}-${String(params.date_to)}.${format}`
      document.body.appendChild(a)
      a.click()
      a.remove()
      URL.revokeObjectURL(url)
    } catch {
      setExportError(true)
    }
  }

  if (q.isLoading) return <p className="text-sm text-slate-500">Loading…</p>
  if (q.isError || !q.data) {
    const detail = (q.error as { response?: { data?: { detail?: unknown } } } | null)?.response?.data?.detail
    return <p className="text-sm text-rose-600">{typeof detail === 'string' ? detail : 'Failed to load the report.'}</p>
  }
  const report = q.data

  // views without a single total chart one column at a time
  const multi = report.columns.length > 0 && !report.currency
  const choices = multi
    ? report.series?.map((s) => ({ key: s.key, label: s.label }))
      ?? report.columns.filter((c) => c.kind === 'currency' || c.kind === 'project').map((c) => ({ key: c.key, label: c.label }))
    : []
  const choice = choices.find((c) => c.key === picked)?.key ?? choices[0]?.key ?? 'total'
  const column = Math.max(0, report.columns.findIndex((c) => c.key === choice))
  const changeable = viewKey !== 'flow' && canShowChanges(report)
  const changes = changeable && showChanges

  return (
    <div>
      <div className="hidden print:block mb-3">
        <h2 className="font-semibold">{organization} — {label}</h2>
        <p className="text-xs">
          {params.date_from ? `${String(params.date_from)} to ` : 'Up to '}{String(params.date_to)}
          {report.currency ? ` · ${report.currency}` : ''}
        </p>
        <p className="text-xs">Projects: {projectNames}</p>
        <p className="text-xs">Generated {new Date().toLocaleString()}</p>
      </div>
      <div className="flex items-center gap-3 mb-2 flex-wrap no-print">
        {report.balanced === true && <span className="text-xs text-gain bg-emerald-50 px-2 py-0.5 rounded">✓ Balanced</span>}
        {report.balanced === false && <span className="text-xs text-rose-700 bg-rose-50 px-2 py-0.5 rounded">⚠ Out of balance</span>}
        {choices.length > 1 && (
          <label className="text-xs text-slate-500 flex items-center gap-1">
            Chart
            <select value={choice} onChange={(e) => setPicked(e.target.value)} className="text-sm border border-slate-300 rounded-lg px-2 py-1 bg-white">
              {choices.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
            </select>
          </label>
        )}
        {changeable && report.complete && (
          <div role="radiogroup" aria-label="Show" className="inline-flex rounded-full border border-slate-200 p-0.5 text-sm">
            {([[false, 'Values'], [true, 'Changes']] as const).map(([on, text]) => (
              <button key={text} type="button" role="radio" aria-checked={changes === on} onClick={() => setShowChanges(on)}
                className={`rounded-full px-3 py-0.5 ${changes === on ? 'bg-slate-800 text-white' : 'text-slate-600'}`}>
                {text}
              </button>
            ))}
          </div>
        )}
        {report.complete && viewKey !== 'flow' && (
          <span className="ml-auto flex gap-3 text-sm text-emerald-700">
            <button onClick={() => void download('csv')} className="flex items-center gap-1"><Download className="h-4 w-4" />CSV</button>
            <button onClick={() => void download('xlsx')} className="flex items-center gap-1"><Download className="h-4 w-4" />Excel</button>
            <button onClick={() => window.print()} className="flex items-center gap-1"><Printer className="h-4 w-4" />Print / PDF</button>
          </span>
        )}
      </div>
      {exportError && <p className="text-xs text-rose-600 mb-2">Export failed. Try again.</p>}
      {!report.complete ? (
        <MissingRates missing={report.missing_rates} onOpenRates={onOpenRates} />
      ) : (
        <Body viewKey={viewKey} report={report} choice={choice} column={column} onDrill={onDrill} changes={changes} />
      )}
    </div>
  )
}

function Body({
  viewKey, report, choice, column, onDrill, changes = false,
}: {
  viewKey: ViewKey
  report: ReportData
  choice: string
  column: number
  onDrill: (ref: DrillRef, title: string) => void
  /** The table shows each period's change from the one before (charts keep the values). */
  changes?: boolean
}) {
  const table = changes ? changesOf(report) : report
  if (viewKey === 'flow') {
    return <FlowDiagram report={report} column={column} onDrill={onDrill} />
  }
  if (viewKey === 'net-worth') {
    const series = report.series?.find((s) => s.key === choice) ?? report.series?.[0]
    const worth = report.rows.find((r) => r.key === 'net_worth')
    const pct = report.rows.find((r) => r.key === 'net_worth_pct')
    const endIndex = report.columns.findIndex((c) => c.key === `${series?.key}:end`)
    const end = worth?.values[endIndex]
    const changeIndex = report.columns.findIndex((c) => c.key === `${series?.key}:change`)
    const delta = worth?.values[changeIndex]
    const percent = pct?.values[changeIndex]
    const owned = Math.max(0, Number(report.rows.find((r) => r.key === 'total:asset')?.values[endIndex] ?? 0))
    const owed = Math.abs(Number(report.rows.find((r) => r.key === 'total:liability')?.values[endIndex] ?? 0))
    const ownedShare = owned + owed > 0 ? (owned / (owned + owed)) * 100 : 100
    return (
      <>
        {series && end !== null && end !== undefined && (
          <section aria-label="Net worth" className="mb-4 rounded-xl border border-slate-200 p-4">
            <p className="text-sm text-slate-500">Net worth at the end of the period</p>
            <p className="mt-1 tabular-nums">
              <span className="mr-1.5 text-base font-medium text-slate-500">{series.currency}</span>
              <span className="text-3xl font-semibold">{amount(end, series.currency)}</span>
            </p>
            {delta !== null && delta !== undefined && (
              <p className={`mt-1 text-sm font-medium ${Number(delta) >= 0 ? 'text-gain' : 'text-rose-600'}`}>
                {Number(delta) >= 0 ? '▲' : '▼'} {amount(delta.replace(/^-/, ''), series.currency)}
                {percent !== null && percent !== undefined && ` (${Number(percent).toFixed(1)}%)`}
                <span className="font-normal text-slate-500"> over the period</span>
              </p>
            )}
            {owned + owed > 0 && (
              <div className="mt-3">
                <div className="flex h-2.5 gap-0.5 overflow-hidden rounded-full" role="img"
                  aria-label={`Owned ${amount(owned.toFixed(2), series.currency)}, owed ${amount(owed.toFixed(2), series.currency)}`}>
                  <span className="rounded-l-full bg-emerald-600" style={{ width: `${ownedShare}%` }} />
                  {owed > 0 && <span className="flex-1 rounded-r-full bg-rose-500" />}
                </div>
                <div className="mt-1.5 flex justify-between text-xs text-slate-500 tabular-nums">
                  <span>Owned {amount(owned.toFixed(2), series.currency)}</span>
                  <span>Owed {amount(owed.toFixed(2), series.currency)}</span>
                </div>
              </div>
            )}
          </section>
        )}
        {series && (
          <NetWorthChart
            series={series}
            currency={series.currency}
            assets={report.rows.find((r) => r.key === 'total:asset')?.drill[endIndex]}
            liabilities={report.rows.find((r) => r.key === 'total:liability')?.drill[endIndex]}
            onDrill={onDrill}
          />
        )}
        <ReportTable report={table} onDrill={onDrill} changes={changes} hide={(r) => r.key === 'net_worth_pct'} />
      </>
    )
  }
  return (
    <>
      {viewKey === 'profit-loss' && <IncomeExpenseChart report={report} onDrill={onDrill} />}
      {(viewKey === 'spending' || viewKey === 'income') && (
        <>
          <CategoryBars report={report} column={column} onDrill={onDrill} />
          <MonthlyTrend report={report} column={column} onDrill={onDrill} />
        </>
      )}
      <ReportTable report={table} onDrill={onDrill} changes={changes} collapsible={viewKey === 'spending' || viewKey === 'income'} />
      {(viewKey === 'spending' || viewKey === 'income') && report.shares && Object.keys(report.shares).length > 0 && (
        <p className="text-xs text-slate-500 mt-2">
          Largest shares:{' '}
          {report.rows
            .filter((r) => report.shares![r.key] !== undefined && !r.has_children)
            .sort((a, b) => Number(report.shares![b.key]) - Number(report.shares![a.key]))
            .slice(0, 5)
            .map((r) => `${r.label} ${Number(report.shares![r.key]).toFixed(1)}%`)
            .join(' · ')}
        </p>
      )}
    </>
  )
}
