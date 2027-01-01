import { useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Bell as BellIcon } from 'lucide-react'
import { wwApi } from '@/lib/api'
import { useSession } from '@/lib/store'
import { InboxPanel } from './InboxPanel'

export const INBOX_COUNT_KEY = ['inbox-count'] as const
const FIVE_MINUTES = 300_000

export function badgeText(unread: number): string | null {
  if (unread <= 0) return null
  return unread > 99 ? '99+' : String(unread)
}

/** The bell in the header: the unread count (alerts and service notices; offers never count) and the
 *  message panel. It belongs to the signed-in person, so it is not shown while reading someone's books
 *  as their nominee. */
export function Bell({ onOpenPath }: { onOpenPath: (path: string) => void }) {
  const viewingAs = useSession((s) => s.viewingAs)
  if (viewingAs != null) return null
  return <BellButton onOpenPath={onOpenPath} />
}

function BellButton({ onOpenPath }: { onOpenPath: (path: string) => void }) {
  const [open, setOpen] = useState(false)
  const button = useRef<HTMLButtonElement>(null)
  const count = useQuery({
    queryKey: INBOX_COUNT_KEY,
    queryFn: wwApi.inboxCount,
    // refreshed every five minutes while the tab is visible, and when it becomes visible again
    refetchInterval: FIVE_MINUTES,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: 'always',
  })
  const unread = count.data?.unread ?? 0
  const text = badgeText(unread)
  const close = () => {
    setOpen(false)
    button.current?.focus()
  }
  return (
    <div className="relative">
      <button
        ref={button}
        type="button"
        className="icon-btn relative text-slate-500 hover:bg-slate-100"
        aria-label={`Notifications, ${unread} unread`}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      >
        <BellIcon className="h-4 w-4" />
        {text && (
          <span
            data-testid="bell-badge"
            aria-hidden="true"
            className="absolute -top-0.5 -right-0.5 min-w-[1.1rem] h-[1.1rem] px-1 rounded-full bg-rose-600 text-white text-[10px] font-semibold leading-[1.1rem] text-center"
          >
            {text}
          </span>
        )}
      </button>
      {open && <InboxPanel onClose={close} onOpenPath={(path) => { close(); onOpenPath(path) }} anchor={button} />}
    </div>
  )
}
