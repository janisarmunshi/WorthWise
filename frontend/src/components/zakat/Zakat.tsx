import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { wwApi } from '@/lib/api'
import { useOrgKey } from '@/lib/store'
import { ZakatDashboard } from '@/components/zakat/ZakatDashboard'
import { ZakatSettingsForm } from '@/components/zakat/ZakatSettings'

const SECTIONS = [
  { key: 'dashboard', label: 'Dashboard' },
  { key: 'settings', label: 'Settings' },
] as const
type Section = (typeof SECTIONS)[number]['key']

/** Zakat Manager: your own, private Zakat records. Only you see this tab, and only while it is switched on. */
export function Zakat() {
  const k = useOrgKey()
  const KEY = k('zakat', 'settings')
  const [section, setSection] = useState<Section>('dashboard')
  const q = useQuery({ queryKey: KEY, queryFn: wwApi.getZakatSettings })
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-xl font-semibold">Zakat</h1>
        <div className="flex gap-1" role="tablist" aria-label="Zakat sections">
          {SECTIONS.map((s) => (
            <button key={s.key} type="button" role="tab" aria-selected={section === s.key} onClick={() => setSection(s.key)}
              className={`px-3 py-1.5 text-sm rounded-lg ${section === s.key ? 'bg-emerald-600 text-white' : 'text-slate-600 hover:bg-slate-100'}`}>
              {s.label}
            </button>
          ))}
        </div>
      </div>
      <p className="text-xs text-slate-500">Only you see this.</p>
      {q.isError && <p className="text-sm text-rose-700" role="alert">Could not load your Zakat settings. Try again.</p>}
      {q.data && (section === 'dashboard'
        ? <ZakatDashboard settings={q.data} onOpenSettings={() => setSection('settings')} />
        : <ZakatSettingsForm settings={q.data} settingsKey={KEY} />)}
    </div>
  )
}
