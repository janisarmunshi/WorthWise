import { describe, expect, it } from 'vitest'
import { parseSalary, playgroundBooks, type PlayInput } from '../playground'

describe('playground books', () => {
  const at = (o: Partial<PlayInput>) => playgroundBooks({ salary: '100000', privatePct: 30, viewer: 'owner', currency: 'AED', ...o })
  it('splits the salary in the Dubai account', () => {
    const dubai = at({}).rows.find((r) => r.name.includes('Dubai'))!
    expect([dubai.primary, dubai.secondary, dubai.total]).toEqual([88500, 30000, 118500])
  })
  it('the brother sees no secondary and a smaller net worth', () => {
    const b = at({ viewer: 'member' })
    expect(b.rows.every((r) => r.secondary === 0 && r.total === r.primary)).toBe(true)
    expect(b.netWorth.total).toBeLessThan(at({}).netWorth.total)
  })
  it('every currency adds up after rounding', () => {
    for (const currency of ['GHS', 'INR', 'AED', 'USD']) {
      const { rows, netWorth } = at({ currency })
      for (const r of rows) expect(r.total).toBe(r.primary + r.secondary)
      expect(netWorth.primary).toBe(rows.reduce((s, r) => s + r.primary, 0))
      expect(netWorth.total).toBe(netWorth.primary + netWorth.secondary)
    }
  })
  it('the slider ends add up', () => {
    expect(at({ privatePct: 0 }).netWorth.secondary).toBe(0)
    expect(at({ privatePct: 60 }).salaryPrimary).toBe(40000)
  })
  it('takes only plain digits with comma or space separators', () => {
    expect(parseSalary('1e9')).toBe(0)
    expect(parseSalary('9e99')).toBe(0)
    expect(parseSalary('0x10')).toBe(0)
    expect(parseSalary('100 000')).toBe(100000)
    expect(parseSalary(' 1,234.6 ')).toBe(1235)
  })
  it('ignores what is not a number', () => {
    expect(parseSalary('1,00,000')).toBe(100000)
    expect(parseSalary('abc')).toBe(0)
    expect(parseSalary('-5')).toBe(0)
  })
})
