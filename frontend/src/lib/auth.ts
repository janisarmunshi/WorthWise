// authYantra OIDC Authorization Code + PKCE flow (public client, no client secret).
//
// /oauth/authorize is a full-page-redirect-only endpoint (authYantra 302s to its own
// hosted login/consent UI) — it cannot be called via fetch/XHR. /oauth/token is a plain
// CORS-enabled JSON/form endpoint and is called via fetch for both the initial code
// exchange and refresh.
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

  tokenStore.setAccessToken(tokens.access_token)
  tokenStore.setRefreshToken(tokens.refresh_token ?? null)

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
  tokenStore.setAccessToken(tokens.access_token)
  tokenStore.setRefreshToken(tokens.refresh_token ?? null)
  return true
}

export function signOut(): void {
  tokenStore.clear()
}
