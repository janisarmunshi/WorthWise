import { useState, type ReactNode } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { wwApi, type Todo, type TodoFolder } from '@/lib/api'
import { useOrgKey } from '@/lib/store'
import { errorText } from '@/lib/errors'
import { dueLabel, folderBadge } from '@/lib/todos'
import { useTodoRefresh } from '@/components/QuickAdd'

// one to-do in a list, with its editor: used by the to-do page and the dashboard card

export const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5 min-h-[44px] bg-white'
export const primary = 'px-4 py-2 min-h-[44px] bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm rounded-lg'
export const quiet = 'px-3 py-2 min-h-[44px] text-sm rounded-lg border border-slate-300 text-slate-700 hover:bg-slate-50 disabled:opacity-50'

export function Labelled({ label, children }: { label: string; children: ReactNode }) {
  return <label className="text-xs text-slate-600 space-y-1 block">{label}{children}</label>
}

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
