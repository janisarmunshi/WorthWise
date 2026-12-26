import { describe, expect, it } from 'vitest'
import { FEATURES } from '@/components/landing/features'
import { GUIDES } from '@/components/landing/guides'

const text = (o: object) => JSON.stringify(o).toLowerCase()

describe('website copy matches the monthly plan as built', () => {
  it('no longer offers envelope budgets anywhere', () => {
    expect(FEATURES.filter((f) => text(f).includes('envelope'))).toEqual([])
    expect(GUIDES.filter((g) => text(g).includes('envelope'))).toEqual([])
  })
  it('describes the budget guide as the monthly plan, not a limit per category', () => {
    const budgets = GUIDES.find((g) => g.id === 'budgets')!
    expect(text(budgets)).not.toContain('limit for each category')
    expect(text(budgets)).toContain('this month only')
  })
  it('has a cash flow guide', () => {
    expect(GUIDES.some((g) => g.id === 'plan')).toBe(true)
  })
  it('compares projected and actual where the screen shows both: this month', () => {
    const steps = GUIDES.find((g) => g.id === 'plan')!.steps.join(' ')
    expect(steps).toContain('this month')
    expect(steps).not.toContain('months that have ended')
  })
  it('names the monthly budget plan and the cash flow as working features', () => {
    const plan = FEATURES.find((f) => f.id === 'budgets')!
    expect(plan.title).toBe('Monthly budget plan')
    const flow = FEATURES.find((f) => f.id === 'forecast')!
    expect(flow.title).toBe('Projected and actual cash flow')
    expect(flow.guide).toBe('plan')
  })
})
