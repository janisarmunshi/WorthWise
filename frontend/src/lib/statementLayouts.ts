/** Statement layouts on the screen: figure names and the same label rule the server uses.

The server cleans labels again and does all matching; this only shows a person what will be saved.
*/
import type { LayoutAnchor, LayoutFigure, OtherLine } from '@/lib/api'

export const FIGURES: { key: LayoutFigure; label: string }[] = [
  { key: 'total_due', label: 'Total amount due' },
  { key: 'previous_balance', label: 'Previous balance' },
  { key: 'credits', label: 'Payments & credits' },
  { key: 'charges', label: 'Purchases & charges' },
  { key: 'minimum_due', label: 'Minimum due' },
]
export const figureName = (key: string) => FIGURES.find((f) => f.key === key)?.label ?? key

const MAX_LABEL = 60
const MAX_LABEL_WORDS = 6
const HEADING_GAP = 10
const AMOUNT = /^(?:-?\d[\d,]*\.\d{2}-?|\(\d[\d,]*\.\d{2}\))$/
const CURRENCY_MARK = /^(?:\u20b9|`|rs\.?|inr|\$)/i

export const isAmountWord = (text: string) => AMOUNT.test(text.replace(CURRENCY_MARK, ''))

function cleanWord(word: string): string {
  const w = word.toLowerCase()
  if (!/[a-z]/.test(w) || /\d/.test(w) || w.includes('@')) return ''
  return w.replace(/^[^a-z&/]+|[^a-z&/]+$/g, '')
}

/** Label words only: lower case, no numbers or signs, at most 60 characters (whole words). */
export function cleanLabel(text: string): string {
  let out = ''
  for (const word of text.split(/\s+/).map(cleanWord).filter(Boolean)) {
    if (out.length + word.length + (out ? 1 : 0) > MAX_LABEL) break
    out = out ? `${out} ${word}` : word
  }
  return out
}

/** The anchor for a clicked figure: the words before it on its line, else the heading above it. */
export function proposeAnchor(line: OtherLine, index: number): LayoutAnchor | null {
  const pieces = line.pieces
  if (index < 0 || index >= pieces.length || !isAmountWord(pieces[index].text)) return null
  const before: string[] = []
  for (let j = index - 1; j >= 0 && !isAmountWord(pieces[j].text) && before.length < MAX_LABEL_WORDS; j--) {
    before.unshift(pieces[j].text)
  }
  const label = cleanLabel(before.join(' '))
  if (label) return { label, where: 'same_line', index: 0 }
  const above = line.above
  if (!above) return null
  const here = (pieces[index].x0 + pieces[index].x1) / 2
  const groups: number[][] = []
  above.pieces.forEach((p, i) => {
    const last = groups[groups.length - 1]
    if (last && p.x0 - above.pieces[last[last.length - 1]].x1 <= HEADING_GAP) last.push(i)
    else groups.push([i])
  })
  let best: { gap: number; text: string } | null = null
  for (const g of groups) {
    const text = cleanLabel(g.map((i) => above.pieces[i].text).join(' '))
    if (!text) continue
    const gap = Math.abs((above.pieces[g[0]].x0 + above.pieces[g[g.length - 1]].x1) / 2 - here)
    if (!best || gap < best.gap) best = { gap, text }
  }
  return best ? { label: best.text, where: 'below', index: 0 } : null
}
