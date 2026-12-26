/** Savings goals: how far each has come and what to put aside. (The cash forecast moved to the server: see CashFlow.) */
import type { Account, Goal } from './api'
import { toUnits } from './txnForm'
import { unitsText } from './bills'

export interface GoalProgress {
  saved: string | null
  percent: number
  remaining: string
  monthsLeft: number | null
  perMonth: string | null
  reached: boolean
  /** The linked account holds another currency than the goal. */
  mismatch: boolean
}

/** How far a goal has come, and what to put aside each month to reach it on time. */
export function goalProgress(goal: Goal, accounts: Account[], today: string): GoalProgress {
  const acct = goal.account_id ? accounts.find((a) => a.id === goal.account_id) : undefined
  const mismatch = !!acct && !!acct.balance_currency && acct.balance_currency !== goal.currency
  const target = toUnits(goal.target_amount)
  const raw = acct && acct.current_balance !== null && !mismatch ? acct.current_balance : null
  const saved = raw === null ? 0n : (raw.startsWith('-') ? -1n : 1n) * toUnits(raw.replace('-', ''))
  const remaining = target > saved ? target - saved : 0n
  let monthsLeft: number | null = null
  if (goal.target_date) {
    const [y, m, d] = today.split('-').map(Number)
    const [ty, tm, td] = goal.target_date.split('-').map(Number)
    monthsLeft = Math.max(0, (ty - y) * 12 + (tm - m) - (td < d ? 1 : 0))
  }
  return {
    saved: raw === null ? null : unitsText(saved),
    percent: target > 0n ? Math.max(0, Math.min(100, Number((saved * 100n) / target))) : 0,
    remaining: unitsText(remaining),
    monthsLeft,
    perMonth: monthsLeft && monthsLeft > 0 && remaining > 0n ? unitsText((remaining + BigInt(monthsLeft) - 1n) / BigInt(monthsLeft)) : null,
    reached: remaining === 0n && raw !== null,
    mismatch,
  }
}
