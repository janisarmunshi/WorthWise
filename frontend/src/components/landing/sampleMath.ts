/** Converts through the shared base the sample rates are quoted against (units per one base unit). */
export function convert(amount: number, from: string, to: string, perBase: Record<string, number>): number {
  return (amount / perBase[from]) * perBase[to]
}

/** The sample accounts added up in one currency. */
export function sampleTotal(
  accounts: { amount: number; currency: string }[], perBase: Record<string, number>, view: string,
): number {
  return accounts.reduce((sum, a) => sum + convert(a.amount, a.currency, view, perBase), 0)
}
