/** Both sides of the "where the money went" diagram. */
export interface FlowItem<R = unknown> {
  label: string
  value: number
  ref: R | null
}

/**
 * Makes the two sides add up. A negative category moves to the other side (a net refund is money
 * coming in), so "Saved" always equals income less spending.
 */
export function balanceFlow<R>(income: FlowItem<R>[], spending: FlowItem<R>[]) {
  const positive = (list: FlowItem<R>[]) => list.filter((x) => x.value > 0)
  const flipped = (list: FlowItem<R>[], suffix: string) =>
    list.filter((x) => x.value < 0).map((x) => ({ ...x, label: `${x.label} (${suffix})`, value: -x.value }))

  const sources: FlowItem<R>[] = [...positive(income), ...flipped(spending, 'money back')]
  const targets: FlowItem<R>[] = [...positive(spending), ...flipped(income, 'reversed')]
  const sum = (list: FlowItem<R>[]) => list.reduce((t, x) => t + x.value, 0)
  const left = sum(sources)
  const right = sum(targets)
  // ignore residue smaller than any currency's smallest unit
  if (right - left > 0.0005) sources.push({ label: 'From savings', value: right - left, ref: null })
  if (left - right > 0.0005) targets.push({ label: 'Saved', value: left - right, ref: null })
  return { sources, targets }
}
