import type { FormState } from './txnForm'
import { templateLines, toUnits } from './txnForm'
import type { RecurringKind, RecurringPayload } from './api'

export type Frequency = 'daily' | 'weekly' | 'monthly' | 'yearly'
export type EndKind = 'never' | 'on' | 'after'

export interface Schedule {
  name: string
  frequency: Frequency
  interval: string
  start: string
  endKind: EndKind
  endDate: string
  count: string
  mode: 'post' | 'draft'
  kind: RecurringKind
  /** a subscription's "Assigned to" (user id), '' for nobody */
  assigneeId: string
}

export const FREQUENCIES: { value: Frequency; one: string; many: string }[] = [
  { value: 'daily', one: 'day', many: 'days' },
  { value: 'weekly', one: 'week', many: 'weeks' },
  { value: 'monthly', one: 'month', many: 'months' },
  { value: 'yearly', one: 'year', many: 'years' },
]

const unit = (f: Frequency, n: number) => FREQUENCIES.find((x) => x.value === f)?.[n === 1 ? 'one' : 'many'] ?? f

/** "Every month", "Every 3 months", "Every 2 weeks". */
export function scheduleSummary(frequency: Frequency, interval: number): string {
  return interval === 1 ? `Every ${unit(frequency, 1)}` : `Every ${interval} ${unit(frequency, interval)}`
}

export const defaultSchedule = (name: string, start: string): Schedule => ({
  name, frequency: 'monthly', interval: '1', start, endKind: 'never', endDate: '', count: '', mode: 'post', kind: 'general', assigneeId: '',
})

/** Why the schedule cannot be saved yet, in the order the panel is filled; null when it can. */
export function scheduleProblem(s: Schedule, form: Pick<FormState, 'lines' | 'currency' | 'project_id'>): string | null {
  if (!s.name.trim()) return 'Give the recurring entry a name, for example "Monthly rent".'
  if (!form.project_id) return 'Choose a project.'
  if (!form.currency) return 'Choose a currency.'
  const lines = form.lines.filter((l) => l.account_id)
  if (lines.length < 2) return 'Pick at least two accounts.'
  if (!/^[1-9]\d{0,2}$/.test(s.interval.trim())) return 'Repeat every: enter a whole number such as 1 or 3.'
  if (!s.start) return 'Choose the date of the first entry.'
  if (s.endKind === 'on') {
    if (!s.endDate) return 'Choose the end date.'
    if (s.endDate < s.start) return 'The end date is before the first entry.'
  }
  if (s.endKind === 'after' && !/^[1-9]\d{0,3}$/.test(s.count.trim())) return 'Enter how many entries to make, such as 12.'
  if (s.mode === 'post') {
    const filled = lines.every((l) => toUnits(l.primary) > 0n)
    if (!filled) return 'Posting automatically needs an amount on every line. Choose "draft for review" if the amount changes.'
    const dr = lines.filter((l) => l.direction === 'debit').reduce((a, l) => a + toUnits(l.primary), 0n)
    const cr = lines.filter((l) => l.direction === 'credit').reduce((a, l) => a + toUnits(l.primary), 0n)
    if (dr !== cr) return 'Debits and credits must be equal.'
  }
  return null
}

export function recurringBody(s: Schedule, f: FormState): RecurringPayload {
  const lines = templateLines(f.lines)
  return {
    name: s.name.trim(),
    project_id: f.project_id,
    currency: f.currency,
    description: f.description.trim() || null,
    notes: f.notes.trim() || null,
    payee_id: f.payee_id || null,
    lines: s.mode === 'draft' ? lines.map((l) => ({ ...l, amount: l.amount && toUnits(l.amount) > 0n ? l.amount : null })) : lines,
    mode: s.mode,
    kind: s.kind,
    assignee_id: s.kind === 'subscription' && s.assigneeId ? s.assigneeId : null,
    frequency: s.frequency,
    interval: Number(s.interval),
    start_date: s.start,
    end_date: s.endKind === 'on' ? s.endDate : null,
    max_count: s.endKind === 'after' ? Number(s.count) : null,
  }
}

/** How many entries dated up to today would be made at once (a start date in the past). */
export function backfillCount(start: string, frequency: Frequency, interval: number, today: string, limit = 400): number {
  if (!start || start > today) return 0
  let n = 0
  for (let i = 0; i < limit; i++) {
    if (occurrence(start, frequency, interval, i) > today) return n
    n++
  }
  return n
}

function parts(d: string): [number, number, number] {
  const [y, m, day] = d.split('-').map(Number)
  return [y, m, day]
}
const pad = (n: number) => String(n).padStart(2, '0')

/** The index-th date of a schedule; a monthly entry on the 31st returns to the 31st after a short month. */
export function occurrence(start: string, frequency: Frequency, interval: number, index: number): string {
  const [y, m, d] = parts(start)
  if (frequency === 'daily' || frequency === 'weekly') {
    const days = interval * index * (frequency === 'weekly' ? 7 : 1)
    const t = new Date(Date.UTC(y, m - 1, d + days))
    return `${t.getUTCFullYear()}-${pad(t.getUTCMonth() + 1)}-${pad(t.getUTCDate())}`
  }
  const months = (frequency === 'yearly' ? 12 : 1) * interval * index
  const total = m - 1 + months
  const year = y + Math.floor(total / 12)
  const month = (total % 12) + 1
  const last = new Date(Date.UTC(year, month, 0)).getUTCDate()
  return `${year}-${pad(month)}-${pad(Math.min(d, last))}`
}
