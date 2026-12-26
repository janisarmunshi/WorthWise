import type { ActivityRow } from './api'

const LABELS: Record<string, string> = {
  'txn.create': 'Entered a transaction',
  'txn.edit': 'Edited a draft',
  'txn.post': 'Posted a draft',
  'txn.void': 'Voided a transaction',
  'txn.correct': 'Corrected a transaction',
  'txn.reverse': 'Reversed a transaction',
  'txn.advance': 'Moved an advance into its month',
  'txn.attachment': 'Attached a receipt',
  'txn.attachment_remove': 'Removed a receipt',
  'vault.create': 'Added a vault secret',
  'vault.reveal': 'Revealed a vault secret',
  'vault.update': 'Changed a vault secret',
  'vault.delete': 'Removed a vault secret',
  'nominee.add': 'Named a nominee',
  'nominee.projects': "Changed a nominee's projects",
  'nominee.notify': 'Told a nominee',
  'nominee.refuse': "Refused a nominee's access",
  'nominee.remove': 'Removed a nominee',
  act_as: 'Support opened this organization',
}

export const actionLabel = (action: string): string => LABELS[action] ?? action

/** A short line about what changed, from the details the log keeps (never a hidden amount). */
export function describe(row: Pick<ActivityRow, 'action' | 'details'>): string {
  const d = row.details ?? {}
  if (row.action.startsWith('vault.')) return typeof d.name === 'string' ? d.name : ''
  if (row.action.startsWith('nominee.')) return [d.email, d.scope].filter((x) => typeof x === 'string' && x).join(' · ')
  const parts: string[] = []
  if (typeof d.date === 'string') parts.push(d.date)
  if (typeof d.line_count === 'number') parts.push(`${d.line_count} lines`)
  if (typeof d.reason === 'string' && d.reason) parts.push(`reason: ${d.reason}`)
  if (d.source === 'import') parts.push('from a statement import')
  return parts.join(' · ')
}

/** Groups rows under the day they happened, newest day first, keeping each day's order. */
export function groupByDay(rows: ActivityRow[]): { day: string; rows: ActivityRow[] }[] {
  const out: { day: string; rows: ActivityRow[] }[] = []
  for (const r of rows) {
    const day = r.at.slice(0, 10)
    const last = out[out.length - 1]
    if (last && last.day === day) last.rows.push(r)
    else out.push({ day, rows: [r] })
  }
  return out
}
