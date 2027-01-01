import { useEffect, useRef } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { wwApi, type Me } from '@/lib/api'
import { errorText } from '@/lib/errors'
import { useSession } from '@/lib/store'

const FALLBACK_ZONES = [
  'UTC', 'Africa/Accra', 'Africa/Lagos', 'Africa/Nairobi', 'America/New_York', 'America/Chicago',
  'America/Los_Angeles', 'Asia/Dubai', 'Asia/Kolkata', 'Asia/Singapore', 'Australia/Sydney',
  'Europe/Berlin', 'Europe/London',
]

/** The zone this browser is in, as an IANA name ("Asia/Kolkata"); "UTC" when it can't tell. */
export function browserTimeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  } catch {
    return 'UTC'
  }
}

function allZones(current: string | null | undefined): string[] {
  let zones: string[]
  try {
    const supported = (Intl as { supportedValuesOf?: (key: string) => string[] }).supportedValuesOf
    zones = supported ? supported('timeZone') : FALLBACK_ZONES
  } catch {
    zones = FALLBACK_ZONES
  }
  // browsers list some zones by older names (Asia/Calcutta); the common current names are always offered
  const set = new Set([...zones, ...FALLBACK_ZONES])
  if (current) set.add(current)
  return [...set].sort()
}

function useMe() {
  const viewing = useSession((s) => s.viewingAs)
  const sub = useSession((s) => s.claims?.sub)
  return { key: ['me', sub] as const, q: useQuery({ queryKey: ['me', sub], queryFn: wwApi.me, enabled: !viewing }) }
}

/** Profile: the time zone alerts use (9 am there). */
export function TimeZoneSetting() {
  const { key, q } = useMe()
  const qc = useQueryClient()
  const save = useMutation({
    mutationFn: (tz: string) => wwApi.setTimeZone(tz),
    onSuccess: (r) => qc.setQueryData(key, (old: Me | undefined) => ({ ...(old ?? r), time_zone: r.time_zone })),
  })
  if (!q.data) return null
  const current = q.data.time_zone ?? ''
  return (
    <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-2" aria-label="Time zone">
      <h2 className="font-semibold">Time zone</h2>
      <label className="text-sm flex flex-wrap items-center gap-2">
        Time zone
        <select
          aria-label="Time zone"
          className="text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white"
          value={current}
          onChange={(e) => save.mutate(e.target.value)}
        >
          {!current && <option value="">Not set</option>}
          {allZones(current).map((z) => <option key={z} value={z}>{z.replace(/_/g, ' ')}</option>)}
        </select>
      </label>
      <p className="text-xs text-slate-500">Alerts arrive at 9 am in this time zone.</p>
      {save.isError && <p className="text-xs text-rose-700" role="alert">{errorText(save.error, 'Could not save. Try again.')}</p>}
      {save.isSuccess && <span className="text-xs text-emerald-700">Saved</span>}
    </section>
  )
}

let savedThisPage = false

/** Once after sign-in: when no time zone is saved yet, save this browser's, so alerts come at 9 am local
 *  time rather than 9 am UTC. Never overwrites a zone already set; a failure is silent. */
export function SaveBrowserTimeZone() {
  const { key, q } = useMe()
  const qc = useQueryClient()
  const tried = useRef(false)
  useEffect(() => {
    if (!q.data || q.data.time_zone || tried.current || savedThisPage) return
    tried.current = true
    savedThisPage = true
    wwApi.setTimeZone(browserTimeZone())
      .then((r) => qc.setQueryData(key, (old: Me | undefined) => ({ ...(old ?? r), time_zone: r.time_zone })))
      .catch(() => { savedThisPage = false })
  }, [q.data, qc, key])
  return null
}

/** For tests: forget that this page already saved the zone. */
export function resetBrowserZoneSave() { savedThisPage = false }
