import { describe, expect, it } from 'vitest'
import { balanceFlow } from '@/lib/flow'

const item = (label: string, value: number) => ({ label, value, ref: null })
const total = (list: { value: number }[]) => list.reduce((t, x) => t + x.value, 0)

describe('balanceFlow', () => {
  it('shows what was saved', () => {
    const { sources, targets } = balanceFlow([item('Salary', 1000)], [item('Food', 600)])
    expect(targets.map((t) => [t.label, t.value])).toEqual([['Food', 600], ['Saved', 400]])
    expect(total(sources)).toBe(total(targets))
  })
  it('keeps a refund-heavy category, so Saved agrees with income less spending', () => {
    const { sources, targets } = balanceFlow([item('Salary', 1000)], [item('Food', 500), item('Travel', -100)])
    expect(sources.map((s) => s.label)).toEqual(['Salary', 'Travel (money back)'])
    expect(targets.find((t) => t.label === 'Saved')?.value).toBe(600)
  })
  it('draws from savings when spending is above income, and keeps reversed income', () => {
    const { sources, targets } = balanceFlow([item('Salary', 100), item('Interest', -20)], [item('Food', 150)])
    expect(targets.map((t) => t.label)).toEqual(['Food', 'Interest (reversed)'])
    expect(sources.find((s) => s.label === 'From savings')?.value).toBe(70)
    expect(total(sources)).toBe(total(targets))
  })
  it('is empty when nothing moved', () => {
    expect(balanceFlow([item('Salary', 0)], [])).toEqual({ sources: [], targets: [] })
  })
})
