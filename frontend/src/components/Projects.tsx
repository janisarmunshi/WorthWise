import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Archive, ArchiveRestore, Pencil, Plus } from 'lucide-react'
import { useOrgKey, useSession } from '@/lib/store'
import { projectAccess } from '@/lib/permissions'
import { wwApi, type Project, type ProjectPayload } from '@/lib/api'
import { CurrencySelect } from '@/components/CurrencySelect'

const COLORS = ['#059669', '#2563eb', '#7c3aed', '#db2777', '#ea580c', '#ca8a04', '#475569']

interface FormState {
  name: string
  description: string
  base_currency: string
  color: string
}

const toForm = (p?: Project): FormState => ({
  name: p?.name ?? '',
  description: p?.description ?? '',
  base_currency: p?.base_currency ?? '',
  color: p?.color ?? COLORS[0],
})

function errorText(err: unknown): string {
  const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
  return typeof detail === 'string' ? detail : 'Could not save the project.'
}

/** Create or edit a project. Used by the Projects tab and the first-run setup card. */
export function ProjectForm({
  project,
  submitLabel,
  onDone,
}: {
  project?: Project
  submitLabel?: string
  onDone?: () => void
}) {
  const qc = useQueryClient()
  const k = useOrgKey()
  const [form, setForm] = useState<FormState>(toForm(project))
  const settings = useQuery({ queryKey: k('settings'), queryFn: wwApi.orgSettings })
  // a new project starts with the organisation's currency
  const currency = form.base_currency || settings.data?.base_currency || ''
  const currencyOk = !!currency

  const save = useMutation({
    mutationFn: () => {
      const body: ProjectPayload = {
        description: form.description.trim() || null,
        base_currency: currency,
        color: form.color,
      }
      const name = form.name.trim()
      return project ? wwApi.updateProject(project.id, { ...body, name }) : wwApi.createProject({ ...body, name })
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: k('projects') })
      if (!project) setForm(toForm())
      onDone?.()
    },
  })

  return (
    <form
      className="grid gap-2 sm:grid-cols-2"
      onSubmit={(e) => {
        e.preventDefault()
        if (form.name.trim() && currencyOk) save.mutate()
      }}
    >
      <label className="text-xs text-slate-500 sm:col-span-2">
        Name
        <input
          autoFocus
          value={form.name}
          onChange={(e) => setForm({ ...form, name: e.target.value })}
          maxLength={200}
          placeholder="e.g. Personal, Family, Business"
          className="mt-1 w-full text-sm border border-slate-300 rounded-lg px-2 py-1.5"
        />
      </label>
      <label className="text-xs text-slate-500 sm:col-span-2">
        Description (optional)
        <input
          value={form.description}
          onChange={(e) => setForm({ ...form, description: e.target.value })}
          className="mt-1 w-full text-sm border border-slate-300 rounded-lg px-2 py-1.5"
        />
      </label>
      <label className="text-xs text-slate-500">
        Base currency
        <CurrencySelect
          value={currency}
          onChange={(base_currency) => setForm({ ...form, base_currency })}
          className="mt-1 w-full text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white"
        />
      </label>
      <div className="text-xs text-slate-500">
        Colour
        <div className="mt-1 flex gap-1.5">
          {COLORS.map((c) => (
            <button
              key={c}
              type="button"
              aria-label={`colour ${c}`}
              onClick={() => setForm({ ...form, color: c })}
              className={`h-6 w-6 rounded-full border-2 ${form.color === c ? 'border-slate-800' : 'border-transparent'}`}
              style={{ background: c }}
            />
          ))}
        </div>
      </div>
      {save.isError && <p className="text-sm text-red-600 sm:col-span-2">{errorText(save.error)}</p>}
      <div className="flex gap-2 sm:col-span-2">
        <button
          type="submit"
          disabled={!form.name.trim() || !currencyOk || save.isPending}
          className="px-3 py-1.5 bg-emerald-600 text-white text-sm rounded-lg disabled:opacity-50"
        >
          {save.isPending ? 'Saving…' : submitLabel ?? (project ? 'Save' : 'Create project')}
        </button>
        {onDone && (
          <button type="button" onClick={onDone} className="px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-100 rounded-lg">
            Cancel
          </button>
        )}
      </div>
    </form>
  )
}

function ProjectRow({ project }: { project: Project }) {
  const qc = useQueryClient()
  const k = useOrgKey()
  const [editing, setEditing] = useState(false)
  const toggle = useMutation({
    mutationFn: () => wwApi.updateProject(project.id, { is_archived: !project.is_archived }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: k('projects') }),
  })

  if (editing) {
    return (
      <div className="border border-slate-200 rounded-lg p-3">
        <ProjectForm project={project} onDone={() => setEditing(false)} />
      </div>
    )
  }
  return (
    <div
      className={`flex items-center gap-3 border border-slate-200 rounded-lg px-3 py-2 ${project.is_archived ? 'opacity-50' : ''}`}
    >
      <span className="h-3 w-3 rounded-full shrink-0" style={{ background: project.color ?? '#94a3b8' }} />
      <div className="flex-1 min-w-0">
        <p className="text-sm font-medium truncate">
          {project.name}
          {project.is_archived && <span className="ml-2 text-xs text-slate-500">archived</span>}
        </p>
        {project.description && <p className="text-xs text-slate-500 truncate">{project.description}</p>}
      </div>
      <span className="text-xs text-slate-500">{project.base_currency ?? '—'}</span>
      {!project.is_archived && (
        <button type="button" onClick={() => setEditing(true)} title="Edit" aria-label={`Edit ${project.name}`} className="icon-btn text-slate-400 hover:bg-slate-100 hover:text-slate-700">
          <Pencil className="h-4 w-4" />
        </button>
      )}
      <button
        onClick={() => toggle.mutate()}
        disabled={toggle.isPending}
        title={project.is_archived ? 'Restore' : 'Archive'}
        className="text-slate-400 hover:text-slate-700"
      >
        {project.is_archived ? <ArchiveRestore className="h-4 w-4" /> : <Archive className="h-4 w-4" />}
      </button>
    </div>
  )
}

function OrganizationSection() {
  const qc = useQueryClient()
  const k = useOrgKey()
  const isOwner = useSession((s) => s.orgRole) === 'owner'
  const lock = useQuery({ queryKey: k('lock-date'), queryFn: wwApi.getLockDate })
  const [value, setValue] = useState<string | null>(null)
  const current = value ?? lock.data ?? ''
  const save = useMutation({
    mutationFn: (d: string | null) => wwApi.setLockDate(d),
    onSuccess: () => {
      setValue(null)
      void qc.invalidateQueries({ queryKey: k('lock-date') })
    },
  })
  return (
    <div className="bg-white rounded-xl border border-slate-200 p-4 max-w-2xl mt-4">
      <h2 className="font-semibold mb-2">Organization</h2>
      <p className="text-sm text-slate-700">
        Lock date: {lock.isLoading ? '…' : lock.data ? <strong>{lock.data}</strong> : <span className="text-slate-500">not set</span>}
      </p>
      <p className="text-xs text-slate-500 mb-2">
        Entries dated on or before the lock date cannot be created, changed, voided or corrected. Reversals dated after it are still allowed.
      </p>
      {isOwner ? (
        <div className="flex items-center gap-2">
          <input type="date" value={current} onChange={(e) => setValue(e.target.value)} className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
          <button
            disabled={save.isPending || !current || current === (lock.data ?? '')}
            onClick={() => save.mutate(current)}
            className="px-3 py-1.5 bg-emerald-600 text-white text-sm rounded-lg disabled:opacity-50"
          >
            Set lock date
          </button>
          {lock.data && (
            <button disabled={save.isPending} onClick={() => save.mutate(null)} className="px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-100 rounded-lg">
              Remove lock
            </button>
          )}
        </div>
      ) : (
        <p className="text-xs text-slate-500">Only the organization owner can change the lock date.</p>
      )}
      {save.isError && <p className="text-sm text-red-600 mt-2">{errorText(save.error)}</p>}
    </div>
  )
}

export function Projects() {
  const k = useOrgKey()
  const { permissions } = useSession()
  const { canManage } = projectAccess(permissions)
  const projects = useQuery({ queryKey: k('projects', 'all'), queryFn: wwApi.listAllProjects, enabled: canManage })
  const [adding, setAdding] = useState(false)

  if (!canManage) {
    return <p className="text-sm text-slate-500">Only organization owners and admins can manage projects.</p>
  }

  const list = projects.data ?? []
  return (
    <>
    <div className="bg-white rounded-xl border border-slate-200 p-4 max-w-2xl">
      <div className="flex items-center justify-between mb-3">
        <h2 className="font-semibold">Projects</h2>
        {!adding && (
          <button
            onClick={() => setAdding(true)}
            className="flex items-center gap-1 text-sm text-emerald-700 hover:text-emerald-800"
          >
            <Plus className="h-4 w-4" /> New project
          </button>
        )}
      </div>
      {adding && (
        <div className="border border-emerald-200 bg-emerald-50/40 rounded-lg p-3 mb-3">
          <ProjectForm onDone={() => setAdding(false)} />
        </div>
      )}
      {projects.isLoading && <p className="text-sm text-slate-500">Loading…</p>}
      {projects.isError && <p className="text-sm text-red-600">Could not load projects.</p>}
      <div className="space-y-2">
        {list.map((p) => (
          <ProjectRow key={p.id} project={p} />
        ))}
        {projects.isSuccess && !list.length && <p className="text-sm text-slate-400">No projects yet.</p>}
      </div>
      <p className="mt-3 text-xs text-slate-500">
        Archived projects disappear from the project pickers but keep their data. Give members access to projects on the
        Members tab.
      </p>
    </div>
    <OrganizationSection />
    </>
  )
}
