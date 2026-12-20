import { PER_BASE, type CountrySet } from './countries'

/** Who is looking at the sample passbook. */
export type Viewer = 'you' | 'mum' | 'nominee'
export interface PassbookLine { who: string; label: string; currency: string; amount: number; shown: number; visible: boolean }
export interface PassbookPage { lines: PassbookLine[]; total: number; currency: string; locked: boolean; readOnly: boolean }

/** Converts through the shared base the sample rates are quoted against (units per one US dollar). */
export function convert(amount: number, from: string, to: string): number {
  return (amount / PER_BASE[from]) * PER_BASE[to]
}

/** What one person sees: you see everything; Mum sees the House Fund, everything else as 0 (as the app
 * shows parts not shared with a member); the nominee sees everything, read only, once the wait is over. */
export function passbookView(set: CountrySet, viewer: Viewer, currency: string = set.home): PassbookPage {
  const lines = set.rows.map((r) => {
    const visible = viewer !== 'mum' || r.scope === 'house'
    return { who: r.who, label: r.label, currency: r.currency, amount: r.amount, shown: visible ? r.amount : 0, visible }
  })
  const total = Math.round(lines.reduce((s, l) => s + convert(l.shown, l.currency, currency), 0))
  return { lines, total, currency, locked: viewer === 'nominee', readOnly: viewer === 'nominee' }
}

const SYMBOLS: Record<string, string> = { GHS: 'GH₵', GBP: '£', USD: '$', NGN: '₦', INR: '₹', EUR: '€', AED: 'AED\u00a0', XOF: 'CFA\u00a0' }

/** A whole amount with its local symbol: GH₵92,000, £18,400, ₹18,50,000. */
export function formatMoney(amount: number, currency: string): string {
  const digits = new Intl.NumberFormat(currency === 'INR' ? 'en-IN' : 'en-US', { maximumFractionDigits: 0 }).format(Math.abs(amount))
  return `${amount < 0 ? '−' : ''}${SYMBOLS[currency] ?? `${currency}\u00a0`}${digits}`
}
