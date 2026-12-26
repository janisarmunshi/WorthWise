// authYantra OIDC Authorization Code + PKCE flow (public client, no client secret).
//
// /oauth/authorize is a full-page-redirect-only endpoint (authYantra 302s to its own
// hosted login/consent UI) — it cannot be called via fetch/XHR. /oauth/token is a plain
// CORS-enabled JSON/form endpoint and is called via fetch for both the initial code
// exchange and refresh.
import { useSession, NO_ORG } from './store'
import { generateCodeChallenge, generateCodeVerifier, randomState } from './pkce'

const ISSUER = import.meta.env.VITE_OIDC_ISSUER as string
const CLIENT_ID = import.meta.env.VITE_OIDC_CLIENT_ID as string
const REDIRECT_URI = import.meta.env.VITE_OIDC_REDIRECT_URI as string

const PKCE_STORAGE_KEY = 'worthwise-pkce'
const REFRESH_TOKEN_STORAGE_KEY = 'worthwise-refresh-token'
// Set on sign-out. authYantra remembers its own session in this browser, so without this the next
// sign-in would go straight through without the password.
const SIGNED_OUT_KEY = 'countpanda-signed-out'

function signedOutMark(): boolean {
  try { return localStorage.getItem(SIGNED_OUT_KEY) === '1' } catch { return false }
}
function setSignedOutMark(on: boolean): void {
  try {
    if (on) localStorage.setItem(SIGNED_OUT_KEY, '1')
    else localStorage.removeItem(SIGNED_OUT_KEY)
  } catch { /* storage blocked: sign-in still works, it just may not ask for the password */ }
}

export interface Claims {
  sub: string
  email: string | null
  name: string | null
}

interface TokenResponse {
  access_token: string
  token_type: string
  expires_in: number
  refresh_token?: string
  scope?: string
  id_token?: string
}

// The access token never touches persistent storage — only kept in memory for the
// life of the tab. The refresh token is what survives a browser restart.
let accessToken: string | null = null

export const tokenStore = {
  getAccessToken: () => accessToken,
  setAccessToken: (token: string | null) => {
    accessToken = token
  },
  getRefreshToken: () => localStorage.getItem(REFRESH_TOKEN_STORAGE_KEY),
  setRefreshToken: (token: string | null) => {
    if (token) localStorage.setItem(REFRESH_TOKEN_STORAGE_KEY, token)
    else localStorage.removeItem(REFRESH_TOKEN_STORAGE_KEY)
  },
  clear: () => {
    accessToken = null
    localStorage.removeItem(REFRESH_TOKEN_STORAGE_KEY)
  },
}

function decodeIdToken(idToken: string): Claims {
  const payload = JSON.parse(atob(idToken.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')))
  return { sub: payload.sub, email: payload.email ?? null, name: payload.name ?? null }
}

export function decodeJwtPayload(token: string): Record<string, any> | null {
  try {
    const part = token.split('.')[1]
    if (!part) return null
    const b64 = part.replace(/-/g, '+').replace(/_/g, '/')
    const bin = atob(b64 + '='.repeat((4 - (b64.length % 4)) % 4))
    const json = new TextDecoder().decode(Uint8Array.from(bin, (c) => c.charCodeAt(0)))
    const parsed = JSON.parse(json)
    return parsed && typeof parsed === 'object' ? parsed : null
  } catch {
    return null
  }
}

// Store a fresh token pair and re-derive the org identity from the access token claims.
// Bumped whenever a token pair is applied or invalidated; a refresh that started under an
// older generation must not overwrite what a newer switch/login stored.
let tokenGeneration = 0
export const bumpTokenGeneration = () => ++tokenGeneration

function applyTokens(tokens: TokenResponse): void {
  bumpTokenGeneration()
  tokenStore.setAccessToken(tokens.access_token)
  // Keep the existing refresh token when the response doesn't rotate it.
  if (tokens.refresh_token) tokenStore.setRefreshToken(tokens.refresh_token)
  const p = decodeJwtPayload(tokens.access_token)
  useSession.getState().setOrgIdentity(
    p
      ? {
          orgId: typeof p.org_id === 'string' ? p.org_id : null,
          orgRole: typeof p.org_role === 'string' ? p.org_role : null,
          permissions: Array.isArray(p.permissions) ? p.permissions.map(String) : [],
          productAdmin: p.product_admin === true,
        }
      : NO_ORG,
  )
}

type LoginOptions = { signup?: boolean; reauth?: boolean; returnTo?: string }

/** The /oauth/authorize query. After a sign-out it asks authYantra for the password again. */
export function authorizeParams(opts: LoginOptions, state: string, challenge: string): URLSearchParams {
  const params = new URLSearchParams({
    response_type: 'code',
    client_id: CLIENT_ID,
    redirect_uri: REDIRECT_URI,
    scope: 'openid profile email offline_access',
    state,
    code_challenge: challenge,
    code_challenge_method: 'S256',
  })
  // authYantra opens its Register tab first for "Create free account"
  if (opts.signup) params.set('screen_hint', 'signup')
  // ask authYantra for the password again (before showing vault items, or after signing out)
  if (opts.reauth || signedOutMark()) params.set('prompt', 'login')
  return params
}

export async function startLogin(opts: LoginOptions = {}): Promise<void> {
  const verifier = generateCodeVerifier()
  const challenge = await generateCodeChallenge(verifier)
  const state = randomState()
  sessionStorage.setItem(PKCE_STORAGE_KEY, JSON.stringify({ verifier, state }))

  const params = authorizeParams(opts, state, challenge)
  // where to come back to after the sign-in round trip (a path inside CountPanda only)
  if (opts.returnTo && /^\/[A-Za-z0-9/_-]*$/.test(opts.returnTo)) {
    try { sessionStorage.setItem('ww-return-to', opts.returnTo) } catch { /* fine */ }
  }
  window.location.href = `${ISSUER}/oauth/authorize?${params.toString()}`
}

export class CallbackError extends Error {}

export async function handleCallback(code: string, state: string): Promise<Claims> {
  const raw = sessionStorage.getItem(PKCE_STORAGE_KEY)
  sessionStorage.removeItem(PKCE_STORAGE_KEY)
  if (!raw) throw new CallbackError('missing PKCE state; start over')
  const { verifier, state: expectedState } = JSON.parse(raw) as { verifier: string; state: string }
  if (state !== expectedState) throw new CallbackError('state mismatch; possible CSRF, start over')

  const body = new URLSearchParams({
    grant_type: 'authorization_code',
    code,
    redirect_uri: REDIRECT_URI,
    client_id: CLIENT_ID,
    code_verifier: verifier,
  })
  const resp = await fetch(`${ISSUER}/oauth/token`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body,
  })
  if (!resp.ok) throw new CallbackError(`token exchange failed: ${resp.status}`)
  const tokens = (await resp.json()) as TokenResponse

  applyTokens(tokens)
  setSignedOutMark(false)

  return tokens.id_token ? decodeIdToken(tokens.id_token) : { sub: 'unknown', email: null, name: null }
}

let refreshInFlight: Promise<boolean> | null = null

export function refreshAccessToken(): Promise<boolean> {
  refreshInFlight ??= doRefresh().finally(() => {
    refreshInFlight = null
  })
  return refreshInFlight
}

async function doRefresh(): Promise<boolean> {
  const refreshToken = tokenStore.getRefreshToken()
  if (!refreshToken) return false
  const generation = tokenGeneration

  const body = new URLSearchParams({
    grant_type: 'refresh_token',
    refresh_token: refreshToken,
    client_id: CLIENT_ID,
  })
  const resp = await fetch(`${ISSUER}/oauth/token`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body,
  })
  // A newer token pair was applied while this was in flight: drop the stale result.
  if (generation !== tokenGeneration) return true
  if (!resp.ok) {
    tokenStore.clear()
    return false
  }
  applyTokens((await resp.json()) as TokenResponse)
  return true
}

// fetch with the in-memory Bearer token; on a 401 refresh once and retry once.
async function authedFetch(url: string, init: RequestInit = {}): Promise<Response> {
  const send = () =>
    fetch(url, {
      ...init,
      headers: { ...(init.headers as Record<string, string>), Authorization: `Bearer ${tokenStore.getAccessToken() ?? ''}` },
    })
  const resp = await send()
  if (resp.status !== 401) return resp
  return (await refreshAccessToken()) ? send() : resp
}

export class SwitchOrgError extends Error {
  constructor(public status: number) {
    super(`switch-org failed: ${status}`)
  }
}

export interface MyOrg {
  id: string
  name: string
  role: string
  is_default: boolean
}

export async function listMyOrgs(): Promise<MyOrg[]> {
  // Only orgs that are CountPanda tenants: other authYantra orgs can't be switched into.
  const resp = await authedFetch(`${ISSUER}/auth/my-orgs?client_id=${encodeURIComponent(CLIENT_ID)}`)
  if (!resp.ok) throw new Error(`my-orgs failed: ${resp.status}`)
  return (await resp.json()) as MyOrg[]
}

// Ask authYantra for a token pair scoped to another org. `beforeApply` runs after the new
// tokens arrive but before the new identity is published, so the caller can clear its query
// cache first and mounted views never render old-org data under the new org.
export async function switchOrg(orgId: string, beforeApply?: () => void): Promise<void> {
  // Let any refresh already in flight settle so it cannot overwrite the switched tokens.
  if (refreshInFlight) await refreshInFlight.catch(() => undefined)
  const resp = await authedFetch(`${ISSUER}/auth/switch-org/${encodeURIComponent(orgId)}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ client_id: CLIENT_ID }),
  })
  if (!resp.ok) throw new SwitchOrgError(resp.status)
  const tokens = (await resp.json()) as TokenResponse
  beforeApply?.()
  applyTokens(tokens)
}

// Best-effort server-side revoke of the refresh token; local state is always cleared.
export async function revokeAndSignOut(): Promise<void> {
  const refreshToken = tokenStore.getRefreshToken()
  try {
    if (refreshToken) {
      await fetch(`${ISSUER}/oauth/revoke`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: new URLSearchParams({ token: refreshToken, token_type_hint: 'refresh_token', client_id: CLIENT_ID }),
      })
    }
  } catch {
    // ignore: revoke is best effort
  } finally {
    tokenStore.clear()
    useSession.getState().signOut()
    setSignedOutMark(true)
  }
}
