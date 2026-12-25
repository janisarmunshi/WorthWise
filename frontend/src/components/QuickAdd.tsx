import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus, X } from 'lucide-react'
import { wwApi } from '@/lib/api'
import { useOrgKey } from '@/lib/store'
import { localToday } from '@/lib/dates'
import { errorText } from '@/lib/errors'
import { EMPTY_TITLE, chipRemoved, dueLabel, folderBadge, parseQuickAdd, quickAddTarget } from '@/lib/todos'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5 min-h-[44px] bg-white'

/** Refreshes every to-do list after a change. */
export function useTodoRefresh() {
  const qc = useQueryClient()
  const k = useOrgKey()
  return () => { for (const key of ['todos', 'todo-folders', 'todo-default']) void qc.invalidateQueries({ queryKey: k(key) }) }
}

/** One line: type what needs doing, optionally ending with a date ("by 26 Dec", "Feb 2027"), press Enter. */
export function QuickAddLine({ folderId, autoFocus, onClose }: { folderId?: string; autoFocus?: boolean; onClose?: () => void }) {
  const k = useOrgKey()
  const today = localToday()
  const refresh = useTodoRefresh()
  const folders = useQuery({ queryKey: k('todo-folders'), queryFn: wwApi.todoFolders })
  const dflt = useQuery({ queryKey: k('todo-default'), queryFn: wwApi.todoDefault })
  const addable = (folders.data ?? []).filter((f) => f.can_add)
  const [text, setText] = useState('')
  const [chipOff, setChipOff] = useState(false)
  const [chosen, setChosen] = useState<string | null>(null)
  const [note, setNote] = useState<string | null>(null)
  const input = useRef<HTMLInputElement>(null)
  useEffect(() => { if (autoFocus) input.current?.focus() }, [autoFocus])
  useEffect(() => { setChosen(null) }, [folderId])

  const target = quickAddTarget({ chosen, page: folderId, defaultId: dflt.data?.folder_id, addable: addable.map((f) => f.id) })
  const loading = !folders.isSuccess
  const parsed = parseQuickAdd(text, today)
  const useDate = parsed.due_on !== null && !chipOff
  const title = useDate ? parsed.title : chipRemoved(text)
  const add = useMutation({
    mutationFn: () => wwApi.addTodo({ title, folder_id: target || undefined, due_on: useDate ? parsed.due_on : null, due_is_month: useDate && parsed.due_is_month }),
    onSuccess: (t) => {
      setText(''); setChipOff(false)
      setNote(`Added to ${addable.find((f) => f.id === t.folder_id)?.name ?? 'your to-dos'}`)
      refresh()
      input.current?.focus()
    },
    onError: (e) => setNote(errorText(e, 'The to-do could not be added. Try again.')),
  })
  useEffect(() => { if (!note) return; const id = setTimeout(() => setNote(null), 3000); return () => clearTimeout(id) }, [note])

  const submit = () => {
    if (loading) return
    if (!title) { setNote(EMPTY_TITLE); return }
    add.mutate()
  }
  if (folders.isSuccess && addable.length === 0) {
    return <p className="text-sm text-slate-600 py-2">There is no to-do folder you can add to here.</p>
  }
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap items-center gap-2">
        <input
          ref={input}
          value={text}
          onChange={(e) => { setText(e.target.value); setChipOff(false) }}
          onKeyDown={(e) => {
            if (e.key === 'Enter') { e.preventDefault(); submit() }
            if (e.key === 'Escape') onClose?.()
          }}
          placeholder="Add a to-do, e.g. Car service Feb 2027"
          aria-label="Add a to-do"
          maxLength={260}
          className={`${field} flex-1 min-w-[12rem]`}
        />
        {useDate && (
          <span className="inline-flex items-center gap-1 rounded-full bg-violet-100 text-violet-800 text-xs px-2 py-1">
            {dueLabel(parsed.due_on, parsed.due_is_month, today).text}
            <button type="button" className="icon-btn -my-1" aria-label="Remove the date" onClick={() => setChipOff(true)}><X className="h-3 w-3" /></button>
          </span>
        )}
        <select value={target} onChange={(e) => setChosen(e.target.value)} aria-label="Folder" disabled={loading} className={`${field} max-w-[12rem]`}>
          {loading && <option value="">Loading folders…</option>}
          {addable.map((f) => <option key={f.id} value={f.id}>{f.name} · {folderBadge(f)}</option>)}
        </select>
        <button type="button" onClick={submit} disabled={add.isPending || loading} className="px-4 py-2 min-h-[44px] bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm rounded-lg">Add</button>
      </div>
      <p className="text-xs text-slate-500 min-h-[1rem]" role="status">{note ?? ''}</p>
    </div>
  )
}

/** "+ To-do" in the top bar: opens the quick-add line under the header, on any screen. */
export function QuickAddButton() {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-label="Add a to-do"
        className="inline-flex items-center gap-1 rounded-lg px-2 min-h-[36px] text-sm text-slate-600 hover:bg-slate-100">
        <Plus className="h-4 w-4" /><span className="hidden sm:inline">To-do</span>
      </button>
      {open && (
        <div className="absolute left-0 right-0 top-full z-30 border-b border-slate-200 bg-white px-4 md:px-6 py-3 shadow-sm" role="dialog" aria-label="Quick add a to-do">
          <div className="mx-auto max-w-3xl flex items-start gap-2">
            <div className="flex-1"><QuickAddLine autoFocus onClose={() => setOpen(false)} /></div>
            <button type="button" className="icon-btn text-slate-500" aria-label="Close" onClick={() => setOpen(false)}><X className="h-4 w-4" /></button>
          </div>
        </div>
      )}
    </>
  )
}
