import type { Me, ZakatRuleSet } from '@/lib/api'
import type { NomineeView } from '@/lib/store'

/** The Zakat tab is listed only for someone who switched Zakat Manager on for themselves, and never while
 * viewing another organization as a nominee (the server answers 404 there anyway). */
export function showZakatTab(me: Me | undefined, viewingAs: NomineeView | null | undefined): boolean {
  return viewingAs == null && me?.zakat_enabled === true
}

/** Neutral names only; which positions each uses is shown item by item when calculating (a later release). */
export const RULE_SETS: { value: ZakatRuleSet; label: string; note: string }[] = [
  { value: 'hanafi', label: 'Hanafi', note: "Uses the Hanafi school's positions for each kind of asset." },
  { value: 'maliki', label: 'Maliki', note: "Uses the Maliki school's positions for each kind of asset." },
  { value: 'shafii', label: "Shafi'i", note: "Uses the Shafi'i school's positions for each kind of asset." },
  { value: 'hanbali', label: 'Hanbali', note: "Uses the Hanbali school's positions for each kind of asset." },
  { value: 'custom', label: 'Decide each item myself', note: 'You choose how each kind of asset is treated.' },
]

/** "5 Sha'ban 1448 AH" → 1448. */
export function hijriYearOf(formatted: string): number | null {
  const m = /(\d+) AH$/.exec(formatted.trim())
  return m ? Number(m[1]) : null
}

/** A Gregorian ISO date shown in the person's locale, e.g. "Mon, 8 Mar 2027". */
export function gregorianLabel(iso: string): string {
  const [y, m, d] = iso.split('-').map(Number)
  return new Date(y, m - 1, d).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })
}
