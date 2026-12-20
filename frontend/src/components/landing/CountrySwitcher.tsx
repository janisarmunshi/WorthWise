import { COUNTRY_SETS, type Country } from './countries'

/** One tap to see the page for another country. */
export function CountrySwitcher({ value, onChange }: { value: Country; onChange: (c: Country) => void }) {
  return (
    <label className="flex items-center gap-1.5 text-sm text-[#EFE6D8]/85">
      <span className="sr-only sm:not-sr-only">Country</span>
      <select value={value} onChange={(e) => onChange(e.target.value as Country)}
        className="landing-focus-light landing-on-cocoa rounded-[3px] border border-[#EFE6D8]/30 bg-[#2B1D16] px-1.5 py-1.5 text-[#EFE6D8]">
        {(Object.keys(COUNTRY_SETS) as Country[]).map((c) => <option key={c} value={c}>{COUNTRY_SETS[c].name}</option>)}
      </select>
    </label>
  )
}
