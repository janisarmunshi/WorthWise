import { useCallback, useEffect, useRef, useState, type RefObject } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { BellRing, CalendarClock, ListTodo, Tag, Wrench, X } from 'lucide-react'
import { wwApi, type InboxItem } from '@/lib/api'

const COUNT_KEY = ['inbox-count']
export const EMPTY_TEXT = 'Nothing new. Alerts and notices from CountPanda will show here.'

function KindIcon({ item }: { item: InboxItem }) {
  const cls = 'h-4 w-4'
  if (item.source === 'announcement') return item.kind === 'promo' ? <Tag className={cls} /> : <Wrench className={cls} />
  if (item.kind === 'todo_due') return <ListTodo className={cls} />
  if (item.kind === 'subscription_due') return <CalendarClock className={cls} />
  return <BellRing className={cls} />
}

function kindLabel(item: InboxItem): string {
  if (item.source === 'announcement') return item.kind === 'promo' ? 'Offer' : 'Service notice'
  return 'Alert'
}

export function ago(iso: string, now: Date = new Date()): string {
  const then = new Date(iso)
  const minutes = Math.floor((now.getTime() - then.getTime()) / 60_000)
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours} h ago`
  return then.toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
}

/** The bell's message list: pinned service notices first, then newest first. Opening it marks nothing
 *  read; an item is marked read when it is followed or marked, or with "Mark all read". */
export function InboxPanel({ onClose, onOpenPath, anchor }: {
  onClose: () => void
  onOpenPath: (path: string) => void
  anchor: RefObject<HTMLButtonElement | null>
}) {
  const qc = useQueryClient()
  const panel = useRef<HTMLDivElement>(null)
  const [items, setItems] = useState<InboxItem[] | null>(null)
  const [next, setNext] = useState<string | null>(null)
  const [failed, setFailed] = useState(false)

  const loadFirst = useCallback(async () => {
    try {
      const page = await wwApi.inbox()
      setItems(page.items)
      setNext(page.next)
      setFailed(false)
    } catch {
      setFailed(true)
    }
  }, [])

  useEffect(() => { void loadFirst() }, [loadFirst])

  // focus moves into the panel, stays there (Tab wraps), Esc or a click outside closes it
  useEffect(() => {
    panel.current?.focus()
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.preventDefault(); onClose(); return }
      if (e.key !== 'Tab' || !panel.current) return
      const focusable = [...panel.current.querySelectorAll<HTMLElement>('button, a[href]')]
      if (focusable.length === 0) { e.preventDefault(); return }
      const first = focusable[0]
      const last = focusable[focusable.length - 1]
      if (e.shiftKey && (document.activeElement === first || document.activeElement === panel.current)) { e.preventDefault(); last.focus() }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus() }
    }
    const onDown = (e: MouseEvent) => {
      const target = e.target as Node
      if (panel.current?.contains(target) || anchor.current?.contains(target)) return
      onClose()
    }
    document.addEventListener('keydown', onKey)
    document.addEventListener('mousedown', onDown)
    return () => {
      document.removeEventListener('keydown', onKey)
      document.removeEventListener('mousedown', onDown)
    }
  }, [onClose, anchor])

  const refreshCount = () => { void qc.invalidateQueries({ queryKey: COUNT_KEY }) }

  const markRead = async (item: InboxItem) => {
    if (item.read) return
    setItems((list) => list?.map((i) => (i.id === item.id && i.source === item.source ? { ...i, read: true } : i)) ?? null)
    try { await wwApi.markInboxRead({ items: [{ source: item.source, id: item.id }] }) } finally { refreshCount() }
  }

  const markAll = async () => {
    setItems((list) => list?.map((i) => ({ ...i, read: true })) ?? null)
    try { await wwApi.markInboxRead({ all: true }) } finally { refreshCount() }
  }

  const loadMore = async () => {
    if (!next) return
    const page = await wwApi.inbox(next)
    setItems((list) => [...(list ?? []), ...page.items])
    setNext(page.next)
  }

  const hideOffers = async () => {
    await wwApi.promoOff()
    await loadFirst()
    refreshCount()
  }

  const follow = (item: InboxItem) => {
    void markRead(item)
    if (item.source === 'alert' && item.link_url) onOpenPath(item.link_url)
  }

  const anyUnread = items?.some((i) => !i.read) ?? false

  return (
    <div
      ref={panel}
      role="dialog"
      aria-modal="true"
      aria-label="Notifications"
      tabIndex={-1}
      className="fixed inset-0 z-40 flex flex-col bg-white sm:absolute sm:inset-auto sm:right-0 sm:top-full sm:mt-2 sm:w-96 sm:max-h-[70vh] sm:rounded-xl sm:border sm:border-slate-200 sm:shadow-lg outline-none"
    >
      <div className="flex items-center justify-between gap-2 border-b border-slate-200 px-4 py-3">
        <h2 className="text-sm font-semibold text-slate-800">Notifications</h2>
        <div className="flex items-center gap-1">
          {anyUnread && (
            <button type="button" className="rounded-md px-2 py-1 text-xs font-medium text-emerald-700 hover:bg-emerald-50" onClick={() => void markAll()}>
              Mark all read
            </button>
          )}
          <button type="button" className="icon-btn text-slate-500 hover:bg-slate-100" aria-label="Close notifications" onClick={onClose}>
            <X className="h-4 w-4" />
          </button>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto">
        {failed && <p className="px-4 py-6 text-sm text-slate-500">Notifications could not be loaded. Try again in a moment.</p>}
        {!failed && items === null && <p className="px-4 py-6 text-sm text-slate-500">Loading…</p>}
        {!failed && items?.length === 0 && <p className="px-4 py-6 text-sm text-slate-500">{EMPTY_TEXT}</p>}
        {items && items.length > 0 && (
          <ul className="divide-y divide-slate-100">
            {items.map((item) => (
              <li key={`${item.source}:${item.id}`} className={`flex gap-3 px-4 py-3 ${item.read ? '' : 'bg-emerald-50/40'}`}>
                <span className={`mt-0.5 shrink-0 ${item.read ? 'text-slate-400' : 'text-emerald-700'}`} title={kindLabel(item)}>
                  <KindIcon item={item} />
                  <span className="sr-only">{kindLabel(item)}{item.read ? '' : ', unread'}</span>
                </span>
                <div className="min-w-0 flex-1">
                  <p data-testid="inbox-title" className={`text-sm ${item.read ? 'text-slate-700' : 'font-semibold text-slate-900'}`}>{item.title}</p>
                  <p className="mt-0.5 whitespace-pre-line break-words text-sm text-slate-600">{item.body}</p>
                  <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
                    <span className="text-slate-400">{ago(item.at)}</span>
                    {item.link_url && item.link_label && item.source === 'alert' && (
                      <button type="button" className="font-medium text-emerald-700 hover:underline" onClick={() => follow(item)}>
                        {item.link_label}
                      </button>
                    )}
                    {item.link_url && item.link_label && item.source === 'announcement' && (
                      <a href={item.link_url} target="_blank" rel="noopener noreferrer" className="font-medium text-emerald-700 hover:underline" onClick={() => void markRead(item)}>
                        {item.link_label}
                      </a>
                    )}
                    {!item.link_url && !item.read && (
                      <button type="button" className="text-slate-500 hover:underline" onClick={() => void markRead(item)}>
                        Mark read
                      </button>
                    )}
                    {item.kind === 'promo' && item.source === 'announcement' && (
                      <button type="button" className="text-slate-500 hover:underline" onClick={() => void hideOffers()}>
                        Don't show offers
                      </button>
                    )}
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}
        {next && (
          <div className="px-4 py-3 text-center">
            <button type="button" className="text-sm font-medium text-emerald-700 hover:underline" onClick={() => void loadMore()}>
              Load more
            </button>
          </div>
        )}
      </div>
    </div>
  )
}
