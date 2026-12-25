import { useState } from 'react'
import { inviteText } from '@/lib/whatsapp'
import { WhatsAppShare } from '@/components/WhatsAppShare'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { wwApi, type AccessLevel, type Member, type MemberAccessUpdate } from '@/lib/api'
import { ACCESS_LEVELS } from '@/lib/access'
import { useOrgKey } from '@/lib/store'

const CONSOLE_URL = import.meta.env.VITE_AUTHYANTRA_CONSOLE_URL as string | undefined

function errorDetail(err: unknown): string {
  const e = err as { response?: { data?: { detail?: unknown } }; message?: string }
  const d = e.response?.data?.detail
  if (typeof d === 'string') return d
  if (d) return JSON.stringify(d)
  return e.message ?? 'Request failed'
}

export function Members() {
  const qc = useQueryClient()
  const k = useOrgKey()
  const members = useQuery({ queryKey: k('members'), queryFn: wwApi.listMembers })
  const projects = useQuery({ queryKey: k('projects'), queryFn: wwApi.listProjects })
  const [error, setError] = useState<string | null>(null)

  const update = useMutation({
    mutationFn: ({ sub, body }: { sub: string; body: MemberAccessUpdate }) => wwApi.updateMemberAccess(sub, body),
    onSuccess: (m) => {
      setError(null)
      qc.setQueryData<Member[]>(k('members'), (old) => old?.map((x) => (x.sub === m.sub ? m : x)))
    },
    onError: (err) => setError(errorDetail(err)),
  })

  if (members.isLoading) return <p className="text-sm text-slate-500">Loading members…</p>
  if (members.isError) return <p className="text-sm text-red-600">{errorDetail(members.error)}</p>

  const rows = members.data ?? []
  const manageUrl = rows[0]?.manage_url ?? CONSOLE_URL

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-4">
      <div className="flex items-center justify-between mb-3 flex-wrap gap-2">
        <h2 className="text-base font-semibold">Members</h2>
        {manageUrl && (
          <a href={manageUrl} className="text-sm text-emerald-700 hover:underline">
            Manage members &amp; roles in authYantra →
          </a>
        )}
      </div>
      {error && <p className="text-sm text-red-600 mb-2">{error}</p>}
      <InviteForm projects={projects.data ?? []} onSent={() => void qc.invalidateQueries({ queryKey: k('members') })} />
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-slate-500 border-b border-slate-200">
              <th className="py-2 pr-3">Member</th>
              <th className="py-2 pr-3">Role</th>
              {projects.data?.map((p) => (
                <th key={p.id} className="py-2 pr-3 font-medium">{p.name}</th>
              ))}
              <th className="py-2" title="Full (secondary) amounts by default, in every project without its own setting. Only works for roles that allow it, such as admin or auditor.">Full amounts (default)</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((m) => {
              const fullAccess = m.org_role === 'owner' || m.org_role === 'admin'
              const locked = update.isPending
              return (
                <tr key={m.sub} className="border-b border-slate-100">
                  <td className="py-2 pr-3">
                    <div className="font-medium">{m.display_name ?? m.email ?? m.sub}</div>
                    {m.display_name && m.email && <div className="text-xs text-slate-500">{m.email}</div>}
                    {!m.has_signed_in && (
                      <span
                        className="inline-block mt-0.5 text-xs bg-amber-100 text-amber-800 rounded px-1.5 py-0.5"
                        title="The access you set here applies when they first open CountPanda in this organization."
                      >
                        has not opened CountPanda yet: access applies on their first visit
                      </span>
                    )}
                  </td>
                  <td className="py-2 pr-3 capitalize">{m.org_role ?? '—'}</td>
                  {projects.data?.map((p) => {
                    const grant = m.project_access.find((a) => a.project_id === p.id)
                    const level = grant?.access_level ?? 'none'
                    const override = grant?.can_view_shadow ?? null
                    const who = m.display_name ?? m.email ?? m.sub
                    // both fields go together: the server replaces the whole grant for a project
                    const save = (access_level: AccessLevel, can_view_shadow: boolean | null) =>
                      update.mutate({ sub: m.sub, body: { project_access: [{ project_id: p.id, access_level, can_view_shadow }] } })
                    const seesProject = fullAccess || level !== 'none'
                    return (
                      <td key={p.id} className="py-2 pr-3 align-top">
                        {m.org_role === 'owner' ? (
                          <span className="text-xs text-slate-500" title="owners see everything">All access</span>
                        ) : (
                          <div className="flex flex-col gap-1 items-start">
                            {fullAccess ? (
                              <span className="text-xs text-slate-500" title="admins see all projects">All access</span>
                            ) : (
                              <select
                                value={level}
                                disabled={locked}
                                aria-label={`Access to ${p.name} for ${who}`}
                                title={ACCESS_LEVELS.find((l) => l.value === level)?.hint}
                                onChange={(e) => {
                                  const next = e.target.value as AccessLevel
                                  save(next, next === 'none' ? null : override)
                                }}
                                className="text-xs border border-slate-300 rounded-lg px-1.5 py-1 bg-white"
                              >
                                {ACCESS_LEVELS.map((l) => (
                                  <option key={l.value} value={l.value}>{l.label}</option>
                                ))}
                              </select>
                            )}
                            {m.has_signed_in && seesProject && (
                              <select
                                value={override === null ? 'default' : override ? 'full' : 'limited'}
                                disabled={locked}
                                aria-label={`Full amounts in ${p.name} for ${who}`}
                                title="Full (secondary) amounts in this project. Only works for roles that allow it."
                                onChange={(e) => {
                                  const v = e.target.value
                                  save(level, v === 'default' ? null : v === 'full')
                                }}
                                className={`text-xs border rounded-lg px-1.5 py-1 bg-white ${override === null ? 'border-slate-200 text-slate-500' : 'border-slate-300'}`}
                              >
                                <option value="default">Amounts: as default ({m.can_view_shadow ? 'full' : 'limited'})</option>
                                <option value="full">Amounts: full</option>
                                <option value="limited">Amounts: limited</option>
                              </select>
                            )}
                          </div>
                        )}
                      </td>
                    )
                  })}
                  <td className="py-2">
                    <input
                      type="checkbox"
                      checked={m.can_view_shadow}
                      disabled={locked || m.org_role === 'owner'}
                      aria-label={`Full amounts for ${m.display_name ?? m.email ?? m.sub}`}
                      onChange={(e) => update.mutate({ sub: m.sub, body: { can_view_shadow: e.target.checked } })}
                    />
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}

/** Invite by email with the role and project access decided up front; authYantra sends the email. */
function InviteForm({ projects, onSent }: { projects: { id: string; name: string }[]; onSent: () => void }) {
  const roles = useQuery({ queryKey: ['member-roles'], queryFn: wwApi.memberRoles, staleTime: 60_000 })
  const [open, setOpen] = useState(false)
  const [email, setEmail] = useState('')
  const [role, setRole] = useState('member')
  const [levels, setLevels] = useState<Record<string, AccessLevel>>({})
  const [full, setFull] = useState(false)
  const [message, setMessage] = useState<{ ok: boolean; text: string; share?: string } | null>(null)
  const send = useMutation({
    mutationFn: () => wwApi.inviteMember({
      email: email.trim(), role, can_view_shadow: full,
      project_access: Object.entries(levels).filter(([, l]) => l !== 'none').map(([project_id, access_level]) => ({ project_id, access_level })),
    }),
    onSuccess: (r) => {
      setMessage({ ok: true, text: `Invitation sent to ${r.invited_email}. The access below applies when they first open CountPanda.`, share: inviteText('member', r.invited_email, window.location.origin) })
      setEmail(''); setLevels({}); setFull(false)
      onSent()
    },
    onError: (err) => setMessage({ ok: false, text: errorDetail(err) }),
  })

  if (!open) {
    return (
      <div className="mb-3">
        <button onClick={() => setOpen(true)} className="text-sm px-3 py-1.5 rounded-lg bg-emerald-600 text-white hover:bg-emerald-700">Invite a person</button>
      </div>
    )
  }
  return (
    <div className="mb-4 border border-emerald-200 bg-emerald-50/40 rounded-xl p-3 space-y-3">
      <div className="flex flex-wrap gap-2 items-end">
        <label className="text-xs text-slate-600">Email
          <input type="email" value={email} onChange={(e) => { setEmail(e.target.value); setMessage(null) }}
            placeholder="name@example.com" className="block mt-1 text-sm border border-slate-300 rounded-lg px-2 py-1.5 w-64" />
        </label>
        <label className="text-xs text-slate-600">Role
          <select value={role} onChange={(e) => setRole(e.target.value)} aria-label="Role for the invitation"
            className="block mt-1 text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white capitalize">
            {(roles.data ?? [{ role: 'member', builtin: true }]).map((r) => <option key={r.role} value={r.role}>{r.role}</option>)}
          </select>
        </label>
      </div>
      {projects.length > 0 && !['admin'].includes(role) && (
        <>
        <div className="flex flex-wrap gap-3">
          {projects.map((p) => (
            <label key={p.id} className="text-xs text-slate-600">{p.name}
              <select value={levels[p.id] ?? 'none'} aria-label={`Invitation access to ${p.name}`}
                onChange={(e) => setLevels({ ...levels, [p.id]: e.target.value as AccessLevel })}
                className="block mt-1 text-xs border border-slate-300 rounded-lg px-1.5 py-1 bg-white">
                {ACCESS_LEVELS.map((l) => <option key={l.value} value={l.value}>{l.label}</option>)}
              </select>
            </label>
          ))}
        </div>
        <p className="text-xs text-slate-500">
          Someone who can't open every project sees an account, a spending or income category, or a payee only once it is used in a project they can open, or while nobody has used it yet. Until then, neither its name nor its currency is shown to them. They see the rules they made or last changed, and the rules that name nothing hidden from them.
        </p>
        </>
      )}
      <label className="flex items-center gap-2 text-xs text-slate-600">
        <input type="checkbox" checked={full} onChange={(e) => setFull(e.target.checked)} />
        Full amounts (only for roles that allow it, such as auditor)
      </label>
      {message && <p className={`text-sm ${message.ok ? 'text-emerald-700' : 'text-red-600'}`}>{message.text}</p>}
      {message?.share && <WhatsAppShare text={message.share} />}
      <div className="flex gap-2">
        <button disabled={!email.trim() || send.isPending} onClick={() => send.mutate()}
          className="text-sm px-3 py-1.5 rounded-lg bg-emerald-600 text-white hover:bg-emerald-700 disabled:opacity-60">Send invitation</button>
        <button onClick={() => { setOpen(false); setMessage(null) }} className="text-sm px-3 py-1.5 rounded-lg border border-slate-300 text-slate-700">Close</button>
      </div>
    </div>
  )
}
