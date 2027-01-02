import type { ZakatSettings } from '@/lib/api'
import { gregorianLabel } from '@/lib/zakat'
import { Disclaimer } from '@/components/zakat/Disclaimer'

const todayIso = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

/** Today in both calendars and, once set, when your Zakat date next falls. */
export function ZakatDashboard({ settings, onOpenSettings }: { settings: ZakatSettings; onOpenSettings: () => void }) {
  const next = settings.anniversary
  return (
    <div className="space-y-4">
      <section className="bg-white rounded-xl border border-slate-200 p-4" aria-label="Today">
        <p className="text-xs text-slate-500">Today</p>
        <p className="text-lg font-semibold">{settings.today_hijri}</p>
        <p className="text-sm text-slate-600">{gregorianLabel(todayIso())}</p>
      </section>
      {next ? (
        <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-1" aria-label="Your next Zakat date">
          <p className="text-xs text-slate-500">Your next Zakat date</p>
          <p className="text-lg font-semibold">{next.hijri}</p>
          <p className="text-sm text-slate-600">{gregorianLabel(next.gregorian)}</p>
          {next.shortened && <p className="text-xs text-slate-500">That month has 29 days this year, so the 29th is used. Your date stays the 30th.</p>}
          {next.approximate && <p className="text-xs text-slate-500">Approximate: outside the Umm al-Qura tables, worked out with the fixed arithmetic calendar.</p>}
          <button type="button" onClick={onOpenSettings} className="text-sm text-emerald-700 underline">Change your Zakat date</button>
        </section>
      ) : (
        <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-3" aria-label="Get started">
          <h2 className="font-semibold">Start with your Zakat date</h2>
          <ul className="text-sm text-slate-600 space-y-1.5">
            <li><span className="font-medium text-slate-800">Hawl:</span> Zakat is due on wealth you have held for a full Hijri (lunar) year. Your Zakat date is the day you first had nisab, or a fixed date you choose.</li>
            <li><span className="font-medium text-slate-800">Nisab:</span> the least wealth on which Zakat is due, set by the value of a fixed weight of gold or silver.</li>
          </ul>
          <button type="button" onClick={onOpenSettings}
            className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white text-sm rounded-lg">
            Set your Zakat date
          </button>
        </section>
      )}
      <Disclaimer />
    </div>
  )
}
