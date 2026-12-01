import type { MissingRate } from '@/lib/api'

/** A report that needs a rate the table lacks shows no figures: this says which to add. */
export function MissingRates({ missing, onOpenRates }: { missing: MissingRate[]; onOpenRates: () => void }) {
  return (
    <div className="border border-amber-300 bg-amber-50 rounded-lg p-3 text-sm text-amber-900">
      <p className="font-medium mb-1">Add these exchange rates to see this report</p>
      <ul className="list-disc pl-5 mb-2">
        {missing.map((m) => (
          <li key={`${m.from_currency}-${m.to_currency}`}>
            {m.from_currency} to {m.to_currency}, valid from {m.on_date} or earlier
          </li>
        ))}
      </ul>
      <button onClick={onOpenRates} className="text-emerald-800 underline no-print">Open exchange rates</button>
      <span className="text-amber-800 ml-2">The “As entered” view needs no rates.</span>
    </div>
  )
}
