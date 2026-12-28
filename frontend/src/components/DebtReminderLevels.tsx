import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useOrgKey } from '@/lib/store'
import { wwApi, type DebtSettings } from '@/lib/api'
import { errorText } from '@/lib/errors'
import { LEVEL_NAMES, PLACEHOLDERS, STOP_LINE, footerLine, levelRows, levelsProblem, settingsBody, type LevelRow } from '@/lib/debt'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white'
const num = `${field} w-16 text-right`
const primary = 'px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm rounded-lg'
const PREVIEW_DELAY_MS = 400

/** The organisation's reminder levels: when each starts, how often it repeats, how many at most, and
 * each level's email wording with a preview. The stop line and footer are added by CountPanda. */
export function DebtReminderLevels() {
  const k = useOrgKey()
  const q = useQuery({ queryKey: k('debt-settings'), queryFn: wwApi.debtSettings })
  if (q.isError) return <p className="text-sm text-rose-600">{errorText(q.error, 'Could not load the reminder levels.')}</p>
  if (!q.data) return <p className="text-sm text-slate-500">Loading reminder levels…</p>
  return <Editor key={JSON.stringify(q.data)} saved={q.data} />
}

function Editor({ saved }: { saved: DebtSettings }) {
  const qc = useQueryClient()
  const k = useOrgKey()
  const [headsUp, setHeadsUp] = useState(saved.heads_up)
  const [rows, setRows] = useState<LevelRow[]>(() => levelRows(saved.levels))
  const [shown, setShown] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const set = (i: number, patch: Partial<LevelRow>) => setRows((xs) => xs.map((r, j) => (j === i ? { ...r, ...patch } : r)))
  const problem = levelsProblem(rows)
  const save = useMutation({
    mutationFn: () => wwApi.saveDebtSettings(settingsBody(headsUp, rows, saved.levels)),
    onSuccess: (r) => { setError(null); qc.setQueryData(k('debt-settings'), r) },
    onError: (e) => setError(errorText(e, 'Could not save the reminder levels.')),
  })

  // the preview follows the wording a moment after typing stops
  const row = rows[shown]
  const [asked, setAsked] = useState({ level: shown, subject: row.subject, body: row.body })
  useEffect(() => {
    const t = setTimeout(() => setAsked({ level: shown, subject: row.subject, body: row.body }), PREVIEW_DELAY_MS)
    return () => clearTimeout(t)
  }, [shown, row.subject, row.body])
  const preview = useQuery({
    queryKey: k('debt-preview', asked),
    queryFn: () => wwApi.previewDebtEmail({ level: asked.level, subject: asked.subject.trim() || null, body: asked.body.trim() || null }),
  })
  const yourName = preview.data?.your_name ?? '{your name}'

  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 mb-3 text-sm space-y-3" role="group" aria-label="Reminder levels">
      <div>
        <p className="font-medium">Reminder levels</p>
        <p className="text-xs text-slate-600">
          For every account that sends reminders to someone who owes you. The level climbs with how late the oldest unpaid charge is;
          each account can be held, raised or paused on its own.
        </p>
      </div>
      <label className="flex items-center gap-2">
        <input aria-label="Send a heads-up before the due date" type="checkbox" checked={headsUp} onChange={(e) => setHeadsUp(e.target.checked)} />
        Send a heads-up before the due date
      </label>
      <div className="overflow-x-auto">
        <table className="text-xs">
          <thead>
            <tr className="text-left text-slate-500"><th className="p-1">Level</th><th className="p-1">Starts</th><th className="p-1">Repeats</th><th className="p-1">At most</th></tr>
          </thead>
          <tbody>
            {rows.map((r, i) => {
              const name = LEVEL_NAMES[i]
              return (
                <tr key={name} className={`border-t border-slate-200 ${i === 0 && !headsUp ? 'opacity-50' : ''}`}>
                  <td className="p-1 whitespace-nowrap">{i} {name}</td>
                  <td className="p-1 whitespace-nowrap">
                    <input aria-label={`${name} starts`} inputMode="numeric" value={r.start} onChange={(e) => set(i, { start: e.target.value })} className={num} />
                    {' '}{i === 0 ? 'days before due' : 'days late'}
                  </td>
                  <td className="p-1 whitespace-nowrap">
                    {i === 0 ? <span className="text-slate-500">and on the due day</span> : (
                      <>every <input aria-label={`${name} repeats every`} inputMode="numeric" value={r.every} onChange={(e) => set(i, { every: e.target.value })} className={num} /> days</>
                    )}
                  </td>
                  <td className="p-1 whitespace-nowrap">
                    <input aria-label={`${name} at most`} inputMode="numeric" value={r.max} placeholder={i === 0 ? '2' : 'no limit'} onChange={(e) => set(i, { max: e.target.value })} className={`${num} w-20`} />
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-slate-500">When Final has sent its most, reminders end for that debt and the person who switched them on is told in their morning email.</p>

      <div className="space-y-2">
        <label className="flex flex-wrap items-center gap-2">
          <span className="text-xs text-slate-600">Wording for</span>
          <select aria-label="Wording for" value={String(shown)} onChange={(e) => setShown(Number(e.target.value))} className={field}>
            {LEVEL_NAMES.map((name, i) => <option key={name} value={String(i)}>Level {i} ({name})</option>)}
          </select>
        </label>
        <input aria-label="Subject" value={row.subject} maxLength={150} onChange={(e) => set(shown, { subject: e.target.value })} placeholder="Subject (empty: CountPanda's wording)" className={`${field} w-full`} />
        <textarea aria-label="Message" value={row.body} maxLength={4000} rows={8} onChange={(e) => set(shown, { body: e.target.value })} placeholder="Message (empty: CountPanda's wording)" className={`${field} w-full font-mono text-xs`} />
        <p className="text-xs text-slate-500">
          You can use: {PLACEHOLDERS.map((p) => <code key={p} className="mr-1.5">{p}</code>)}. Links are removed from what is sent.
        </p>
        <div aria-label="Added to every email" className="text-xs text-slate-400 bg-slate-100 border border-slate-200 rounded-lg px-2 py-1.5 select-none">
          <p>Added under every email; it can't be changed:</p>
          <p>{STOP_LINE}</p>
          <p>{footerLine(yourName)}</p>
        </div>
        <div aria-label="Preview" className="rounded-lg border border-slate-200 bg-white p-2 text-xs space-y-1">
          <p className="text-slate-500">Preview with sample values</p>
          {preview.isError ? (
            <p className="text-rose-600">{errorText(preview.error, 'Could not make the preview.')}</p>
          ) : preview.data ? (
            <>
              <p className="font-medium">{preview.data.subject}</p>
              <p className="whitespace-pre-wrap">{preview.data.body}</p>
            </>
          ) : (
            <p className="text-slate-500">Loading…</p>
          )}
        </div>
      </div>

      {problem && <p className="text-xs text-slate-500" role="status">{problem}</p>}
      {error && <p className="text-xs text-rose-600" role="alert">{error}</p>}
      <div className="flex items-center justify-end gap-2">
        <button type="button" className={primary} disabled={problem !== null || save.isPending} onClick={() => save.mutate()}>Save reminder levels</button>
      </div>
    </div>
  )
}
