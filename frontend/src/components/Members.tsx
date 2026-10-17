import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { wwApi, type Member, type MemberAccessUpdate } from '@/lib/api'
import { useSession } from '@/lib/store'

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
  const orgId = useSession((s) => s.orgId)
  const members = useQuery({ queryKey: ['members', orgId], queryFn: wwApi.listMembers })
  const projects = useQuery({ queryKey: ['projects', orgId], queryFn: wwApi.listProjects })
  const [error, setError] = useState<string | null>(null)

  const update = useMutation({
    mutationFn: ({ sub, body }: { sub: string; body: MemberAccessUpdate }) => wwApi.updateMemberAccess(sub, body),
    onSuccess: (m) => {
      setError(null)
      qc.setQueryData<Member[]>(['members', orgId], (old) => old?.map((x) => (x.sub === m.sub ? m : x)))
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
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-slate-500 border-b border-slate-200">
              <th className="py-2 pr-3">Member</th>
              <th className="py-2 pr-3">Role</th>
              {projects.data?.map((p) => (
                <th key={p.id} className="py-2 pr-3 font-medium">{p.name}</th>
              ))}
              <th className="py-2">Shadow</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((m) => {
              const fullAccess = m.org_role === 'owner' || m.org_role === 'admin'
              const locked = !m.has_signed_in || update.isPending
              return (
                <tr key={m.sub} className="border-b border-slate-100">
                  <td className="py-2 pr-3">
                    <div className="font-medium">{m.display_name ?? m.email ?? m.sub}</div>
                    {m.display_name && m.email && <div className="text-xs text-slate-500">{m.email}</div>}
                    {!m.has_signed_in && (
                      <span className="inline-block mt-0.5 text-xs bg-amber-100 text-amber-800 rounded px-1.5 py-0.5">
                        not signed in yet
                      </span>
                    )}
                  </td>
                  <td className="py-2 pr-3 capitalize">{m.org_role ?? '—'}</td>
                  {projects.data?.map((p) => {
                    const level = m.project_access.find((a) => a.project_id === p.id)?.access_level ?? 'none'
                    const checked = fullAccess || level !== 'none'
                    return (
                      <td key={p.id} className="py-2 pr-3">
                        <input
                          type="checkbox"
                          checked={checked}
                          disabled={locked || fullAccess}
                          title={fullAccess ? 'owners and admins see all projects' : undefined}
                          onChange={(e) =>
                            update.mutate({
                              sub: m.sub,
                              body: { project_access: [{ project_id: p.id, access_level: e.target.checked ? 'viewer' : 'none' }] },
                            })
                          }
                        />
                      </td>
                    )
                  })}
                  <td className="py-2">
                    <input
                      type="checkbox"
                      checked={m.can_view_shadow}
                      disabled={locked}
                      aria-label={`Shadow visibility for ${m.display_name ?? m.email ?? m.sub}`}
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
