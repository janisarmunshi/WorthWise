/** The borrower's public page: plain fetches, never the signed-in `api` client (no auth, no refresh). */

export type BorrowerView = {
  lender: string
  person: string
  /** null when the account's entries are in more than one currency: no amount is shown */
  currency: string | null
  owed: string | null
  due_on: string | null
  reminders_on: boolean
  stopped: boolean
  whatsapp_available: boolean
  whatsapp_agreed: boolean
}

export const GONE_TEXT = 'This link is not valid any more.'

/** The `token` in a link's query string, or null when there is none. */
export function tokenFrom(search: string): string | null {
  return new URLSearchParams(search).get('token') || null
}

/** Which buttons the page offers: stopping whenever reminders are not stopped, whatever the method
 *  (the owner may send them by hand too); WhatsApp only while automatic reminders run. */
export function borrowerActions(view: BorrowerView): { stop: boolean; whatsapp: boolean } {
  return {
    stop: !view.stopped,
    whatsapp: !view.stopped && view.reminders_on && view.whatsapp_available && !view.whatsapp_agreed,
  }
}

const MONTHS =['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** "2026-12-20" -> "20 Dec 2026", without the browser's locale. */
export function fullDate(iso: string): string {
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number)
  return `${d} ${MONTHS[m - 1]} ${y}`
}

async function call(token: string, suffix: string, init?: RequestInit): Promise<BorrowerView> {
  const url = `/api/v1/borrower/${encodeURIComponent(token)}${suffix}`
  let res: Response
  try {
    res = init ? await fetch(url, init) : await fetch(url)
  } catch {
    throw new Error(GONE_TEXT)
  }
  if (!res.ok) throw new Error(GONE_TEXT)
  return (await res.json()) as BorrowerView
}

export const fetchBorrower = (token: string) => call(token, '')
export const stopReminders = (token: string) => call(token, '/stop', { method: 'POST' })
export const agreeWhatsapp = (token: string) => call(token, '/whatsapp', { method: 'POST' })
