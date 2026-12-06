import type { ReconLine } from './api'
import { normalizeAmount, toUnits } from './txnForm'

/** What the difference means for the person ticking entries off. */
export function differenceHint(difference: string): string {
  const d = toUnits(difference.replace('-', '')) * (difference.startsWith('-') ? -1n : 1n)
  if (d === 0n) return 'The ticked entries match the statement. You can finish.'
  return d > 0n
    ? 'The statement shows more than the ticked entries: tick the entries you have not ticked yet, or add the ones missing from your books.'
    : 'The ticked entries add up to more than the statement: untick an entry that has not reached the bank yet, or check the balance you typed.'
}

/** A balance typed by hand as the plain decimal the server reads; null when it is not a number. */
export function plainBalance(raw: string): string | null {
  const t = raw.trim()
  if (!t) return null
  const neg = t.startsWith('-')
  const n = normalizeAmount(neg ? t.slice(1) : t)
  return n === null ? null : `${neg ? '-' : ''}${n}`
}

/** The lines that are not ticked yet, and the lines that are. */
export function splitLines(lines: ReconLine[]): { open: ReconLine[]; cleared: ReconLine[] } {
  return { open: lines.filter((l) => !l.cleared), cleared: lines.filter((l) => l.cleared) }
}
