import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { wwApi, type ZakatCalendar } from '@/lib/api'
import { useOrgKey } from '@/lib/store'

/** A Hijri month and day. Days 1 to 30 are always offered: the date you choose is kept as chosen, and in a year
 * when that month has 29 days the 29th is used (the note says so). */
export function HijriPicker({ year, calendar, offset, month, day, onChange }: {
  year: number | null
  calendar: ZakatCalendar
  offset: number
  month: number | null
  day: number | null
  onChange: (month: number | null, day: number | null) => void
}) {
  const k = useOrgKey()
  const cal = useQuery({
    queryKey: k('zakat', 'calendar', year, calendar, offset),
    queryFn: () => wwApi.getZakatCalendar(year as number, calendar, offset),
    enabled: year != null,
    // month names stay listed while another calendar's lengths load
    placeholderData: keepPreviousData,
  })
  const names = cal.data?.month_names ?? []
  const length = month && cal.data ? cal.data.month_lengths[month - 1] : null
  const select = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white'
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap items-center gap-2">
        <select aria-label="Hijri day" value={day ?? ''} className={select}
          onChange={(e) => onChange(month, e.target.value ? Number(e.target.value) : null)}>
          <option value="">Day</option>
          {Array.from({ length: 30 }, (_, i) => i + 1).map((d) => <option key={d} value={d}>{d}</option>)}
        </select>
        <select aria-label="Hijri month" value={month ?? ''} className={select}
          onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null, day)}>
          <option value="">Month</option>
          {names.map((n, i) => <option key={n} value={i + 1}>{n}</option>)}
        </select>
      </div>
      {day === 30 && length === 29 && month && (
        <p className="text-xs text-slate-500">{names[month - 1]} has 29 days in {year} AH, so the 29th is used that year. Your date stays the 30th.</p>
      )}
    </div>
  )
}
