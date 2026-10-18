/** Today (or `d`) as YYYY-MM-DD in the user's local calendar; toISOString() would use UTC. */
export function localToday(d: Date = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

/** Ledger range header. No end date means unbounded (ruling R8), so it never says "today". */
export function rangeLabel(dateFrom: string, dateTo: string): string {
  if (!dateFrom && !dateTo) return 'All dates'
  return `${dateFrom || 'beginning'} to ${dateTo || 'latest'}`
}
