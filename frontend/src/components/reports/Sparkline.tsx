/** A small price line drawn in plain SVG (no chart library), rising in the gain colour, falling in rose. */
export function Sparkline({ points, label, width = 96, height = 28 }: {
  points: { date: string; value: number }[]
  label: string
  width?: number
  height?: number
}) {
  if (points.length < 2) return null
  const values = points.map((p) => p.value)
  const min = Math.min(...values)
  const span = Math.max(...values) - min || 1
  const pad = 2
  const xy = points.map((p, i) => [
    pad + (i / (points.length - 1)) * (width - pad * 2),
    pad + (1 - (p.value - min) / span) * (height - pad * 2),
  ])
  const d = xy.map(([x, y], i) => `${i ? 'L' : 'M'}${x.toFixed(1)},${y.toFixed(1)}`).join(' ')
  const up = values[values.length - 1] >= values[0]
  const [lx, ly] = xy[xy.length - 1]
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={label}
      className={up ? 'text-gain' : 'text-rose-600'}>
      <path d={d} fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" />
      <circle cx={lx} cy={ly} r={2.5} fill="currentColor" />
    </svg>
  )
}
