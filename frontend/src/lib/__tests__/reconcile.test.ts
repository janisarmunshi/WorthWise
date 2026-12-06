import { describe, expect, it } from 'vitest'
import { differenceHint, plainBalance, splitLines } from '@/lib/reconcile'
import type { ReconLine } from '@/lib/api'

describe('reconcile helpers', () => {
  it('explains the difference in plain words', () => {
    expect(differenceHint('0.0000')).toMatch(/match/i)
    expect(differenceHint('25.0000')).toMatch(/more than the ticked/i)
    expect(differenceHint('-25.0000')).toMatch(/more than the statement/i)
  })
  it('reads a typed balance', () => {
    expect(plainBalance('1,250.50')).toBe('1250.50')
    expect(plainBalance('-80')).toBe('-80')
    expect(plainBalance('')).toBeNull()
    expect(plainBalance('abc')).toBeNull()
  })
  it('separates ticked from unticked lines', () => {
    const l = (id: string, cleared: boolean) => ({ line_id: id, cleared }) as ReconLine
    expect(splitLines([l('a', true), l('b', false)])).toEqual({ open: [l('b', false)], cleared: [l('a', true)] })
  })
})
