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
function applyTokens(tokens: TokenResponse): void {
  tokenStore.setAccessToken(tokens.access_token)
  tokenStore.setRefreshToken(tokens.refresh_token ?? null)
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

export async function startLogin(): Promise<void> {
  const verifier = generateCodeVerifier()
  const challenge = await generateCodeChallenge(verifier)
  const state = randomState()
  sessionStorage.setItem(PKCE_STORAGE_KEY, JSON.stringify({ verifier, state }))

  const params = new URLSearchParams({
    response_type: 'code',
    client_id: CLIENT_ID,
    redirect_uri: REDIRECT_URI,
    scope: 'openid profile email offline_access',
    state,
    code_challenge: challenge,
    code_challenge_method: 'S256',
  })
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

  return tokens.id_token ? decodeIdToken(tokens.id_token) : { sub: 'unknown', email: null, name: null }
}

export async function refreshAccessToken(): Promise<boolean> {
  const refreshToken = tokenStore.getRefreshToken()
  if (!refreshToken) return false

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
  if (!resp.ok) {
    tokenStore.clear()
    return false
  }
  const tokens = (await resp.json()) as TokenResponse
  applyTokens(tokens)
  return true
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
  const resp = await fetch(`${ISSUER}/auth/my-orgs`, {
    headers: { Authorization: `Bearer ${tokenStore.getAccessToken() ?? ''}` },
  })
  if (!resp.ok) throw new Error(`my-orgs failed: ${resp.status}`)
  return (await resp.json()) as MyOrg[]
}

// Ask authYantra for a token pair scoped to another org. The caller must clear the query cache.
export async function switchOrg(orgId: string): Promise<void> {
  const resp = await fetch(`${ISSUER}/auth/switch-org/${encodeURIComponent(orgId)}`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${tokenStore.getAccessToken() ?? ''}`,
    },
    body: JSON.stringify({ client_id: CLIENT_ID }),
  })
  if (!resp.ok) throw new SwitchOrgError(resp.status)
  applyTokens((await resp.json()) as TokenResponse)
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
  }
}
