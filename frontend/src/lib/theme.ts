import { useEffect, useSyncExternalStore } from 'react'
import { create } from 'zustand'
import { persist } from 'zustand/middleware'

export type ThemeMode = 'system' | 'light' | 'dark'

/** The theme actually shown: a fixed choice, or the device's setting. */
export const resolveTheme = (mode: ThemeMode, systemDark: boolean): 'light' | 'dark' =>
  mode === 'system' ? (systemDark ? 'dark' : 'light') : mode

/** The choice after the toggle is pressed: system, then light, then dark. */
export const nextMode = (mode: ThemeMode): ThemeMode => (mode === 'system' ? 'light' : mode === 'light' ? 'dark' : 'system')

export const useTheme = create<{ mode: ThemeMode; set: (m: ThemeMode) => void }>()(
  persist((set) => ({ mode: 'system', set: (mode) => set({ mode }) }), { name: 'worthwise-theme' }),
)

const query = () => window.matchMedia('(prefers-color-scheme: dark)')
const subscribe = (cb: () => void) => {
  const q = query()
  q.addEventListener('change', cb)
  return () => q.removeEventListener('change', cb)
}

/** Keeps the `dark` class on the page in step with the choice, and prints on white paper. */
export function useApplyTheme(): void {
  const mode = useTheme((s) => s.mode)
  const systemDark = useSyncExternalStore(subscribe, () => query().matches)
  const theme = resolveTheme(mode, systemDark)
  useEffect(() => {
    const root = document.documentElement
    root.classList.toggle('dark', theme === 'dark')
    const before = () => root.classList.remove('dark')
    const after = () => root.classList.toggle('dark', theme === 'dark')
    window.addEventListener('beforeprint', before)
    window.addEventListener('afterprint', after)
    return () => {
      window.removeEventListener('beforeprint', before)
      window.removeEventListener('afterprint', after)
    }
  }, [theme])
}

/** True while the dark theme is shown (for charts, whose colours are not CSS). */
export function useIsDark(): boolean {
  const mode = useTheme((s) => s.mode)
  const systemDark = useSyncExternalStore(subscribe, () => query().matches)
  return resolveTheme(mode, systemDark) === 'dark'
}
