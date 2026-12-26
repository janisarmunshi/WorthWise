import { describe, expect, it } from 'vitest'
import { goalProgress } from '@/lib/plan'
import type { Account, Goal } from '@/lib/api'

describe('goalProgress', () => {
  const goal = { id: 'g', name: 'Car', target_amount: '120000', currency: 'INR', target_date: '2027-12-06', account_id: 'sav', notes: null } as Goal
  const acct = (bal: string, cur = 'INR') => [{ id: 'sav', current_balance: bal, balance_currency: cur }] as Account[]
  it('shows progress and what to set aside each month', () => {
    const p = goalProgress(goal, acct('30000'), '2026-12-06')
    expect(p).toMatchObject({ saved: '30000.0000', percent: 25, remaining: '90000.0000', monthsLeft: 12, perMonth: '7500.0000', reached: false, mismatch: false })
  })
  it('notices a goal that is reached, has no date, or a different currency', () => {
    expect(goalProgress(goal, acct('150000'), '2026-12-06')).toMatchObject({ reached: true, percent: 100, perMonth: null })
    expect(goalProgress({ ...goal, target_date: null }, acct('1'), '2026-12-06')).toMatchObject({ monthsLeft: null, perMonth: null })
    expect(goalProgress(goal, acct('30000', 'AED'), '2026-12-06')).toMatchObject({ mismatch: true, saved: null })
  })
})
