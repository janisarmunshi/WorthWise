import { wantsAutoSignIn } from './profile'

/** Whether the first screen can show at once: no sign-in to finish, no session to renew, none to drop. */
export function startsReady(pathname: string, search: string, signedIn: boolean, hasAccessToken: boolean): boolean {
  if (pathname === '/callback' || wantsAutoSignIn(search)) return false
  return !signedIn || hasAccessToken
}
