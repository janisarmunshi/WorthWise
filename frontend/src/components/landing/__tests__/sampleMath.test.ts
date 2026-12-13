import { describe, expect, it } from 'vitest'
import { convert, sampleTotal } from '../sampleMath'

const rates = { A: 1, B: 4, C: 10 }

describe('landing sample totals', () => {
  it('converts through the base', () => {
    expect(convert(8, 'B', 'C', rates)).toBe(20)
    expect(convert(1, 'A', 'A', rates)).toBe(1)
  })
  it('adds accounts in the chosen currency, loans included', () => {
    expect(sampleTotal([{ amount: 4, currency: 'B' }, { amount: -10, currency: 'C' }], rates, 'A')).toBe(0)
  })
})
