/** Sums behind the small working controls on the feature tiles. All figures are fictional. */

/** Whole months to clear a loan, rounded up. Infinity when the EMI does not cover the monthly interest. */
export function monthsToRepay(principal: number, annualRatePct: number, emi: number): number {
  if (principal <= 0) return 0
  const r = annualRatePct / 12 / 100
  if (r === 0) return emi > 0 ? Math.ceil(principal / emi) : Infinity
  if (emi <= principal * r) return Infinity
  return Math.ceil(-Math.log(1 - (principal * r) / emi) / Math.log(1 + r))
}

/** 'near' starts at 90% of the budget; going past the budget is 'over'. */
export function budgetState(spent: number, budget: number): 'under' | 'near' | 'over' {
  if (spent > budget) return 'over'
  return spent >= budget * 0.9 ? 'near' : 'under'
}

export function holdingGain(units: number, buy: number, now: number): { amount: number; pct: number } {
  const amount = units * (now - buy)
  return { amount, pct: buy === 0 ? 0 : ((now - buy) * 100) / buy }
}
