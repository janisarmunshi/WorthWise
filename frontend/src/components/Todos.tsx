import { useState, type ReactNode } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Lock, MoreHorizontal, Star, Users } from 'lucide-react'
import { wwApi, type Todo, type TodoFolder } from '@/lib/api'
import { useOrgKey } from '@/lib/store'
import { localToday } from '@/lib/dates'
import { errorText } from '@/lib/errors'
import { BACKUP_NOTE, askedToChoose, dueLabel, folderBadge, shareChoices, sortOpen } from '@/lib/todos'
import { QuickAddLine, useTodoRefresh } from '@/components/QuickAdd'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5 min-h-[44px] bg-white'
const primary = 'px-4 py-2 min-h-[44px] bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm rounded-lg'
const quiet = 'px-3 py-2 min-h-[44px] text-sm rounded-lg border border-slate-300 text-slate-700 hover:bg-slate-50 disabled:opacity-50'
const card = 'bg-white rounded-xl border border-slate-200 p-4'
const SOON = 'soon'

function Labelled({ label, children }: { label: string; children: ReactNode }) {
  return <label className="text-xs text-slate-600 space-y-1 block">{label}{children}</label>
}

function Badge({ f }: { f: TodoFolder }) {
  return (
    <span className="inline-flex items-center gap-1 text-xs text-slate-500">
      {f.project_id ? <Users className="h-3 w-3" aria-hidden /> : <Lock className="h-3 w-3" aria-hidden />}{folderBadge(f)}
    </span>
  )
}

/** The To-dos page: folders on the side (chips on a phone), the chosen folder's to-dos, and a quick-add line. */
export function Todos() {
  const k = useOrgKey()
  const today = localToday()
  const folders = useQuery({ queryKey: k('todo-folders'), queryFn: wwApi.todoFolders })
  const [picked, setPicked] = useState<string>(SOON)
  const [editing, setEditing] = useState<'new' | 'edit' | 'delete' | null>(null)
  const list = folders.data ?? []
  const folder = list.find((f) => f.id === picked) ?? null

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h1 className="text-xl font-semibold">To-dos</h1>
        <button type="button" className={quiet} onClick={() => setEditing('new')}>New folder</button>
      </div>
      <section className={card} aria-label="Quick add"><QuickAddLine folderId={folder?.id} /></section>
      {editing === 'new' && <FolderForm onDone={(id) => { setEditing(null); if (id) setPicked(id) }} />}

      <div className="md:flex md:gap-4">
        <nav aria-label="Folders" className="flex gap-2 overflow-x-auto pb-2 md:block md:w-56 md:shrink-0 md:space-y-1 md:overflow-visible">
          <FolderButton active={picked === SOON} onClick={() => setPicked(SOON)} label="Due soon" />
          {list.map((f) => (
            <FolderButton key={f.id} active={picked === f.id} onClick={() => { setPicked(f.id); setEditing(null) }}
              label={f.name} count={f.open_count} star={f.is_default} badge={<Badge f={f} />} />
          ))}
        </nav>
        <section className={`${card} flex-1 min-w-0 space-y-3`} aria-label={folder ? folder.name : 'Due soon'}>
          {folder ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="font-medium">{folder.name}{folder.is_default && <span className="ml-2 text-xs text-slate-500">your default</span>}</h2>
                  <Badge f={folder} />
                </div>
                <FolderMenu f={folder} onEdit={() => setEditing('edit')} onDelete={() => setEditing('delete')} />
              </div>
              {editing === 'edit' && <FolderForm folder={folder} onDone={() => setEditing(null)} />}
              {editing === 'delete' && <DeleteFolder folder={folder} folders={list} onDone={(gone) => { setEditing(null); if (gone) setPicked(SOON) }} />}
              <FolderTodos folder={folder} folders={list} today={today} />
            </>
          ) : (
            <DueSoon folders={list} today={today} />
          )}
        </section>
      </div>
    </div>
  )
}

function FolderButton({ active, onClick, label, count, star, badge }: { active: boolean; onClick: () => void; label: string; count?: number; star?: boolean; badge?: ReactNode }) {
  return (
    <button type="button" onClick={onClick} aria-current={active ? 'true' : undefined}
      className={`shrink-0 md:w-full text-left rounded-lg px-3 py-2 min-h-[44px] text-sm ${active ? 'bg-emerald-600 text-white' : 'bg-white border border-slate-200 md:border-0 text-slate-700 hover:bg-slate-100'}`}>
      <span className="flex items-center gap-1 font-medium">{star && <Star className="h-3 w-3" aria-label="default" />}{label}{count ? <span className={`ml-auto text-xs ${active ? 'text-white' : 'text-slate-500'}`}>{count}</span> : null}</span>
      {badge && <span className={`hidden md:block ${active ? '[&_*]:text-white' : ''}`}>{badge}</span>}
    </button>
  )
}

function FolderMenu({ f, onEdit, onDelete }: { f: TodoFolder; onEdit: () => void; onDelete: () => void }) {
  const [open, setOpen] = useState(false)
  const refresh = useTodoRefresh()
  const makeDefault = useMutation({ mutationFn: () => wwApi.setTodoDefault(f.id), onSuccess: () => { setOpen(false); refresh() } })
  if (!f.can_add && !f.can_manage) return null
  return (
    <div className="relative">
      <button type="button" className="icon-btn text-slate-500" aria-label={`Folder actions for ${f.name}`} aria-expanded={open} onClick={() => setOpen((o) => !o)}><MoreHorizontal className="h-5 w-5" /></button>
      {open && (
        <div className="absolute right-0 z-10 mt-1 w-48 rounded-lg border border-slate-200 bg-white shadow-md p-1 text-sm">
          {f.can_add && !f.is_default && <button type="button" className="block w-full text-left px-3 py-2 rounded hover:bg-slate-100" onClick={() => makeDefault.mutate()}>Make default</button>}
          {f.mine && <button type="button" className="block w-full text-left px-3 py-2 rounded hover:bg-slate-100" onClick={() => { setOpen(false); onEdit() }}>Rename or share</button>}
          {f.can_manage && <button type="button" className="block w-full text-left px-3 py-2 rounded hover:bg-slate-100 text-red-700" onClick={() => { setOpen(false); onDelete() }}>Delete folder</button>}
        </div>
      )}
    </div>
  )
}

/** New folder, or rename / change who sees it (the maker only). */
function FolderForm({ folder, onDone }: { folder?: TodoFolder; onDone: (id?: string) => void }) {
  const k = useOrgKey()
  const refresh = useTodoRefresh()
  const projects = useQuery({ queryKey: k('projects'), queryFn: wwApi.listProjects })
  const [name, setName] = useState(folder?.name ?? '')
  const [project, setProject] = useState<string>(folder?.project_id ?? '')
  const sharingNow = !!project && project !== (folder?.project_id ?? '')
  const preview = useQuery({
    queryKey: k('todo-share-preview', folder?.id, project),
    queryFn: () => wwApi.sharePreview(folder!.id, project),
    enabled: !!folder && sharingNow,
  })
  const save = useMutation({
    mutationFn: () => folder
      ? wwApi.updateTodoFolder(folder.id, { name: name.trim(), project_id: project || null })
      : wwApi.addTodoFolder({ name: name.trim(), project_id: project || null }),
    onSuccess: (f) => { refresh(); onDone(f.id) },
  })
  const live = shareChoices(projects.data ?? [], folder?.project_id ?? '')
  return (
    <section className="rounded-lg border border-slate-200 p-3 space-y-2" aria-label={folder ? 'Folder settings' : 'New folder'}>
      <div className="grid gap-2 sm:grid-cols-2">
        <Labelled label="Folder name"><input value={name} maxLength={60} onChange={(e) => setName(e.target.value)} className={`${field} w-full`} autoFocus /></Labelled>
        <Labelled label="Who sees it">
          <select value={project} onChange={(e) => setProject(e.target.value)} className={`${field} w-full`}>
            <option value="">Only me</option>
            {live.map((p) => <option key={p.id} value={p.id}>Everyone who can open {p.name}</option>)}
          </select>
        </Labelled>
      </div>
      <p className="text-xs text-slate-500">{BACKUP_NOTE}</p>
      {sharingNow && preview.data && <p className="text-xs text-amber-800" role="note">{preview.data.message}</p>}
      {folder?.project_id && !project && <p className="text-xs text-amber-800" role="note">Only you will see its to-dos, and none of them will be for anyone else.</p>}
      {save.isError && <p className="text-xs text-red-700" role="alert">{errorText(save.error, 'The folder could not be saved.')}</p>}
      <div className="flex justify-end gap-2">
        <button type="button" className={quiet} onClick={() => onDone()}>Cancel</button>
        <button type="button" className={primary} disabled={!name.trim() || save.isPending} onClick={() => save.mutate()}>{folder ? 'Save folder' : 'Add folder'}</button>
      </div>
    </section>
  )
}

function DeleteFolder({ folder, folders, onDone }: { folder: TodoFolder; folders: TodoFolder[]; onDone: (gone: boolean) => void }) {
  const refresh = useTodoRefresh()
  const others = folders.filter((f) => f.id !== folder.id && f.can_add)
  const [to, setTo] = useState(others[0]?.id ?? '')
  const [asked, setAsked] = useState(false)
  const del = useMutation({
    // a folder that looks empty is deleted plainly, so the server can still ask if it holds done or new to-dos
    mutationFn: (how?: 'move' | 'delete') => wwApi.deleteTodoFolder(folder.id, how, how === 'move' ? to : undefined),
    onSuccess: () => { refresh(); onDone(true) },
    onError: (e) => { if (askedToChoose(e)) { setAsked(true); refresh() } },
  })
  const has = folder.open_count > 0 || asked
  return (
    <section className="rounded-lg border border-red-200 bg-red-50 p-3 space-y-2" aria-label="Delete folder">
      <p className="text-sm">Delete “{folder.name}”?{has ? ' It still has to-dos, done ones included.' : ''}</p>
      <div className="flex flex-wrap items-center gap-2">
        {has && others.length > 0 && (
          <>
            <select value={to} onChange={(e) => setTo(e.target.value)} aria-label="Move its to-dos to" className={field}>
              {others.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
            </select>
            <button type="button" className={quiet} disabled={del.isPending} onClick={() => del.mutate('move')}>Move them and delete</button>
          </>
        )}
        <button type="button" className="px-4 py-2 min-h-[44px] bg-red-600 hover:bg-red-700 text-white text-sm rounded-lg disabled:opacity-50" disabled={del.isPending}
          onClick={() => del.mutate(has ? 'delete' : undefined)}>{has ? 'Delete with its to-dos' : 'Delete folder'}</button>
        <button type="button" className={quiet} onClick={() => onDone(false)}>Cancel</button>
      </div>
      {del.isError && !askedToChoose(del.error) && <p className="text-xs text-red-700" role="alert">{errorText(del.error, 'The folder could not be deleted.')}</p>}
    </section>
  )
}

function FolderTodos({ folder, folders, today }: { folder: TodoFolder; folders: TodoFolder[]; today: string }) {
  const k = useOrgKey()
  const todos = useQuery({ queryKey: k('todos', folder.id), queryFn: () => wwApi.todos(folder.id) })
  const all = todos.data ?? []
  const open = sortOpen(all.filter((t) => !t.done_at))
  const done = all.filter((t) => t.done_at)
  if (todos.isLoading) return <p className="text-sm text-slate-400">Loading…</p>
  return (
    <div className="space-y-2">
      {open.length === 0 && <p className="text-sm text-slate-500">Nothing to do here. Add one above.</p>}
      <ul className="divide-y divide-slate-100" aria-label="To-dos">
        {open.map((t) => <TodoRow key={t.id} t={t} folder={folder} folders={folders} today={today} />)}
      </ul>
      {done.length > 0 && (
        <details>
          <summary className="text-sm text-slate-500 cursor-pointer">Done ({done.length})</summary>
          <ul className="divide-y divide-slate-100" aria-label="Done">
            {done.map((t) => <TodoRow key={t.id} t={t} folder={folder} folders={folders} today={today} />)}
          </ul>
        </details>
      )}
    </div>
  )
}

function DueSoon({ folders, today }: { folders: TodoFolder[]; today: string }) {
  const k = useOrgKey()
  const soon = useQuery({ queryKey: k('todos', 'soon', today), queryFn: () => wwApi.dueSoonTodos(today) })
  const byId = new Map(folders.map((f) => [f.id, f]))
  const rows = soon.data ?? []
  return (
    <div className="space-y-2">
      <h2 className="font-medium">Due soon</h2>
      <p className="text-xs text-slate-500">Overdue, and due in the next 7 days, from every folder you can see.</p>
      {soon.isSuccess && rows.length === 0 && <p className="text-sm text-slate-500">Nothing due in the next 7 days.</p>}
      <ul className="divide-y divide-slate-100" aria-label="Due soon">
        {rows.map((t) => { const f = byId.get(t.folder_id); return f ? <TodoRow key={t.id} t={t} folder={f} folders={folders} today={today} showFolder /> : null })}
      </ul>
    </div>
  )
}

/** One to-do: tick box, title, due date, for whom; tap the title to edit. */
export function TodoRow({ t, folder, folders, today, showFolder }: { t: Todo; folder: TodoFolder; folders: TodoFolder[]; today: string; showFolder?: boolean }) {
  const refresh = useTodoRefresh()
  const [open, setOpen] = useState(false)
  const due = dueLabel(t.due_on, t.due_is_month, today)
  const tick = useMutation({ mutationFn: () => wwApi.updateTodo(t.id, { done: !t.done_at }), onSuccess: refresh })
  return (
    <li className="py-2">
      <div className="flex items-start gap-3">
        <input type="checkbox" className="mt-1 h-5 w-5 accent-emerald-600" checked={!!t.done_at} disabled={!folder.can_add || tick.isPending}
          onChange={() => tick.mutate()} aria-label={`${t.done_at ? 'Not done' : 'Done'}: ${t.title}`} />
        <button type="button" className="flex-1 min-w-0 text-left" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
          <span className={`block text-sm break-words ${t.done_at ? 'line-through text-slate-400' : ''}`}>{t.title}</span>
          <span className="flex flex-wrap gap-x-3 text-xs text-slate-500">
            {due.text && <span className={due.overdue && !t.done_at ? 'text-red-700 font-medium' : ''}>{due.overdue && !t.done_at ? `Overdue · ${due.text}` : due.text}</span>}
            {t.assignee_label && <span>for {t.assignee_label}</span>}
            {showFolder && <span>{folder.name}</span>}
            {t.notes && <span>has notes</span>}
          </span>
        </button>
      </div>
      {open && <TodoEditor t={t} folder={folder} folders={folders} onDone={() => setOpen(false)} />}
    </li>
  )
}

type DueKind = 'none' | 'day' | 'month'

function TodoEditor({ t, folder, folders, onDone }: { t: Todo; folder: TodoFolder; folders: TodoFolder[]; onDone: () => void }) {
  const k = useOrgKey()
  const refresh = useTodoRefresh()
  const [title, setTitle] = useState(t.title)
  const [kind, setKind] = useState<DueKind>(!t.due_on ? 'none' : t.due_is_month ? 'month' : 'day')
  const [day, setDay] = useState(t.due_on ?? '')
  const [month, setMonth] = useState(t.due_on ? t.due_on.slice(0, 7) : '')
  const [notes, setNotes] = useState(t.notes ?? '')
  const [to, setTo] = useState(t.folder_id)
  const [who, setWho] = useState(t.assignee_id ?? '')
  const target = folders.find((f) => f.id === to) ?? folder
  const people = useQuery({ queryKey: k('todo-people', target.id), queryFn: () => wwApi.todoPeople(target.id), enabled: !!target.project_id && target.can_add })
  const due_on = kind === 'day' ? day || null : kind === 'month' && month ? `${month}-01` : null
  const save = useMutation({
    mutationFn: () => wwApi.updateTodo(t.id, {
      title: title.trim(), notes: notes.trim() || null, due_on, due_is_month: kind === 'month' && !!due_on,
      ...(to !== t.folder_id ? { folder_id: to } : {}),
      assignee_id: target.project_id ? (who || null) : null,
    }),
    onSuccess: () => { refresh(); onDone() },
  })
  const del = useMutation({ mutationFn: () => wwApi.deleteTodo(t.id), onSuccess: () => { refresh(); onDone() } })
  if (!folder.can_add) {
    return t.notes ? <p className="mt-2 ml-8 text-sm text-slate-600 whitespace-pre-wrap">{t.notes}</p> : null
  }
  return (
    <div className="mt-2 ml-8 rounded-lg border border-slate-200 p-3 space-y-2">
      <Labelled label="What needs doing"><input value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} className={`${field} w-full`} /></Labelled>
      <div className="grid gap-2 sm:grid-cols-2">
        <Labelled label="Due">
          <select value={kind} onChange={(e) => setKind(e.target.value as DueKind)} className={`${field} w-full`}>
            <option value="none">No date</option><option value="day">On a day</option><option value="month">In a month</option>
          </select>
        </Labelled>
        {kind === 'day' && <Labelled label="Day"><input type="date" value={day} onChange={(e) => setDay(e.target.value)} className={`${field} w-full`} /></Labelled>}
        {kind === 'month' && <Labelled label="Month"><input type="month" value={month} onChange={(e) => setMonth(e.target.value)} className={`${field} w-full`} /></Labelled>}
        <Labelled label="Folder">
          <select value={to} onChange={(e) => { setTo(e.target.value); setWho('') }} className={`${field} w-full`}>
            {folders.filter((f) => f.can_add).map((f) => <option key={f.id} value={f.id}>{f.name} · {folderBadge(f)}</option>)}
          </select>
        </Labelled>
        {target.project_id && (
          <Labelled label="For whom (optional)">
            <select value={who} onChange={(e) => setWho(e.target.value)} className={`${field} w-full`}>
              <option value="">Anyone in {target.project_name}</option>
              {(people.data ?? []).map((p) => <option key={p.user_id} value={p.user_id}>{p.name}</option>)}
            </select>
          </Labelled>
        )}
      </div>
      <Labelled label="Notes (optional)"><textarea value={notes} maxLength={4000} rows={3} onChange={(e) => setNotes(e.target.value)} className={`${field} w-full`} /></Labelled>
      {(save.isError || del.isError) && <p className="text-xs text-red-700" role="alert">{errorText(save.error ?? del.error, 'That could not be saved.')}</p>}
      <div className="flex flex-wrap justify-between gap-2">
        <button type="button" className="px-3 py-2 min-h-[44px] text-sm text-red-700 rounded-lg hover:bg-red-50" disabled={del.isPending} onClick={() => del.mutate()}>Delete</button>
        <div className="flex gap-2">
          <button type="button" className={quiet} onClick={onDone}>Cancel</button>
          <button type="button" className={primary} disabled={!title.trim() || save.isPending} onClick={() => save.mutate()}>Save</button>
        </div>
      </div>
    </div>
  )
}
