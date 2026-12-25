import { COUNTRY_SETS, type Country } from './countries'

/** One tap to see the page for another country. */
export function CountrySwitcher({ value, onChange }: { value: Country; onChange: (c: Country) => void }) {
  return (
    <label className="flex items-center gap-1.5 text-sm text-[#1A1A1A]/80">
      <span className="sr-only xl:not-sr-only">Country</span>
      <select value={value} onChange={(e) => onChange(e.target.value as Country)}
        className="landing-focus rounded-full border-2 border-[#1A1A1A] bg-white px-2 py-1 text-[#1A1A1A]">
        {(Object.keys(COUNTRY_SETS) as Country[]).map((c) => <option key={c} value={c}>{COUNTRY_SETS[c].name}</option>)}
      </select>
    </label>
  )
}
