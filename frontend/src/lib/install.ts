import { useEffect, useState, useSyncExternalStore } from 'react'

/** Installing CountPanda on a phone or computer. Chrome and Edge offer an install prompt we hold back and show
 * behind our own button; iPhone Safari has no prompt, so it gets a one-time hint about the Share menu.
 * No service worker: nothing is cached, so figures are never served stale. */

interface InstallPromptEvent extends Event { prompt: () => Promise<void>; userChoice?: Promise<{ outcome: string }> }

let held: InstallPromptEvent | null = null
const listeners = new Set<() => void>()
const changed = () => listeners.forEach((l) => l())

export function captureInstallPrompt(win: Window): void {
  win.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault()
    held = e as InstallPromptEvent
    changed()
  })
  win.addEventListener('appinstalled', () => { held = null; changed() })
}

export function hasInstallPrompt(): boolean {
  return held !== null
}

/** iPhone or iPad Safari. iPads ask for desktop sites by default, so their Safari says "Macintosh":
 * a Mac with a touch screen is an iPad. */
export function isIosSafari(ua: string, touchPoints = 0): boolean {
  const ios = /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && touchPoints > 1)
  return ios && /Safari\//.test(ua) && !/CriOS|FxiOS|EdgiOS|OPiOS|Chrome\//.test(ua)
}

export function isStandalone(win: Window): boolean {
  const nav = win.navigator as Navigator & { standalone?: boolean }
  return win.matchMedia?.('(display-mode: standalone)').matches === true || nav.standalone === true
}

const HINT_KEY = 'ww-ios-hint-dismissed'

export function iosHintDismissed(storage: Pick<Storage, 'getItem'> | undefined = safeStorage()): boolean {
  try { return storage?.getItem(HINT_KEY) === '1' } catch { return false }
}

export function rememberIosHintDismissed(storage: Pick<Storage, 'setItem'> | undefined = safeStorage()): void {
  try { storage?.setItem(HINT_KEY, '1') } catch { /* storage blocked: the hint comes back next visit */ }
}

function safeStorage(): Storage | undefined {
  try { return typeof localStorage === 'undefined' ? undefined : localStorage } catch { return undefined }
}

const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l) } }

export function useInstall(): { canInstall: boolean; install: () => Promise<void>; showIosHint: boolean; dismissIosHint: () => void } {
  const canInstall = useSyncExternalStore(subscribe, hasInstallPrompt, () => false)
  const [showIosHint, setShowIosHint] = useState(false)
  useEffect(() => {
    setShowIosHint(isIosSafari(navigator.userAgent, navigator.maxTouchPoints ?? 0) && !isStandalone(window) && !iosHintDismissed())
  }, [])
  const install = async () => {
    const e = held
    if (!e) return
    held = null
    changed()
    await e.prompt()
  }
  const dismissIosHint = () => { rememberIosHintDismissed(); setShowIosHint(false) }
  return { canInstall, install, showIosHint, dismissIosHint }
}
