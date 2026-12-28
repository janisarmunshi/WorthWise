/** How a loan reads its reminders: 'auto' while CountPanda sends them (the switch on the loan's
 * reminders panel), otherwise whether the owner sends their own with the remind buttons. */
export type ReminderMode = 'off' | 'manual' | 'auto'
/** What the loan itself keeps: the remind buttons shown or not. */
export type ManualMode = Exclude<ReminderMode, 'auto'>

export const METHOD_LABEL: Record<ManualMode, string> = {
  manual: 'I send them',
  off: 'No remind buttons',
}

export const METHOD_HELP: Record<ManualMode, string> = {
  manual: 'A button opens WhatsApp or your mail app with a polite message you can edit and send.',
  off: 'The remind buttons stay hidden.',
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

/** How one reminder in the history went. */
export function reminderLabel(r: { how: string; status: string }): string {
  if (r.status === 'failed') return 'failed'
  if (r.status === 'prepared') return 'prepared by you'
  if (r.status === 'queued') return 'waiting to be sent'
  if (r.status === 'sending') return 'not confirmed'
  return r.how === 'auto' ? 'sent automatically' : 'sent'
}
