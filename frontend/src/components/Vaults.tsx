import { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useOrgKey, useSession } from '@/lib/store'
import { vaultAccess } from '@/lib/permissions'
import { wwApi, type Vault } from '@/lib/api'
import { startLogin } from '@/lib/auth'

/** One entry: the secret stays hidden until asked for, then hides itself again. */
function VaultRow({ v, canManage, onDeleted }: { v: Vault; canManage: boolean; onDeleted: () => void }) {
  const [shown, setShown] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [confirm, setConfirm] = useState(false)
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  useEffect(() => () => { if (timer.current) clearTimeout(timer.current) }, [])
  const reveal = useMutation({
    mutationFn: () => wwApi.revealVault(v.id),
    onSuccess: (r) => {
      setError(null)
      setShown(r.value)
      if (timer.current) clearTimeout(timer.current)
      timer.current = setTimeout(() => setShown(null), 30_000)
    },
    onError: (err) => {
      const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
      if (detail === 'confirm_password') { setError(null); setConfirm(true); return }
      setError('Could not reveal the secret.')
    },
  })
  const remove = useMutation({ mutationFn: () => wwApi.deleteVault(v.id), onSuccess: onDeleted, onError: () => setError('Could not remove it.') })
  return (
    <div className="border border-slate-100 rounded-lg p-3">
      <div className="flex items-center justify-between">
        <span className="font-medium text-sm">{v.name}</span>
        <span className="text-[10px] px-2 py-0.5 rounded bg-emerald-50 text-emerald-700">{v.kind}</span>
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-2 text-sm">
        <code aria-label={`Secret for ${v.name}`} className="font-mono break-all">{shown ?? v.value}</code>
        {shown === null ? (
          <button type="button" className="text-xs text-emerald-700 disabled:opacity-40" disabled={reveal.isPending} onClick={() => reveal.mutate()}>Reveal</button>
        ) : (
          <>
            <button type="button" className="text-xs text-slate-600" onClick={() => void navigator.clipboard?.writeText(shown)}>Copy</button>
            <button type="button" className="text-xs text-slate-600" onClick={() => setShown(null)}>Hide</button>
          </>
        )}
        {canManage && <button type="button" className="text-xs text-rose-600" onClick={() => { if (window.confirm(`Remove "${v.name}"?`)) remove.mutate() }}>Remove</button>}
      </div>
      <p className="text-[11px] text-slate-400 mt-0.5">Each reveal is recorded in the activity log.</p>
      {confirm && (
        <div className="mt-2 rounded-lg bg-amber-50 border border-amber-200 p-2 text-xs text-amber-900 flex flex-wrap items-center gap-2" role="status">
          <span>For your safety, confirm your password to see vault items. After that they open for 10 minutes.</span>
          <button type="button" onClick={() => void startLogin({ reauth: true, returnTo: window.location.pathname })}
            className="px-2.5 py-1 rounded-lg bg-emerald-600 text-white hover:bg-emerald-700">Confirm password</button>
        </div>
      )}
      {error && <p className="text-xs text-rose-600" role="alert">{error}</p>}
      <div className="text-[11px] text-slate-500 mt-1">{v.details && Object.keys(v.details).length ? JSON.stringify(v.details) : ''}</div>
      <div className="text-[11px] text-slate-500 mt-1">{v.notes ?? ''}</div>
    </div>
  )
}

export function Vaults() {
  const qc = useQueryClient()
  const k = useOrgKey()
  const { canRead, canManage } = vaultAccess(useSession((st) => st.permissions))
  const vaults = useQuery({ queryKey: k('vaults'), queryFn: wwApi.listVaults, enabled: canRead })
  const projects = useQuery({ queryKey: k('projects'), queryFn: wwApi.listProjects })

  const [projectId, setProjectId] = useState('')
  const [name, setName] = useState('Hosting access')
  const [kind, setKind] = useState('credential')
  const [value, setValue] = useState('secret-example')
  const [details, setDetails] = useState('{"provider":"DigitalOcean","url":"https://example.com"}')
  const [notes, setNotes] = useState('Credential')

  const create = useMutation({
    mutationFn: () => wwApi.createVault({
      project_id: projectId || null,
      name,
      kind,
      value,
      details: safeParse(details),
      notes,
    }),
    onSuccess: () => {
      setName('Hosting access')
      setKind('credential')
      setValue('secret-example')
      setDetails('{"provider":"DigitalOcean","url":"https://example.com"}')
      setNotes('Credential')
      qc.invalidateQueries({ queryKey: k('vaults') })
    },
  })

  const rows = useMemo(() => vaults.data ?? [], [vaults.data])

  if (!canRead) {
    return <p className="text-sm text-slate-500">You do not have access to the vault.</p>
  }

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      {canManage && (
      <section className="bg-white rounded-xl border border-slate-200 p-4">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold">New vault secret</h2>
          <span className="text-xs text-slate-500">secure</span>
        </div>
        <div className="mt-3 grid gap-2">
          <select value={projectId} onChange={(e) => setProjectId(e.target.value)} className="text-sm border border-slate-300 rounded-lg px-2 py-1.5">
            <option value="">Household-wide</option>
            {projects.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Name" className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
          <input value={kind} onChange={(e) => setKind(e.target.value)} placeholder="Kind" className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
          <textarea value={value} onChange={(e) => setValue(e.target.value)} rows={4} placeholder="Secret or credential" className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
          <textarea value={details} onChange={(e) => setDetails(e.target.value)} rows={4} placeholder="JSON details" className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
          <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={2} placeholder="Notes" className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
          <button onClick={() => create.mutate()} disabled={create.isPending} className="px-3 py-1.5 bg-emerald-600 text-white text-sm rounded-lg">
            Save secure note
          </button>
          {create.isError && <p className="text-sm text-red-600">Could not save the secret.</p>}
        </div>
      </section>
      )}

      <section className="bg-white rounded-xl border border-slate-200 p-4">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold">Vault</h2>
          <span className="text-sm text-slate-500">({rows.length})</span>
        </div>
        <div className="mt-3 space-y-2">
          {vaults.isError && <p className="text-sm text-red-600">Could not load the vault.</p>}
          {!vaults.isError && rows.length === 0 && <p className="text-sm text-slate-500">No vault entries yet.</p>}
          {rows.map((v) => (
            <VaultRow key={v.id} v={v} canManage={canManage} onDeleted={() => qc.invalidateQueries({ queryKey: k('vaults') })} />
          ))}
        </div>
      </section>
    </div>
  )
}

function safeParse(input: string): Record<string, unknown> {
  try {
    return JSON.parse(input) as Record<string, unknown>
  } catch {
    return { raw: input }
  }
}
