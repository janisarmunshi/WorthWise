import { useEffect, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { wwApi, type ZakatCalendar, type ZakatRuleSet, type ZakatSettings as Settings } from '@/lib/api'
import { errorText } from '@/lib/errors'
import { RULE_SETS, gregorianLabel, hijriYearOf } from '@/lib/zakat'
import { Disclaimer } from '@/components/zakat/Disclaimer'
import { DeleteZakatData } from '@/components/zakat/DeleteZakatData'
import { HijriPicker } from '@/components/zakat/HijriPicker'

const OFFSETS = [-2, -1, 0, 1, 2]
const offsetLabel = (n: number) => (n === 0 ? 'None' : `${n > 0 ? '+' : '−'}${Math.abs(n)} day${Math.abs(n) === 1 ? '' : 's'}`)

/** Your rule set, calendar (with a local adjustment for moon sighting), Zakat date and currency. */
export function ZakatSettingsForm({ settings, settingsKey }: { settings: Settings; settingsKey: readonly unknown[] }) {
  const qc = useQueryClient()
  const [ruleSet, setRuleSet] = useState<ZakatRuleSet | ''>(settings.rule_set ?? '')
  const [calendar, setCalendar] = useState<ZakatCalendar>(settings.calendar)
  const [offset, setOffset] = useState(settings.day_offset)
  const [month, setMonth] = useState<number | null>(settings.anniversary_month)
  const [day, setDay] = useState<number | null>(settings.anniversary_day)
  const [currency, setCurrency] = useState(settings.currency ?? '')
  const [saved, setSaved] = useState<Settings | null>(null)
  useEffect(() => { setSaved(null) }, [ruleSet, calendar, offset, month, day, currency])
  const save = useMutation({
    mutationFn: () => wwApi.saveZakatSettings({
      rule_set: ruleSet || null,
      calendar,
      day_offset: offset,
      anniversary_month: month && day ? month : null,
      anniversary_day: month && day ? day : null,
      currency: currency.trim() ? currency.trim().toUpperCase() : null,
    }),
    onSuccess: (r) => {
      qc.setQueryData(settingsKey, r)
      setSaved(r)
    },
  })
  const year = hijriYearOf(settings.today_hijri)
  const select = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white'
  const note = RULE_SETS.find((r) => r.value === ruleSet)?.note
  const half = (month == null) !== (day == null)
  return (
    <div className="space-y-4">
      <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-4" aria-label="Zakat settings">
        <h2 className="font-semibold">Your Zakat settings</h2>
        <label className="block space-y-1">
          <span className="text-sm font-medium">Rule set</span>
          <select aria-label="Rule set" value={ruleSet} onChange={(e) => setRuleSet(e.target.value as ZakatRuleSet | '')} className={`${select} block`}>
            <option value="">Choose later</option>
            {RULE_SETS.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
          </select>
          {note && <span className="block text-xs text-slate-500">{note}</span>}
        </label>
        <div className="flex flex-wrap gap-4">
          <label className="space-y-1">
            <span className="block text-sm font-medium">Calendar</span>
            <select aria-label="Calendar" value={calendar} onChange={(e) => setCalendar(e.target.value as ZakatCalendar)} className={select}>
              <option value="umm_al_qura">Umm al-Qura (Saudi Arabia)</option>
              <option value="tabular">Fixed arithmetic (tabular)</option>
            </select>
          </label>
          <label className="space-y-1">
            <span className="block text-sm font-medium">Local adjustment</span>
            <select aria-label="Local adjustment" value={offset} onChange={(e) => setOffset(Number(e.target.value))} className={select}>
              {OFFSETS.map((n) => <option key={n} value={n}>{offsetLabel(n)}</option>)}
            </select>
          </label>
        </div>
        <p className="text-xs text-slate-500">If the month starts a day or two later where you live (local moon sighting), set the adjustment to match.</p>
        <div className="space-y-1">
          <span className="block text-sm font-medium">Your Zakat date (Hijri)</span>
          <HijriPicker year={year} calendar={calendar} offset={offset} month={month} day={day}
            onChange={(m, d) => { setMonth(m); setDay(d) }} />
          <p className="text-xs text-slate-500">The day you first had nisab, or a fixed date you choose. Zakat falls due on it each Hijri year.</p>
        </div>
        <label className="block space-y-1">
          <span className="block text-sm font-medium">Currency</span>
          <input aria-label="Currency" value={currency} maxLength={3} onChange={(e) => setCurrency(e.target.value)}
            className="text-sm border border-slate-300 rounded-lg px-2 py-1.5 w-24 uppercase" />
        </label>
        <div className="flex items-center gap-3">
          <button type="button" disabled={save.isPending || half} onClick={() => save.mutate()}
            className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white text-sm rounded-lg disabled:opacity-50">
            Save
          </button>
          {half && <span className="text-xs text-slate-500">Choose both the day and the month.</span>}
          {saved && <span className="text-xs text-emerald-700" role="status">Saved</span>}
        </div>
        {saved?.anniversary && (
          <p className="text-sm text-slate-700">
            Next: {saved.anniversary.hijri} ({gregorianLabel(saved.anniversary.gregorian)}).
            {saved.anniversary.shortened && ' That month has 29 days this year, so the 29th is used. Your date stays the 30th.'}
            {saved.anniversary.approximate && ' This date is approximate (outside the Umm al-Qura tables).'}
          </p>
        )}
        {save.isError && <p className="text-xs text-rose-700" role="alert">{errorText(save.error, 'Could not save. Try again.')}</p>}
        <Disclaimer />
      </section>
      <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-2" aria-label="Delete my Zakat data">
        <h2 className="font-semibold">Your Zakat data</h2>
        <p className="text-xs text-slate-500">Only you see it. It is not in the organization's backup.</p>
        <DeleteZakatData />
      </section>
    </div>
  )
}
