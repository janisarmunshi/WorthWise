import type { Lending } from '@/lib/api'

/** How a loan's borrower is reminded: not at all, by the owner tapping a button, or by CountPanda on a schedule. */
export type ReminderMode = 'off' | 'manual' | 'auto'

export const METHOD_LABEL: Record<ReminderMode, string> = {
  off: 'No reminders',
  manual: 'I send them',
  auto: 'CountPanda sends them',
}

export const METHOD_HELP: Record<ReminderMode, string> = {
  off: 'Nothing is sent and no remind buttons show.',
  manual: 'A button opens WhatsApp or your mail app with a polite message you can edit and send.',
  auto: 'CountPanda emails 3 days before the due date, on the day, then weekly for six weeks while it is owed.',
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** "2026-12-05" -> "5 Dec", without the browser's locale. */
export function dayMonth(iso: string): string {
  const [, m, d] = iso.slice(0, 10).split('-').map(Number)
  return `${d} ${MONTHS[m - 1]}`
}

/** WhatsApp click-to-chat with the message filled in. */
export function waLink(phone: string, text: string): string {
  return `https://wa.me/${phone.replace(/\D/g, '')}?text=${encodeURIComponent(text)}`
}

/** A mail-app link; encodeURIComponent keeps spaces as %20, which mail apps read, not +. */
export function mailtoLink(email: string, subject: string, body: string): string {
  return `mailto:${email}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`
}

/** What the owner should know about the reminders on this loan. */
export function statusLines(d: Lending): string[] {
  const out: string[] = []
  if (d.stopped) out.push(d.stopped_on ? `Borrower asked to stop reminders on ${dayMonth(d.stopped_on)}` : 'Borrower asked to stop reminders')
  const auto = d.reminder_mode === 'auto'
  if (auto && (!d.due_on || !d.contact_email)) out.push('Automatic reminders need a due date and an email')
  if (d.next_reminder_on) out.push(`Next automatic reminder: ${dayMonth(d.next_reminder_on)}`)
  if (auto && !d.whatsapp_available) out.push('Automatic WhatsApp is not available yet; automatic reminders go by email')
  return out
}

/** How one reminder in the history went. */
export function reminderLabel(r: { how: string; status: string }): string {
  if (r.status === 'failed') return 'failed'
  if (r.status === 'prepared') return 'prepared by you'
  if (r.status === 'queued') return 'waiting to be sent'
  if (r.status === 'sending') return 'not confirmed'
  return r.how === 'auto' ? 'sent automatically' : 'sent'
}
