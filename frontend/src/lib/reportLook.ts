import type { ReportData, ReportRow } from './api'
import type { Preset } from './periods'

/** The period chips shown before the full list of periods. */
export const QUICK: { label: '1M' | '3M' | '6M' | '1Y' | 'All'; preset: Preset }[] = [
  { label: '1M', preset: 'this-month' },
  { label: '3M', preset: 'last-3' },
  { label: '6M', preset: 'last-6' },
  { label: '1Y', preset: 'last-12' },
  { label: 'All', preset: 'all' },
]

/** Group chip colours: the app's chart blue, orange and aqua, then five more distinct hues. */
export const GROUP_PALETTE: { light: string; dark: string }[] = [
  { light: '#257de0', dark: '#4a9af0' },
  { light: '#f47230', dark: '#f78a50' },
  { light: '#00a383', dark: '#1fd1a8' },
  { light: '#8b5cf6', dark: '#a78bfa' },
  { light: '#c9a227', dark: '#e0bb45' },
  { light: '#d6409f', dark: '#ec6cbd' },
  { light: '#b5523b', dark: '#d9775f' },
  { light: '#6b7a8c', dark: '#9aa8b8' },
]

/** Top-level groups (shallowest headings) in report order, each with a palette slot. */
export function groupColors(rows: ReportRow[]): Map<string, number> {
  const heads = rows.filter((r) => r.has_children)
  const out = new Map<string, number>()
  if (!heads.length) return out
  const top = Math.min(...heads.map((r) => r.depth))
  const tops = heads.filter((r) => r.depth === top)
  // a tree under one root (all expenses, say): its children are the groups, headings or not
  const groups = tops.length === 1
    ? rows.filter((r) => r.depth === top + 1 && (r.kind === 'account' || r.kind === 'direct'))
    : tops
  groups.forEach((r, i) => out.set(r.key, i % GROUP_PALETTE.length))
  return out
}

/** Month, quarter or year columns; debit/credit, start/end, projects and totals are not periods. */
export const isPeriod = (kind: string) => kind === 'period'

/** Changes make sense when at least two period columns share a part. */
export function canShowChanges(report: ReportData): boolean {
  const byPart = new Map<string, number>()
  for (const c of report.columns) if (isPeriod(c.kind)) byPart.set(c.part ?? '', (byPart.get(c.part ?? '') ?? 0) + 1)
  return [...byPart.values()].some((n) => n >= 2)
}

/** Signed decimal difference without floating point (4 decimals, trailing zeros trimmed). */
function minus(a: string, b: string): string {
  const units = (v: string) => {
    const neg = v.trim().startsWith('-')
    const [i, f = ''] = v.trim().replace('-', '').split('.')
    const u = BigInt(i + f.padEnd(4, '0').slice(0, 4))
    return neg ? -u : u
  }
  const d = units(a) - units(b)
  const s = (d < 0n ? -d : d).toString().padStart(5, '0')
  const frac = s.slice(-4).replace(/0+$/, '')
  return `${d < 0n ? '-' : ''}${s.slice(0, -4)}${frac ? `.${frac}` : ''}`
}

/** Each period column minus the previous one of the same part; the first of each part has no change. */
export function changesOf(report: ReportData): ReportData {
  const prevOf = new Map<number, number>()
  const lastByPart = new Map<string, number>()
  report.columns.forEach((c, i) => {
    if (!isPeriod(c.kind)) return
    const part = c.part ?? ''
    const prev = lastByPart.get(part)
    if (prev !== undefined) prevOf.set(i, prev)
    lastByPart.set(part, i)
  })
  return {
    ...report,
    rows: report.rows.map((r) => ({
      ...r,
      values: r.values.map((v, i) => {
        // a total or other non-period column has no change of its own
        if (!isPeriod(report.columns[i].kind)) return null
        const p = prevOf.get(i)
        const before = p === undefined ? null : r.values[p]
        return v === null || before === null ? null : minus(v, before)
      }),
      drill: r.drill.map(() => null),
    })),
  }
}

/** Sections where a fall is good news: less owed, less spent. */
const FALL_IS_GOOD = new Set(['liability', 'expense'])

/** Whether a change is good or bad news for the family; null when there is no change. */
export function changeTone(section: string, change: string | null): 'good' | 'bad' | null {
  if (change === null || /^-?0*(\.0*)?$/.test(change.trim())) return null
  const fell = change.trim().startsWith('-')
  return FALL_IS_GOOD.has(section) === fell ? 'good' : 'bad'
}

/** A holding's prices as a trend line, oldest first; none with fewer than three prices. */
export function trendPoints(prices: { as_of: string; price: string }[]): { date: string; value: number }[] | null {
  if (prices.length < 3) return null
  return [...prices].sort((a, b) => a.as_of.localeCompare(b.as_of)).map((p) => ({ date: p.as_of, value: Number(p.price) }))
}
