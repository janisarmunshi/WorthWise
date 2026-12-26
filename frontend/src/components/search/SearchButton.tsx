import { useEffect, useState } from 'react'
import { Search } from 'lucide-react'
import { SearchPanel } from '@/components/search/SearchPanel'
import { isSearchShortcut } from '@/lib/search'

function typingIn(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null
  if (!el || !el.tagName) return false
  return el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT' || el.isContentEditable
}

/** The search button in the top bar; Ctrl+K or "/" opens it too. */
export function SearchButton() {
  const [open, setOpen] = useState(false)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!isSearchShortcut(e, typingIn(e.target))) return
      e.preventDefault()
      setOpen(true)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} aria-label="Search" title="Search (Ctrl+K)"
        className="inline-flex items-center gap-1 rounded-lg px-2 min-h-[36px] text-sm text-slate-600 hover:bg-slate-100">
        <Search className="h-4 w-4" /><span className="hidden sm:inline">Search</span>
      </button>
      {open && <SearchPanel onClose={() => setOpen(false)} />}
    </>
  )
}
