import {
  Bar, BarChart, CartesianGrid, Cell, ComposedChart, Legend, Line, LineChart, ResponsiveContainer, Sankey, Tooltip, XAxis, YAxis,
} from 'recharts'
import type { DrillRef, ReportData, ReportRow } from '@/lib/api'
import { balanceFlow, type FlowItem } from '@/lib/flow'
import { amount } from './format'
import { useIsDark } from '@/lib/theme'
import { GROUP_PALETTE, groupColors } from '@/lib/reportLook'
import { useTokens } from '@/components/dashboard/ui'

// First three slots of the data-viz reference palette: distinct for every colour-vision type.
// Every chart also has a legend or labelled axis, and its figures are in a table beside it.
const BLUE = '#257de0'
const ORANGE = '#f47230'
const AQUA = '#00b894'

/** Legend names in the text colour, not the series colour: the swatch beside them carries the series. */
const legendText = (value: string) => <span className="text-slate-700">{value}</span>

/** Chart colours that are not part of the palette: grid, axis text, labels and the hover card. */
function useChartColors() {
  const dark = useIsDark()
  return {
    grid: dark ? '#334155' : '#e2e8f0',
    axis: { fontSize: 12, fill: dark ? '#94a3b8' : '#526075' },
    label: dark ? '#e2e8f0' : '#334155',
    link: dark ? '#64748b' : '#94a3b8',
    tooltip: {
      contentStyle: { background: dark ? '#0f172a' : '#ffffff', border: `1px solid ${dark ? '#334155' : '#e2e8f0'}`, borderRadius: 8 },
      labelStyle: { color: dark ? '#e2e8f0' : '#334155' },
      itemStyle: { color: dark ? '#cbd5e1' : '#475569' },
    },
  }
}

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

interface NetWorthChartProps {
  series: NonNullable<ReportData['series']>[number]
  currency: string | null
  /** The table row of that side's total, whose drill link names the filters to use. */
  assets?: DrillRef | null
  liabilities?: DrillRef | null
  onDrill: (ref: DrillRef, title: string) => void
}

export function NetWorthChart({ series, currency, assets, liabilities, onDrill }: NetWorthChartProps) {
  const c = useChartColors()
  const point = (ref: DrillRef | null | undefined, name: string) => ({
    r: 5,
    cursor: ref ? 'pointer' : undefined,
    onClick: (_: unknown, item: { payload?: { date: string } }) => {
      if (ref && item.payload) onDrill({ ...ref, date_to: item.payload.date }, `${name} on ${item.payload.date}`)
    },
  })
  const data = series.points.map((p) => ({
    date: p.date, assets: Number(p.assets), liabilities: Number(p.liabilities), netWorth: Number(p.net_worth),
  }))
  return (
    <Frame title={`Net worth over time${currency ? ` (${currency})` : ''}`}>
      <LineChart data={data} margin={{ left: 8, right: 8, top: 8 }}>
        <CartesianGrid stroke={c.grid} vertical={false} />
        <XAxis dataKey="date" tick={c.axis} minTickGap={32} />
        <YAxis tick={c.axis} tickFormatter={tick} width={56} />
        <Tooltip formatter={tip(currency)} {...c.tooltip} />
        <Legend wrapperStyle={{ fontSize: 12 }} formatter={legendText} />
        <Line name="Assets" dataKey="assets" stroke={BLUE} strokeWidth={2} dot={false} activeDot={point(assets, 'Assets') as never} />
        <Line name="Liabilities" dataKey="liabilities" stroke={ORANGE} strokeWidth={2} strokeDasharray="6 3" dot={false} activeDot={point(liabilities, 'Liabilities') as never} />
        <Line name="Net worth" dataKey="netWorth" stroke={AQUA} strokeWidth={2} dot={false} />
      </LineChart>
    </Frame>
  )
}

/** Portfolio value month by month, against what was put in and a fixed-rate benchmark. */
export function PerformanceChart({ points, currency, rate }: { points: { on: string; value: string; cost: string; benchmark: string }[]; currency: string; rate: string }) {
  const c = useChartColors()
  const data = points.map((p) => ({ date: p.on, value: Number(p.value), cost: Number(p.cost), benchmark: Number(p.benchmark) }))
  return (
    <Frame title={`Value over time (${currency})`} height={240}>
      <LineChart data={data} margin={{ left: 8, right: 8, top: 8 }}>
        <CartesianGrid stroke={c.grid} vertical={false} />
        <XAxis dataKey="date" tick={c.axis} minTickGap={32} />
        <YAxis tick={c.axis} tickFormatter={tick} width={56} />
        <Tooltip formatter={tip(currency)} {...c.tooltip} />
        <Legend wrapperStyle={{ fontSize: 12 }} formatter={legendText} />
        <Line name="Value" dataKey="value" stroke={BLUE} strokeWidth={2} dot={false} />
        <Line name="Cost of what you hold" dataKey="cost" stroke={c.link} strokeWidth={2} dot={false} />
        <Line name={`At ${rate}% a year`} dataKey="benchmark" stroke={ORANGE} strokeWidth={2} strokeDasharray="6 3" dot={false} />
      </LineChart>
    </Frame>
  )
}

const rowOf = (report: ReportData, key: string) => report.rows.find((r) => r.key === key)

/** Income against expenses per month, with the net as a line (income and expenses by month). */
export function IncomeExpenseChart({ report, onDrill }: { report: ReportData; onDrill: (ref: DrillRef, title: string) => void }) {
  const c = useChartColors()
  const t = useTokens({ inn: 'gain', out: 'rose-500', kept: 'slate-600' })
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
        <CartesianGrid stroke={c.grid} vertical={false} />
        <XAxis dataKey="month" tick={c.axis} />
        <YAxis tick={c.axis} tickFormatter={tick} width={56} />
        <Tooltip formatter={tip(report.currency)} {...c.tooltip} />
        <Legend wrapperStyle={{ fontSize: 12 }} formatter={legendText} />
        <Bar name="Money in" dataKey="income" fill={t.inn} radius={[4, 4, 0, 0]} cursor="pointer" onClick={drill(income, 'Income') as never} />
        <Bar name="Money out" dataKey="expense" fill={t.out} radius={[4, 4, 0, 0]} cursor="pointer" onClick={drill(expense, 'Expenses') as never} />
        <Line name="Kept" dataKey="net" stroke={t.kept} strokeWidth={2} dot={{ r: 4 }} />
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
  const c = useChartColors()
  const dark = useIsDark()
  const currency = report.columns[column]?.currency ?? report.currency
  // top level of the breakdown only: a category tree starts under its single root
  const accounts = report.rows.filter((r) => r.kind === 'account' || r.kind === 'direct')
  const minDepth = Math.min(...accounts.map((r) => r.depth), Infinity)
  const roots = accounts.filter((r) => r.depth === minDepth)
  const shown = roots.length === 1 && roots[0].has_children ? accounts.filter((r) => r.depth === minDepth + 1) : roots
  const slots = groupColors(report.rows)
  const data = shown
    // never name a data key "ref": Recharts spreads data onto the SVG element, where it means a React ref
    // the same colour as the category's chip in the table below
    .map((r, i) => ({ label: r.label, value: Number(r.values[column]), link: r.drill[column], fill: GROUP_PALETTE[slots.get(r.key) ?? i % GROUP_PALETTE.length][dark ? 'dark' : 'light'] }))
    .filter((d) => d.value !== 0)
    .sort((a, b) => b.value - a.value)
  if (!data.length) return null
  return (
    <Frame title={`Largest first${currency ? ` (${currency})` : ''}`} height={Math.max(120, data.length * 28 + 40)}>
      <BarChart data={data} layout="vertical" margin={{ left: 8, right: 16 }}>
        <CartesianGrid stroke={c.grid} horizontal={false} />
        <XAxis type="number" tick={c.axis} tickFormatter={tick} />
        <YAxis type="category" dataKey="label" tick={c.axis} width={140} />
        <Tooltip formatter={tip(currency)} {...c.tooltip} />
        <Bar
          name="Amount" dataKey="value" fill={BLUE} radius={[0, 4, 4, 0]} cursor="pointer"
          onClick={((item: { payload?: { link: DrillRef | null; label: string } }) => {
            if (item.payload?.link) onDrill(item.payload.link, item.payload.label)
          }) as never}
        >
          {data.map((d) => <Cell key={d.label} fill={d.fill} />)}
        </Bar>
      </BarChart>
    </Frame>
  )
}

export function MonthlyTrend({
  report, column, onDrill,
}: {
  report: ReportData
  column: number
  onDrill: (ref: DrillRef, title: string) => void
}) {
  const c = useChartColors()
  const col = report.columns[column]
  const key = col?.key ?? 'total'
  const monthly = report.monthly ?? []
  // a single-period report keys its trend "total"
  const data = monthly.filter((m) => m.column === (monthly.some((x) => x.column === key) ? key : 'total'))
    .map((m) => ({ month: m.month, value: Number(m.amount) }))
  const currency = col?.currency ?? report.currency
  if (data.length < 2) return null
  // the total row's link, narrowed to the clicked month
  const total = report.rows.find((r) => r.key.startsWith('total:'))?.drill[column]
  const open = (item: { payload?: { month: string } }) => {
    const month = item.payload?.month
    if (!total || !month) return
    const [y, m] = month.split('-').map(Number)
    const first = `${month}-01`
    const last = `${month}-${String(new Date(y, m, 0).getDate()).padStart(2, '0')}`
    onDrill(
      {
        ...total,
        date_from: total.date_from && total.date_from > first ? total.date_from : first,
        date_to: total.date_to < last ? total.date_to : last,
      },
      `Total — ${month}`,
    )
  }
  return (
    <Frame title={`By month${currency ? ` (${currency})` : ''}`} height={200}>
      <BarChart data={data} margin={{ left: 8, right: 8 }}>
        <CartesianGrid stroke={c.grid} vertical={false} />
        <XAxis dataKey="month" tick={c.axis} minTickGap={16} />
        <YAxis tick={c.axis} tickFormatter={tick} width={56} />
        <Tooltip formatter={tip(currency)} {...c.tooltip} />
        <Bar name="Amount" dataKey="value" fill={BLUE} radius={[4, 4, 0, 0]} cursor="pointer" onClick={open as never} />
      </BarChart>
    </Frame>
  )
}

type FlowSide = FlowItem<DrillRef>

/** The top level under a section's single root account, for the flow diagram. */
function flowSide(report: ReportData, section: string, column: number): FlowSide[] {
  const rows = report.rows.filter((r) => r.section === section && (r.kind === 'account' || r.kind === 'direct'))
  const roots = rows.filter((r) => r.depth === 1)
  const chosen = roots.length === 1 && rows.some((r) => r.depth === 2) ? rows.filter((r) => r.depth === 2) : roots
  return chosen.map((r) => ({ label: r.label, value: Number(r.values[column]), ref: r.drill[column] }))
}

/** Income sources into total income, out to spending categories and what was saved. */
export function FlowDiagram({
  report, column, onDrill,
}: {
  report: ReportData
  column: number
  onDrill: (ref: DrillRef, title: string) => void
}) {
  const c = useChartColors()
  const currency = report.columns[column]?.currency ?? report.currency
  const { sources, targets } = balanceFlow(flowSide(report, 'income', column), flowSide(report, 'expense', column))
  if (!sources.length || !targets.length) {
    return <p className="text-sm text-slate-500">No income or spending in this period.</p>
  }
  const through = sources.reduce((t, x) => t + x.value, 0)

  const hub = sources.length
  const nodes = [...sources, { label: 'Money in', value: through, ref: null }, ...targets]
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
        <text x={right ? x - 6 : x + width + 6} y={y + height / 2} textAnchor={right ? 'end' : 'start'} dominantBaseline="middle" fontSize={11} fill={c.label}>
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
        link={{ stroke: c.link, strokeOpacity: 0.35 }}
      >
        <Tooltip formatter={tip(currency)} {...c.tooltip} />
      </Sankey>
    </Frame>
  )
}
