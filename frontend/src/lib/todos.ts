/** To-dos: the date phrases quick add understands, due labels, ordering and the wording shared by the screens. */
import type { Todo, TodoFolder } from '@/lib/api'

export interface QuickAdd {
  title: string
  due_on: string | null
  due_is_month: boolean
  matched: string | null
}

const MONTHS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec']
const SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const MON = '(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)'
const LEAD = '(?:(?:by|in|on|before)\\s+)?'

const pad = (n: number) => String(n).padStart(2, '0')
const iso = (y: number, m: number, d: number) => `${y}-${pad(m)}-${pad(d)}`
const parts = (s: string) => s.split('-').map(Number) as [number, number, number]
const monthOf = (word: string) => MONTHS.indexOf(word.slice(0, 3).toLowerCase()) + 1

/** A real calendar day, or null (31 Feb is not one). */
function realDay(y: number, m: number, d: number): string | null {
  if (m < 1 || m > 12 || d < 1) return null
  const dt = new Date(Date.UTC(y, m - 1, d))
  return dt.getUTCMonth() === m - 1 ? iso(y, m, d) : null
}

function addDays(day: string, n: number): string {
  const [y, m, d] = parts(day)
  const dt = new Date(Date.UTC(y, m - 1, d + n))
  return iso(dt.getUTCFullYear(), dt.getUTCMonth() + 1, dt.getUTCDate())
}

/** A day without a year that is already past means next year's. */
function nextDay(m: number, d: number, today: string): string | null {
  const [y] = parts(today)
  const first = realDay(y, m, d)
  if (first && first >= today) return first
  return realDay(y + 1, m, d)
}

/** A month without a year: this month counts, an earlier one means next year's. */
function nextMonth(m: number, today: string): string {
  const [y, tm] = parts(today)
  return iso(m >= tm ? y : y + 1, m, 1)
}

const RULES: { re: RegExp; read: (g: string[], today: string) => { due: string | null; month: boolean } }[] = [
  { re: /^today$/i, read: (_g, t) => ({ due: t, month: false }) },
  { re: /^tomorrow$/i, read: (_g, t) => ({ due: addDays(t, 1), month: false }) },
  { re: /^next month$/i, read: (_g, t) => { const [y, m] = parts(t); return { due: m === 12 ? iso(y + 1, 1, 1) : iso(y, m + 1, 1), month: true } } },
  { re: new RegExp(`^(\\d{1,2})\\s+${MON}$`, 'i'), read: (g, t) => ({ due: nextDay(monthOf(g[2]), Number(g[1]), t), month: false }) },
  { re: /^(\d{1,2})\/(\d{1,2})$/, read: (g, t) => ({ due: nextDay(Number(g[2]), Number(g[1]), t), month: false }) },
  { re: new RegExp(`^${MON}\\s+(\\d{4})$`, 'i'), read: (g) => ({ due: iso(Number(g[2]), monthOf(g[1]), 1), month: true }) },
  { re: new RegExp(`^${MON}$`, 'i'), read: (g, t) => ({ due: nextMonth(monthOf(g[1]), t), month: true }) },
]

const PHRASE = new RegExp(
  `(?:^|\\s)(${LEAD}(?:today|tomorrow|next month|\\d{1,2}\\s+${MON}|\\d{1,2}\\/\\d{1,2}|${MON}\\s+\\d{4}|${MON}))\\s*$`, 'i',
)

/** Reads one date phrase at the end of a quick-add line; nothing else is guessed. */
export function parseQuickAdd(text: string, today: string): QuickAdd {
  const line = text.trim()
  const none = { title: line, due_on: null, due_is_month: false, matched: null }
  const m = PHRASE.exec(line)
  if (!m) return none
  const matched = m[1]
  const core = matched.replace(/^(by|in|on|before)\s+/i, '')
  for (const rule of RULES) {
    const g = rule.re.exec(core)
    if (!g) continue
    const { due, month } = rule.read(g as unknown as string[], today)
    if (!due) return none
    return { title: line.slice(0, m.index).trim(), due_on: due, due_is_month: month, matched }
  }
  return none
}

/** When the date chip is removed, the whole line, phrase included, is the title. */
export const chipRemoved = (text: string): string => text.trim()

/** "Today", "Tomorrow", "26 Dec", "4 Mar 2027", or "Feb 2027" for a month. */
export function dueLabel(due_on: string | null, isMonth: boolean, today: string): { text: string; overdue: boolean } {
  if (!due_on) return { text: '', overdue: false }
  const [y, m, d] = parts(due_on)
  const [ty, tm] = parts(today)
  if (isMonth) {
    const ended = ty > y || (ty === y && tm > m)
    return { text: `${SHORT[m - 1]} ${y}`, overdue: ended }
  }
  const overdue = due_on < today
  if (due_on === today) return { text: 'Today', overdue }
  if (due_on === addDays(today, 1)) return { text: 'Tomorrow', overdue }
  return { text: y === ty ? `${d} ${SHORT[m - 1]}` : `${d} ${SHORT[m - 1]} ${y}`, overdue }
}

/** Open to-dos: soonest first, undated last, then in the order they were added. */
export function sortOpen(todos: Todo[]): Todo[] {
  return [...todos].sort((a, b) => (a.due_on ?? '9999') .localeCompare(b.due_on ?? '9999') || a.created_at.localeCompare(b.created_at))
}

export const shareMessage = (count: number, project: string): string =>
  `Its ${count} to-do${count === 1 ? '' : 's'} will become visible to everyone who can open ${project}.`

/** Who sees a folder, as a short label. */
export const folderBadge = (f: TodoFolder): string => (f.project_id ? f.project_name ?? 'a project' : 'Only me')

export const BACKUP_NOTE = 'Only me folders are not in the family backup.'
export const EMPTY_TITLE = 'Type what needs doing'

/** Projects a folder can be shared with: the live ones you can add to, plus the folder's own project even if archived, so the
 * form never shows a shared folder as Only me (even if archived or now view-only). */
export function shareChoices<P extends { id: string; is_archived?: boolean; can_write?: boolean }>(projects: P[], current: string): P[] {
  return projects.filter((p) => p.id === current || (!p.is_archived && p.can_write === true))
}

/** The server refused a plain folder delete because the folder still holds to-dos (done ones, or new ones). */
export function askedToChoose(err: unknown): boolean {
  const r = (err as { response?: { status?: number; data?: { detail?: unknown } } })?.response
  return r?.status === 409 && r.data?.detail === 'choose whether to move or delete its to-dos'
}

/** The folder quick add saves to: the one picked, the page's, the default, else the first one, and
 * only ever a folder the person can add to now (a remembered default may have lost that). */
export function quickAddTarget(o: { chosen: string | null; page: string | null | undefined; defaultId: string | null | undefined; addable: string[] }): string {
  const ok = (id: string | null | undefined): id is string => !!id && o.addable.includes(id)
  return [o.chosen, o.page, o.defaultId].find(ok) ?? o.addable[0] ?? ''
}
