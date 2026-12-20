import { describe, expect, it } from 'vitest'
import { COUNTRY_SETS, PER_BASE } from '../countries'
import { formatMoney, passbookView } from '../passbook'

const gh = COUNTRY_SETS.gh
const toGhs = (amount: number, cur: string) => (amount / PER_BASE[cur]) * PER_BASE.GHS

describe('passbook view', () => {
  it('adds every line up in the home currency for you', () => {
    const page = passbookView(gh, 'you')
    const expected = Math.round(gh.rows.reduce((s, r) => s + toGhs(r.amount, r.currency), 0))
    expect(page.currency).toBe('GHS')
    expect(page.total).toBe(expected)
    expect(page.lines.every((l) => l.visible)).toBe(true)
    expect(page.locked || page.readOnly).toBe(false)
  })
  it('shows Mum the House Fund only, the rest as 0', () => {
    const page = passbookView(gh, 'mum')
    expect(page.lines.filter((l) => l.visible)).toHaveLength(1)
    expect(page.lines.find((l) => l.visible)?.label).toBe('House Fund')
    expect(page.lines.filter((l) => !l.visible).every((l) => l.shown === 0)).toBe(true)
    expect(page.total).toBe(Math.round(toGhs(12000, 'USD')))
  })
  it('shows the nominee nothing at all before the waiting period ends', () => {
    const page = passbookView(gh, 'nominee')
    expect(page.locked && page.readOnly).toBe(true)
    expect(page.lines.some((l) => l.visible)).toBe(false)
    expect(page.total).toBe(0)
  })
  it('shows the nominee everything, read only, once the waiting period is over', () => {
    const page = passbookView(gh, 'nominee', 'GHS', true)
    expect(page.locked).toBe(false)
    expect(page.readOnly).toBe(true)
    expect(page.total).toBe(passbookView(gh, 'you').total)
  })
  it('totals in another currency when asked', () => {
    const page = passbookView(gh, 'you', 'GBP')
    expect(page.currency).toBe('GBP')
    expect(page.total).toBe(Math.round(gh.rows.reduce((s, r) => s + (r.amount / PER_BASE[r.currency]) * PER_BASE.GBP, 0)))
  })
  it('formats money with the local symbol and no decimals', () => {
    expect(formatMoney(92000, 'GHS')).toContain('92,000')
    expect(formatMoney(92000, 'GHS')).toContain('GH₵')
    expect(formatMoney(18400, 'GBP')).toBe('£18,400')
    expect(formatMoney(1850000, 'INR')).toContain('₹')
    expect(formatMoney(14500000, 'NGN')).toContain('₦')
  })
})
