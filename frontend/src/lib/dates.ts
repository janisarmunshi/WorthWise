/** Today (or `d`) as YYYY-MM-DD in the user's local calendar; toISOString() would use UTC. */
export function localToday(d: Date = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}
