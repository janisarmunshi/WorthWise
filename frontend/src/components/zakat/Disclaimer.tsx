/** The Zakat disclaimer, word for word wherever Zakat figures or the switch appear. We ask people to check
 * with their own scholar; we never claim the calculation has been reviewed. */
export const ZAKAT_DISCLAIMER =
  'Zakat calculations may differ according to Islamic scholarly interpretations. CountPanda provides a financial calculation and recordkeeping tool, not a religious ruling. Please check your calculation with your local scholar.'

export function Disclaimer({ className = '' }: { className?: string }) {
  return (
    <p className={`text-xs text-amber-900 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2 dark:bg-amber-950/40 dark:text-amber-200 dark:border-amber-900 ${className}`} role="note">
      {ZAKAT_DISCLAIMER}
    </p>
  )
}
