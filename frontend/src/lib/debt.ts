import type { Account, DebtLevel, DebtLevelIn, DebtSettingsIn, DebtorSetup, DebtorSetupIn } from '@/lib/api'
import { fullDate } from '@/lib/borrower'

/** Reminders to people who owe the account holder: the levels, the setup form and the fixed lines. */

export const LEVEL_NAMES = ['Heads-up', 'Friendly', 'Firmer', 'Final'] as const

/** Added under every email by the server; the owner's wording can't remove them. */
export const STOP_LINE = 'Stop these reminders: {link}'
export const footerLine = (name: string) => `Automated message from countpanda.com, sent for ${name}`

export const PLACEHOLDERS = ['{name}', '{amount owed}', '{oldest date}', '{days late}', '{due date}', '{interest rate}', '{your name}'] as const

const RECEIVABLES = '1300'

/** The server's rule: active and somewhere below the account coded 1300 (not 1300 itself).
 * Headings only group other accounts, so they get no reminders here. */
export function isReceivable(account: Account, all: Account[]): boolean {
  if (!account.is_active || account.is_heading) return false
  const byId = new Map(all.map((a) => [a.id, a]))
  const seen = new Set<string>()
  let above = account.parent_account_id
  while (above && !seen.has(above)) {
    const parent = byId.get(above)
    if (!parent) return false
    if (parent.code === RECEIVABLES) return true
    seen.add(above)
    above = parent.parent_account_id
  }
  return false
}

const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

/** "Level 1: oldest unpaid: 1 Nov 2026, 27 days late", or only the reason when no level applies. */
export function levelLine(d: DebtorSetup): string {
  return d.level === null ? capital(d.why) : `Level ${d.level}: ${d.why}`
}

/** Where the reminders stand, or null when there is nothing to say. */
export function statusLine(d: DebtorSetup): string | null {
  if (d.stopped) return `Stopped by ${d.name}`
  if (d.ended) return 'Reminders have ended'
  if (!d.enabled) return 'Reminders are switched off'
  if (d.next_on) return `Next reminder ${fullDate(d.next_on)}`
  return null
}

const STATUS: Record<string, string> = { sent: 'sent', sending: 'not confirmed', failed: 'failed', prepared: 'prepared by you' }
export const historyStatus = (status: string) => STATUS[status] ?? status

// --- the setup form ---------------------------------------------------------------------------

export interface DebtorForm {
  name: string
  email: string
  phone: string
  enabled: boolean
  term: string
  owedSince: string
  hold: boolean
  /** '' for no raise, else '1' to '3' */
  raised: string
  pausedUntil: string
}

export function debtorForm(d: DebtorSetup): DebtorForm {
  return {
    name: d.name, email: d.email ?? '', phone: d.phone ?? '', enabled: d.enabled, term: String(d.term_days),
    owedSince: d.owed_since ?? '', hold: d.hold, raised: d.raised_level ? String(d.raised_level) : '', pausedUntil: d.paused_until ?? '',
  }
}

const wholeIn = (v: string, lo: number, hi: number) => /^\d+$/.test(v.trim()) && Number(v) >= lo && Number(v) <= hi

/** What stops the setup being saved, in the server's words where it has them. */
export function debtorProblem(f: DebtorForm): string | null {
  if (f.enabled && !f.name.trim()) return "Add the person's name before switching reminders on"
  if (!wholeIn(f.term, 0, 365)) return 'The payment term is a number of days from 0 to 365'
  if (f.enabled && !f.email.trim()) return "Switching reminders on needs the person's email"
  return null
}

export function debtorBody(f: DebtorForm): DebtorSetupIn {
  return {
    name: f.name.trim(),
    email: f.email.trim() || null,
    phone: f.phone.trim() || null,
    enabled: f.enabled,
    term_days: Number(f.term),
    owed_since: f.owedSince || null,
    hold: f.hold,
    raised_level: f.raised ? Number(f.raised) : null,
    paused_until: f.pausedUntil || null,
  }
}

// --- the levels editor ------------------------------------------------------------------------

export interface LevelRow {
  start: string
  /** unused for level 0 */
  every: string
  /** '' for no limit */
  max: string
  subject: string
  body: string
}

export function levelRows(levels: DebtLevel[]): LevelRow[] {
  return levels.map((l) => ({
    start: String(l.start_days), every: l.every_days === null ? '' : String(l.every_days),
    max: l.max_count === null ? '' : String(l.max_count), subject: l.subject, body: l.body,
  }))
}

/** Mirrors the server's check. The heads-up goes at most twice (once in its window, once on the due day). */
export function levelsProblem(rows: LevelRow[]): string | null {
  for (const [i, r] of rows.entries()) {
    const name = LEVEL_NAMES[i]
    if (!wholeIn(r.start, 0, 365)) return `${name}: the start is a number of days from 0 to 365`
    if (i > 0 && !wholeIn(r.every, 1, 90)) return `${name}: repeat every 1 to 90 days`
    const top = i === 0 ? 2 : 20
    if (r.max.trim() && !wholeIn(r.max, 1, top)) return `${name}: at most 1 to ${top} reminders, or leave it empty`
    if (r.subject.length > 150) return `${name}: the subject is longer than 150 characters`
    if (r.body.length > 4000) return `${name}: the message is longer than 4000 characters`
  }
  for (const i of [2, 3]) {
    if (Number(rows[i].start) <= Number(rows[i - 1].start)) return 'Each level must start later than the one before it'
  }
  return null
}

/** Wording left as CountPanda wrote it (or emptied) goes as null, so it keeps following CountPanda's
 * wording; anything the owner changed is their own. */
export function settingsBody(headsUp: boolean, rows: LevelRow[], saved: DebtLevel[]): DebtSettingsIn {
  const own = (text: string, before: string, wasDefault: boolean) =>
    !text.trim() || (wasDefault && text === before) ? null : text
  const levels: DebtLevelIn[] = rows.map((r, i) => ({
    start_days: Number(r.start),
    every_days: i === 0 ? null : Number(r.every),
    max_count: r.max.trim() ? Number(r.max) : null,
    subject: own(r.subject, saved[i].subject, saved[i].is_default_wording),
    body: own(r.body, saved[i].body, saved[i].is_default_wording),
  }))
  return { heads_up: headsUp, levels }
}
