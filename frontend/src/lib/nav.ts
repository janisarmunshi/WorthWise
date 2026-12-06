/** Page addresses: every tab has its own path, so pages can be bookmarked and Back works. */

export const DEFAULT_TAB = 'dashboard'

/** `/accounts` → `accounts`; `/`, `/callback` and unknown paths → null. */
export function tabFromPath(pathname: string, keys: readonly string[]): string | null {
  const first = pathname.split('/').filter(Boolean)[0]
  return first && keys.includes(first) ? first : null
}

/** The address of a tab; the default tab keeps the plain `/`. */
export function pathForTab(key: string): string {
  return key === DEFAULT_TAB ? '/' : `/${key}`
}

/** Opens a tab from anywhere in the app (the shell listens for the history change). */
export function goToTab(key: string): void {
  window.history.pushState({}, '', pathForTab(key))
  window.dispatchEvent(new PopStateEvent('popstate'))
}
