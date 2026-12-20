import { useState } from 'react'
import { inviteText } from '@/lib/whatsapp'
import { WhatsAppShare } from '@/components/WhatsAppShare'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { wwApi } from '@/lib/api'
import { INACTIVITY_CHOICES, WAIT_CHOICES, ownerStatus, pickerProjects, projectLabel, scopeText } from '@/lib/nominee'
import { useOrgKey } from '@/lib/store'

function detail(err: unknown): string {
  const d = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d)) return d.map((x: { msg?: string }) => x.msg ?? '').join(' ')
  return 'Something went wrong. Try again.'
}

interface Scope { all: boolean; ids: string[] }

/** All projects, or a chosen few. */
function ScopePicker({ name, scope, onChange, projects }: {
  name: string; scope: Scope; onChange: (s: Scope) => void; projects: { id: string; name: string }[]
}) {
  const toggle = (id: string) =>
    onChange({ ...scope, ids: scope.ids.includes(id) ? scope.ids.filter((x) => x !== id) : [...scope.ids, id] })
  return (
    <fieldset className="text-xs text-slate-600 space-y-1">
      <legend>Projects they can see</legend>
      <div className="flex gap-4">
        <label className="flex items-center gap-1.5">
          <input type="radio" name={name} checked={scope.all} onChange={() => onChange({ ...scope, all: true })} /> All projects
        </label>
        <label className="flex items-center gap-1.5">
          <input type="radio" name={name} checked={!scope.all} onChange={() => onChange({ ...scope, all: false })} /> Chosen projects
        </label>
      </div>
      {!scope.all && (
        <div className="flex flex-wrap gap-x-4 gap-y-1 pl-1">
          {projects.length === 0 && <span className="text-slate-400">You have no projects yet.</span>}
          {projects.map((p) => (
            <label key={p.id} className="flex items-center gap-1.5">
              <input type="checkbox" checked={scope.ids.includes(p.id)} onChange={() => toggle(p.id)} /> {p.name}
            </label>
          ))}
        </div>
      )}
    </fieldset>
  )
}

/** Owners name the people who can reach the books read-only if something happens to them. */
export function Nominees() {
  const qc = useQueryClient()
  const k = useOrgKey()
  const list = useQuery({ queryKey: ['nominees'], queryFn: wwApi.listNominees })
  const projectsQ = useQuery({ queryKey: k('projects'), queryFn: wwApi.listProjects })
  const projects = projectsQ.data ?? []
  const [scope, setScope] = useState<Scope>({ all: true, ids: [] })
  const [editing, setEditing] = useState<{ id: string; scope: Scope } | null>(null)
  const [email, setEmail] = useState('')
  const [wait, setWait] = useState(7)
  const [inactive, setInactive] = useState<number | null>(null)
  const [tellNow, setTellNow] = useState(true)
  const [msg, setMsg] = useState<{ ok: boolean; text: string; share?: string } | null>(null)
  const refresh = () => void qc.invalidateQueries({ queryKey: ['nominees'] })
  const add = useMutation({
    mutationFn: () => wwApi.addNominee({ email: email.trim(), wait_days: wait, inactivity_days: inactive, all_projects: scope.all, project_ids: scope.all ? [] : scope.ids, notify_now: tellNow }),
    onSuccess: (n) => {
      // a WhatsApp nudge only once they have been emailed: a silent nomination stays silent
      setMsg(n.notified
        ? { ok: true, text: `We emailed ${n.email} a link to accept.`, share: inviteText('nominee', n.email, window.location.origin) }
        : { ok: true, text: `${n.email} is named. We will not tell them unless you are away for ${n.inactivity_days} days.` })
      setEmail(''); setScope({ all: true, ids: [] }); setTellNow(true); refresh()
    },
    onError: (e) => setMsg({ ok: false, text: detail(e) }),
  })
  const tell = useMutation({
    mutationFn: wwApi.notifyNominee,
    onSuccess: (n) => { setMsg({ ok: true, text: `We emailed ${n.email} a link to accept.`, share: inviteText('nominee', n.email, window.location.origin) }); refresh() },
    onError: (e) => setMsg({ ok: false, text: detail(e) }),
  })
  const silentWithoutTimer = !tellNow && inactive === null
  const save = useMutation({
    mutationFn: () => wwApi.updateNominee(editing!.id, { all_projects: editing!.scope.all, project_ids: editing!.scope.all ? [] : editing!.scope.ids }),
    onSuccess: () => { setEditing(null); refresh() },
    onError: (e) => setMsg({ ok: false, text: detail(e) }),
  })
  const noneChosen = !scope.all && scope.ids.length === 0
  const refuse = useMutation({ mutationFn: wwApi.refuseNominee, onSuccess: refresh, onError: (e) => setMsg({ ok: false, text: detail(e) }) })
  const remove = useMutation({ mutationFn: wwApi.removeNominee, onSuccess: refresh, onError: (e) => setMsg({ ok: false, text: detail(e) }) })

  return (
    <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-3" aria-label="Nominees">
      <h2 className="font-semibold">Nominees</h2>
      <p className="text-xs text-slate-500">
        A nominee can ask for read-only access to the projects you choose, or all of them, with full amounts and the vault items there, if something happens to you.
        You are emailed when they ask, and access opens only after the waiting period you choose, unless you refuse.
      </p>
      <p className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-2.5 py-1.5">
        This is not a will. A nominee here can only see your records; it gives them no right to your money or property.
        Who inherits is decided by law, your will, and the nominations you register with each bank, fund or insurer.
      </p>
      <p className="text-xs text-slate-500">Vault items and instruments without a project go only to all-projects nominees.</p>
      {(list.data ?? []).length > 0 && (
        <ul className="divide-y divide-slate-100">
          {list.data!.map((n) => (
            <li key={n.id} className="py-2 flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="text-sm font-medium">{n.email}</div>
                <div className="text-xs text-slate-500">{ownerStatus(n)}</div>
                <div className="text-xs text-slate-500">{scopeText(n.all_projects, n.projects.map(projectLabel))}</div>
                <div className="text-xs text-slate-400">
                  Waits {n.wait_days} day{n.wait_days === 1 ? '' : 's'}{n.inactivity_days ? `; opens after ${n.inactivity_days} days without you` : ''}
                </div>
                {editing?.id === n.id && (
                  <div className="mt-2 space-y-2">
                    <ScopePicker name={`scope-${n.id}`} scope={editing.scope} projects={pickerProjects(projects, n.projects)}
                      onChange={(s) => setEditing({ id: n.id, scope: s })} />
                    <div className="flex gap-2">
                      <button type="button" disabled={(!editing.scope.all && editing.scope.ids.length === 0) || save.isPending} onClick={() => save.mutate()}
                        className="text-xs px-2.5 py-1 rounded-lg bg-emerald-600 text-white hover:bg-emerald-700 disabled:opacity-60">Save</button>
                      <button type="button" onClick={() => setEditing(null)} className="text-xs px-2.5 py-1 rounded-lg border border-slate-300 text-slate-700 hover:bg-slate-50">Cancel</button>
                    </div>
                  </div>
                )}
              </div>
              <div className="flex gap-2">
                {!n.notified && (
                  <button type="button" disabled={tell.isPending} onClick={() => tell.mutate(n.id)}
                    className="text-xs px-2.5 py-1 rounded-lg border border-emerald-300 text-emerald-800 hover:bg-emerald-50 disabled:opacity-60">Tell them now</button>
                )}
                {editing?.id !== n.id && (
                  <button type="button" onClick={() => setEditing({ id: n.id, scope: { all: n.all_projects, ids: n.projects.map((p) => p.id) } })}
                    className="text-xs px-2.5 py-1 rounded-lg border border-slate-300 text-slate-700 hover:bg-slate-50">Edit</button>
                )}
                {(n.status === 'requested' || n.status === 'open') && (
                  <button type="button" onClick={() => refuse.mutate(n.id)} className="text-xs px-2.5 py-1 rounded-lg bg-rose-600 text-white hover:bg-rose-700">
                    {n.status === 'open' ? 'Close access' : 'Refuse'}
                  </button>
                )}
                <button type="button" onClick={() => remove.mutate(n.id)} className="text-xs px-2.5 py-1 rounded-lg border border-slate-300 text-slate-700 hover:bg-slate-50">Remove</button>
              </div>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap items-end gap-2 border-t border-slate-100 pt-3">
        <label className="text-xs text-slate-600">Nominee&apos;s email
          <input type="email" value={email} onChange={(e) => { setEmail(e.target.value); setMsg(null) }} placeholder="name@example.com"
            className="block mt-1 text-sm border border-slate-300 rounded-lg px-2 py-1.5 w-60" />
        </label>
        <label className="text-xs text-slate-600">Waiting period
          <select value={wait} onChange={(e) => setWait(Number(e.target.value))} className="block mt-1 text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white">
            {WAIT_CHOICES.map((d) => <option key={d} value={d}>{d} day{d === 1 ? '' : 's'}</option>)}
          </select>
        </label>
        <label className="text-xs text-slate-600">Also open if I am away for
          <select value={inactive ?? ''} onChange={(e) => setInactive(e.target.value ? Number(e.target.value) : null)}
            className="block mt-1 text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white">
            <option value="">Never</option>
            {INACTIVITY_CHOICES.map((d) => <option key={d} value={d}>{d} days</option>)}
          </select>
        </label>
        <div className="basis-full">
          <ScopePicker name="scope-new" scope={scope} projects={projects} onChange={setScope} />
        </div>
        <div className="basis-full text-xs text-slate-600 space-y-1">
          <label className="flex items-center gap-1.5">
            <input type="checkbox" checked={tellNow} onChange={(e) => setTellNow(e.target.checked)} />
            Email them now so they can accept
          </label>
          {!tellNow && (
            <p className={silentWithoutTimer ? 'text-rose-600' : 'text-slate-500'}>
              {silentWithoutTimer
                ? 'Choose "Also open if I am away for": that is when they will be told.'
                : `They will not know they are named until you have been away for ${inactive} days. Then we email them, and tell you.`}
            </p>
          )}
        </div>
        <button type="button" disabled={!email.trim() || noneChosen || silentWithoutTimer || add.isPending} onClick={() => add.mutate()}
          className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white text-sm rounded-lg disabled:opacity-60">
          Add nominee
        </button>
      </div>
      {msg && <p className={`text-sm ${msg.ok ? 'text-emerald-700' : 'text-rose-600'}`}>{msg.text}</p>}
      {msg?.share && <WhatsAppShare text={msg.share} />}
    </section>
  )
}
