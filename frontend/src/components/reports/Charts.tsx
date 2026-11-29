import {
  Bar, BarChart, CartesianGrid, ComposedChart, Legend, Line, LineChart, ResponsiveContainer, Sankey, Tooltip, XAxis, YAxis,
} from 'recharts'
import type { DrillRef, ReportData, ReportRow } from '@/lib/api'
import { amount } from './format'

// First three slots of the data-viz reference palette: distinct for every colour-vision type.
// Every chart also has a legend or labelled axis, and its figures are in a table beside it.
const BLUE = '#257de0'
const ORANGE = '#f47230'
const AQUA = '#00b894'
const GRID = '#e2e8f0'
const AXIS = { fontSize: 11, fill: '#64748b' }

const compact = new Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 1 })
const tick = (v: number) => compact.format(v)
const tip = (currency: string | null) => (value: unknown) => amount(Number(value).toFixed(4), currency)

function Frame({ title, height = 260, children }: { title: string; height?: number; children: React.ReactElement }) {
  return (
    <figure className="mb-4">
      <figcaption className="text-xs text-slate-500 mb-1">{title}</figcaption>
      <ResponsiveContainer width="100%" height={height}>{children}</ResponsiveContainer>
    </figure>
  )
}

export function NetWorthChart({ series, currency }: { series: NonNullable<ReportData['series']>[number]; currency: string | null }) {
  const data = series.points.map((p) => ({
    date: p.date, assets: Number(p.assets), liabilities: Number(p.liabilities), netWorth: Number(p.net_worth),
  }))
  return (
    <Frame title={`Net worth over time${currency ? ` (${currency})` : ''}`}>
      <LineChart data={data} margin={{ left: 8, right: 8, top: 8 }}>
        <CartesianGrid stroke={GRID} vertical={false} />
        <XAxis dataKey="date" tick={AXIS} minTickGap={32} />
        <YAxis tick={AXIS} tickFormatter={tick} width={56} />
        <Tooltip formatter={tip(currency)} />
        <Legend wrapperStyle={{ fontSize: 12 }} />
        <Line name="Assets" dataKey="assets" stroke={BLUE} strokeWidth={2} dot={false} />
        <Line name="Liabilities" dataKey="liabilities" stroke={ORANGE} strokeWidth={2} strokeDasharray="6 3" dot={false} />
        <Line name="Net worth" dataKey="netWorth" stroke={AQUA} strokeWidth={2} dot={false} />
      </LineChart>
    </Frame>
  )
}

const rowOf = (report: ReportData, key: string) => report.rows.find((r) => r.key === key)

/** Income against expenses per month, with the net as a line (income and expenses by month). */
export function IncomeExpenseChart({ report, onDrill }: { report: ReportData; onDrill: (ref: DrillRef, title: string) => void }) {
  const income = rowOf(report, 'total:income')
  const expense = rowOf(report, 'total:expense')
  const net = rowOf(report, 'net')
  const columns = report.columns.map((c, i) => ({ c, i })).filter(({ c }) => c.kind === 'period')
  if (!income || !expense || !net || columns.length < 2) return null
  const data = columns.map(({ c, i }) => ({
    month: c.label, i, income: Number(income.values[i]), expense: Number(expense.values[i]), net: Number(net.values[i]),
  }))
  const drill = (row: ReportRow, name: string) => (item: { payload?: { i: number; month: string } }) => {
    const i = item.payload?.i
    const ref = i === undefined ? null : row.drill[i]
    if (ref) onDrill(ref, `${name} — ${item.payload!.month}`)
  }
  return (
    <Frame title={`Income and expenses${report.currency ? ` (${report.currency})` : ''}`}>
      <ComposedChart data={data} margin={{ left: 8, right: 8, top: 8 }}>
        <CartesianGrid stroke={GRID} vertical={false} />
        <XAxis dataKey="month" tick={AXIS} />
        <YAxis tick={AXIS} tickFormatter={tick} width={56} />
        <Tooltip formatter={tip(report.currency)} />
        <Legend wrapperStyle={{ fontSize: 12 }} />
        <Bar name="Income" dataKey="income" fill={BLUE} radius={[4, 4, 0, 0]} cursor="pointer" onClick={drill(income, 'Income') as never} />
        <Bar name="Expenses" dataKey="expense" fill={ORANGE} radius={[4, 4, 0, 0]} cursor="pointer" onClick={drill(expense, 'Expenses') as never} />
        <Line name="Net" dataKey="net" stroke={AQUA} strokeWidth={2} />
      </ComposedChart>
    </Frame>
  )
}

/** The rows of an analysis as bars, largest first. */
export function CategoryBars({
  report, column, onDrill,
}: {
  report: ReportData
  column: number
  onDrill: (ref: DrillRef, title: string) => void
}) {
  const currency = report.columns[column]?.currency ?? report.currency
  // top level of the breakdown only: a category tree starts under its single root
  const accounts = report.rows.filter((r) => r.kind === 'account' || r.kind === 'direct')
  const minDepth = Math.min(...accounts.map((r) => r.depth), Infinity)
  const roots = accounts.filter((r) => r.depth === minDepth)
  const shown = roots.length === 1 && roots[0].has_children ? accounts.filter((r) => r.depth === minDepth + 1) : roots
  const data = shown
    .map((r) => ({ label: r.label, value: Number(r.values[column]), ref: r.drill[column] }))
    .filter((d) => d.value !== 0)
    .sort((a, b) => b.value - a.value)
  if (!data.length) return null
  return (
    <Frame title={`Largest first${currency ? ` (${currency})` : ''}`} height={Math.max(120, data.length * 28 + 40)}>
      <BarChart data={data} layout="vertical" margin={{ left: 8, right: 16 }}>
        <CartesianGrid stroke={GRID} horizontal={false} />
        <XAxis type="number" tick={AXIS} tickFormatter={tick} />
        <YAxis type="category" dataKey="label" tick={AXIS} width={140} />
        <Tooltip formatter={tip(currency)} />
        <Bar
          name="Amount" dataKey="value" fill={BLUE} radius={[0, 4, 4, 0]} cursor="pointer"
          onClick={((item: { payload?: { ref: DrillRef | null; label: string } }) => {
            if (item.payload?.ref) onDrill(item.payload.ref, item.payload.label)
          }) as never}
        />
      </BarChart>
    </Frame>
  )
}

export function MonthlyTrend({ report, column }: { report: ReportData; column: number }) {
  const col = report.columns[column]
  const key = col?.key ?? 'total'
  const monthly = report.monthly ?? []
  // a single-period report keys its trend "total"
  const data = monthly.filter((m) => m.column === (monthly.some((x) => x.column === key) ? key : 'total'))
    .map((m) => ({ month: m.month, value: Number(m.amount) }))
  const currency = col?.currency ?? report.currency
  if (data.length < 2) return null
  return (
    <Frame title={`By month${currency ? ` (${currency})` : ''}`} height={200}>
      <BarChart data={data} margin={{ left: 8, right: 8 }}>
        <CartesianGrid stroke={GRID} vertical={false} />
        <XAxis dataKey="month" tick={AXIS} minTickGap={16} />
        <YAxis tick={AXIS} tickFormatter={tick} width={56} />
        <Tooltip formatter={tip(currency)} />
        <Bar name="Amount" dataKey="value" fill={BLUE} radius={[4, 4, 0, 0]} />
      </BarChart>
    </Frame>
  )
}

interface FlowSide {
  label: string
  value: number
  ref: DrillRef | null
}

/** The top level under a section's single root account, for the flow diagram. */
function flowSide(report: ReportData, section: string, column: number): FlowSide[] {
  const rows = report.rows.filter((r) => r.section === section && (r.kind === 'account' || r.kind === 'direct'))
  const roots = rows.filter((r) => r.depth === 1)
  const chosen = roots.length === 1 && rows.some((r) => r.depth === 2) ? rows.filter((r) => r.depth === 2) : roots
  return chosen
    .map((r) => ({ label: r.label, value: Number(r.values[column]), ref: r.drill[column] }))
    .filter((s) => s.value > 0)
}

/** Income sources into total income, out to spending categories and what was saved. */
export function FlowDiagram({
  report, column, onDrill,
}: {
  report: ReportData
  column: number
  onDrill: (ref: DrillRef, title: string) => void
}) {
  const currency = report.columns[column]?.currency ?? report.currency
  const sources = flowSide(report, 'income', column)
  const targets = flowSide(report, 'expense', column)
  const sum = (s: FlowSide[]) => s.reduce((t, x) => t + x.value, 0)
  const income = sum(sources)
  const spent = sum(targets)
  if (!income && !spent) return <p className="text-sm text-slate-500">No income or spending in this period.</p>
  if (spent > income) sources.push({ label: 'From savings', value: spent - income, ref: null })
  if (income > spent) targets.push({ label: 'Saved', value: income - spent, ref: null })

  const hub = sources.length
  const nodes = [...sources, { label: 'Income', value: Math.max(income, spent), ref: null }, ...targets]
  const links = [
    ...sources.map((s, i) => ({ source: i, target: hub, value: s.value })),
    ...targets.map((t, i) => ({ source: hub, target: hub + 1 + i, value: t.value })),
  ]

  const Node = ({ x, y, width, height, index }: { x: number; y: number; width: number; height: number; index: number }) => {
    const node = nodes[index]
    const right = index > hub
    return (
      <g cursor={node.ref ? 'pointer' : undefined} onClick={() => node.ref && onDrill(node.ref, node.label)}>
        <rect x={x} y={y} width={width} height={height} rx={2} fill={index < hub ? BLUE : index === hub ? AQUA : ORANGE} />
        <text x={right ? x - 6 : x + width + 6} y={y + height / 2} textAnchor={right ? 'end' : 'start'} dominantBaseline="middle" fontSize={11} fill="#334155">
          {node.label} · {amount(node.value.toFixed(4), currency)}
        </text>
      </g>
    )
  }

  return (
    <Frame title={`Where the money went${currency ? ` (${currency})` : ''}`} height={Math.max(260, Math.max(sources.length, targets.length) * 44)}>
      <Sankey
        data={{ nodes: nodes.map((n) => ({ name: n.label })), links }}
        node={Node as never}
        nodePadding={18}
        margin={{ top: 8, bottom: 8, left: 8, right: 8 }}
        link={{ stroke: '#94a3b8', strokeOpacity: 0.35 }}
      >
        <Tooltip formatter={tip(currency)} />
      </Sankey>
    </Frame>
  )
}
