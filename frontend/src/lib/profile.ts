/** Where "Change password" sends the user: an exact reset page if one is configured, otherwise the
 *  authYantra console, otherwise the sign-in server itself. Passwords live only in authYantra. */
export function passwordChangeUrl(env: { passwordUrl?: string; consoleUrl?: string; issuer?: string }): string | null {
  for (const candidate of [env.passwordUrl, env.consoleUrl, env.issuer]) {
    const url = candidate?.trim()
    if (url && /^https?:\/\//i.test(url)) return url
  }
  return null
}

/** The name to show for a signed-in user: their name, else their email, else their id. */
export const displayName = (c: { name: string | null; email: string | null; sub: string } | null): string => c?.name || c?.email || c?.sub || ''

/** True when the address asks for sign-in to start by itself (the link that follows joining by invitation). */
export const wantsAutoSignIn = (search: string): boolean => new URLSearchParams(search).get('signin') === '1'
