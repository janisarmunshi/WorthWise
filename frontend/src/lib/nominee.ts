import type { NomineeRow } from './api'

export const WAIT_CHOICES = [1, 7, 14, 30]
export const INACTIVITY_CHOICES = [30, 60, 90, 180]

const fmt = (iso: string | null) => (iso ? new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : '')

/** Plain words for where a nomination stands, as the owner sees it. */
export function ownerStatus(
  n: Pick<NomineeRow, 'status' | 'requested_by' | 'opens_at'> & Partial<Pick<NomineeRow, 'notified' | 'inactivity_days'>>,
): string {
  switch (n.status) {
    case 'invited':
      return n.notified === false
        ? `Not told yet. They are emailed only after you have been away for ${n.inactivity_days} days`
        : 'Invitation sent, not accepted yet'
    case 'ready': return 'Accepted. No access unless requested'
    case 'requested':
      return n.requested_by === 'inactivity'
        ? `Opens ${fmt(n.opens_at)} because you have been away. Signing in cancels it`
        : `Asked for access. Opens ${fmt(n.opens_at)} unless you refuse`
    case 'open': return 'Has read-only access now'
  }
}

/** Where a nomination stands, as the nominee sees it. */
export function nomineeStatus(n: Pick<NomineeRow, 'status' | 'opens_at'>, waitDays: number): string {
  switch (n.status) {
    case 'invited': return 'Not accepted yet'
    case 'ready': return `You can ask for access. It opens ${waitDays} day${waitDays === 1 ? '' : 's'} later unless the owner refuses.`
    case 'requested': return `Requested. Opens ${fmt(n.opens_at)} unless the owner refuses.`
    case 'open': return 'Read-only access is open.'
  }
}

/** Which projects a nominee can see. */
export function scopeText(allProjects: boolean, names: string[]): string {
  if (allProjects) return 'All projects'
  return names.length ? names.join(', ') : 'No projects'
}

/** A nominee's project, marked when it has been archived since it was chosen. */
export const projectLabel = (p: { name: string; archived: boolean }): string => (p.archived ? `${p.name} (archived)` : p.name)

/** Projects to offer when choosing a nominee's projects: the live ones, then archived ones still chosen,
 *  so the owner can see and untick them. */
export function pickerProjects(
  live: { id: string; name: string }[], chosen: { id: string; name: string; archived: boolean }[],
): { id: string; name: string }[] {
  const have = new Set(live.map((p) => p.id))
  return [...live, ...chosen.filter((p) => p.archived && !have.has(p.id)).map((p) => ({ id: p.id, name: projectLabel(p) }))]
}

/** The address nominee emails link to; the server adds the slash. */
export const isNomineeAddress = (pathname: string): boolean => /^\/nominee\/?$/.test(pathname)

const TOKEN_KEY = 'ww-nominee-token'

/** The token from a nominee email link, kept across sign-in. */
export function keepNomineeToken(search: string, store: Pick<Storage, 'setItem'> = sessionStorage): boolean {
  const t = new URLSearchParams(search).get('token')
  if (!t || !/^[A-Za-z0-9_-]{10,200}$/.test(t)) return false
  try { store.setItem(TOKEN_KEY, t) } catch { /* fine */ }
  return true
}

export function takeNomineeToken(store: Pick<Storage, 'getItem' | 'removeItem'> = sessionStorage): string | null {
  try { const t = store.getItem(TOKEN_KEY); if (t) store.removeItem(TOKEN_KEY); return t } catch { return null }
}

export function hasNomineeToken(store: Pick<Storage, 'getItem'> = sessionStorage): boolean {
  try { return !!store.getItem(TOKEN_KEY) } catch { return false }
}
