import { useQuery } from '@tanstack/react-query'
import { wwApi } from '@/lib/api'
import { useOrgKey } from '@/lib/store'
import { goToTab } from '@/lib/nav'
import { TodoRow } from '@/components/TodoRow'

const DASH_LIMIT = 5

/** The next few to-dos (overdue first) with tick boxes; nothing at all when none is due within 7 days. */
export function DueSoonCard({ today }: { today: string }) {
  const k = useOrgKey()
  const soon = useQuery({ queryKey: k('todos', 'soon', today), queryFn: () => wwApi.dueSoonTodos(today) })
  const folders = useQuery({ queryKey: k('todo-folders'), queryFn: wwApi.todoFolders })
  const rows = (soon.data ?? []).slice(0, DASH_LIMIT)
  if (!rows.length || !folders.data) return null
  const byId = new Map(folders.data.map((f) => [f.id, f]))
  return (
    <section className="bg-white rounded-xl border border-slate-200 p-4" aria-label="To-dos due soon">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-medium text-slate-600">To-dos due soon</h3>
        <button type="button" className="text-sm text-emerald-700 hover:underline min-h-[44px] px-2" onClick={() => goToTab('todos')}>See all</button>
      </div>
      <ul className="divide-y divide-slate-100">
        {rows.map((t) => { const f = byId.get(t.folder_id); return f ? <TodoRow key={t.id} t={t} folder={f} folders={folders.data} today={today} showFolder /> : null })}
      </ul>
    </section>
  )
}
