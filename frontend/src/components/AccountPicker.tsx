import { useEffect, useMemo, useRef, useState } from 'react'
import type { Account } from '@/lib/api'
import { accountLabel, enterAction, filterAccounts, listPlacement, postingAccounts } from '@/lib/accounts'

interface Props {
  /** What this box is for, read out by screen readers. */
  label: string
  value: string
  onChange: (id: string) => void
  accounts: Account[]
  placeholder?: string
  /** Also offer heading accounts (for filters; entries can only post to non-headings). */
  includeHeadings?: boolean
  /** Called when Enter should move on: pressed while closed, or right after picking. */
  onEnter?: (input: HTMLInputElement) => void
}

/** Type-ahead over posting accounts (headings and inactive accounts are excluded unless asked). */
export function AccountPicker({ label, value, onChange, accounts, placeholder = 'Account (code or name)', includeHeadings = false, onEnter }: Props) {
  const posting = useMemo(
    () => (includeHeadings ? accounts.filter((a) => a.is_active).sort((a, b) => a.code.localeCompare(b.code, undefined, { numeric: true })) : postingAccounts(accounts)),
    [accounts, includeHeadings],
  )
  const selected = posting.find((a) => a.id === value)
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [hi, setHi] = useState(0)
  const [navigated, setNavigated] = useState(false)
  const [place, setPlace] = useState({ up: false, max: 384 })
  const ref = useRef<HTMLDivElement>(null)
  const list = useRef<HTMLUListElement>(null)

  // keep the highlighted account in view while moving with the arrow keys
  useEffect(() => {
    if (open) list.current?.children[hi]?.scrollIntoView({ block: 'nearest' })
  }, [open, hi])

  useEffect(() => {
    const close = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [])

  const matches = useMemo(() => filterAccounts(posting, open ? query : ''), [posting, query, open])
  const pick = (a: Account) => {
    onChange(a.id)
    setQuery('')
    setOpen(false)
  }

  return (
    <div ref={ref} className="relative">
      <input
        aria-label={label}
        value={open ? query : selected ? accountLabel(selected) : ''}
        placeholder={placeholder}
        onFocus={(e) => {
          const r = e.currentTarget.getBoundingClientRect()
          setPlace(listPlacement(r.top, r.bottom, window.innerHeight))
          setOpen(true); setQuery(''); setHi(0); setNavigated(false)
        }}
        onChange={(e) => { setQuery(e.target.value); setHi(0); setOpen(true) }}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown') { e.preventDefault(); setNavigated(true); setHi((h) => Math.min(h + 1, matches.length - 1)) }
          else if (e.key === 'ArrowUp') { e.preventDefault(); setNavigated(true); setHi((h) => Math.max(h - 1, 0)) }
          else if (e.key === 'Enter' && !e.ctrlKey && !e.metaKey) {
            // an untouched list keeps the current value (focus opens the full list)
            const action = enterAction(query, open && !!matches[hi], navigated)
            if (!onEnter && action !== 'pick') return
            e.preventDefault()
            if (action === 'pick') pick(matches[hi])
            else setOpen(false)
            onEnter?.(e.currentTarget)
          }
          else if (e.key === 'Escape') setOpen(false)
        }}
        className="w-full text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white"
      />
      {open && (
        <ul ref={list} style={{ maxHeight: place.max }} className={`absolute z-20 ${place.up ? 'bottom-full mb-1' : 'mt-1'} w-full min-w-[min(24rem,85vw)] overflow-auto bg-white border border-slate-200 rounded-lg shadow-lg`}>
          {matches.length === 0 && <li className="px-2 py-1.5 text-xs text-slate-400">No matching account</li>}
          {matches.map((a, i) => (
            <li
              key={a.id}
              onMouseDown={(e) => { e.preventDefault(); pick(a) }}
              onMouseEnter={() => setHi(i)}
              className={`px-2 py-1.5 text-sm cursor-pointer ${i === hi ? 'bg-emerald-50' : ''}`}
            >
              {a.code && <span className="font-mono text-xs text-slate-400 mr-2">{a.code}</span>}{a.name}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
