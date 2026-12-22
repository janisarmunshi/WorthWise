import type { ReactNode } from 'react'
import { useIsDark } from '@/lib/theme'
import { formatMoney } from '@/lib/money'
import { goToTab } from '@/lib/nav'

export const card = 'bg-white rounded-xl border border-slate-200 p-4'
export const money = (v: string | null | undefined, currency: string | null) => (v === null || v === undefined ? '—' : formatMoney(v, currency))
export const sign = (v: string) => (v.startsWith('-') ? v.slice(1) : v)
export const isNeg = (v: string) => v.startsWith('-')
export const isZero = (v: string) => /^-?0(\.0*)?$/.test(v)

/** A theme colour (an `--c-*` token) as a CSS colour, read again when the theme changes. */
export function useTokens<K extends string>(names: Record<K, string>): Record<K, string> {
  const dark = useIsDark()
  const root = typeof document === 'undefined' ? null : getComputedStyle(document.documentElement)
  void dark // re-read on theme change
  return Object.fromEntries(Object.entries(names).map(([k, v]) => [k, `rgb(${(root?.getPropertyValue(`--c-${v}`) || '120 120 120').trim()})`])) as Record<K, string>
}

export function CardHead({ title, link, tab }: { title: string; link?: string; tab?: string }) {
  return (
    <div className="flex items-center justify-between gap-2">
      <h3 className="text-sm font-medium text-slate-600">{title}</h3>
      {link && tab && <button type="button" className="text-xs text-emerald-700 hover:text-emerald-900" onClick={() => goToTab(tab)}>{link}</button>}
    </div>
  )
}

export function Bar({ percent, tone = 'bg-emerald-600', label }: { percent: number; tone?: string; label?: string }) {
  return (
    <div className="h-2 rounded-full bg-slate-100 mt-1.5" role={label ? 'img' : undefined} aria-label={label} aria-hidden={label ? undefined : true}>
      <div className={`h-2 rounded-full ${tone}`} style={{ width: `${Math.max(0, Math.min(100, percent))}%` }} />
    </div>
  )
}

export const Empty = ({ children }: { children: ReactNode }) => <p className="text-sm text-slate-500 mt-2">{children}</p>
export const Loading = () => <p className="text-sm text-slate-400 mt-2">Loading…</p>
