import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { decodeJwtPayload, revokeAndSignOut, switchOrg, tokenStore } from '../auth'
import { useSession } from '../store'
import { api } from '../api'

function makeJwt(payload: Record<string, unknown>): string {
  const b64 = (o: unknown) =>
    Buffer.from(JSON.stringify(o), 'utf-8').toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
  return `${b64({ alg: 'none' })}.${b64(payload)}.sig`
}

const ISSUER = 'https://auth.test'

beforeEach(() => {
  localStorage.clear()
  tokenStore.clear()
  useSession.setState({ claims: null, orgId: null, orgRole: null, permissions: [], productAdmin: false })
})
afterEach(() => vi.unstubAllGlobals())

describe('decodeJwtPayload', () => {
  it('decodes base64url payloads including unicode', () => {
    const jwt = makeJwt({ sub: 'u1', org_id: 'o1', name: 'Zoë ✓', permissions: ['a?>b'] })
    expect(decodeJwtPayload(jwt)).toMatchObject({ sub: 'u1', org_id: 'o1', name: 'Zoë ✓', permissions: ['a?>b'] })
  })
  it('returns null for malformed tokens', () => {
    expect(decodeJwtPayload('garbage')).toBeNull()
    expect(decodeJwtPayload('a.!!!.c')).toBeNull()
  })
})

describe('revokeAndSignOut', () => {
  it('POSTs once to /oauth/revoke with the refresh token, then clears local state', async () => {
    tokenStore.setAccessToken('acc')
    tokenStore.setRefreshToken('refresh-1')
    const fetchMock = vi.fn().mockResolvedValue(new Response('{}', { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    await revokeAndSignOut()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe(`${ISSUER}/oauth/revoke`)
    expect(init.method).toBe('POST')
    const body = new URLSearchParams(init.body as URLSearchParams)
    expect(body.get('token')).toBe('refresh-1')
    expect(body.get('token_type_hint')).toBe('refresh_token')
    expect(body.get('client_id')).toBe('client_test')
    expect(localStorage.getItem('worthwise-refresh-token')).toBeNull()
    expect(tokenStore.getAccessToken()).toBeNull()
  })

  it('still clears local state when the revoke call fails', async () => {
    tokenStore.setRefreshToken('refresh-1')
    useSession.setState({ orgId: 'o1' })
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('network down')))
    await expect(revokeAndSignOut()).resolves.toBeUndefined()
    expect(localStorage.getItem('worthwise-refresh-token')).toBeNull()
    expect(useSession.getState().orgId).toBeNull()
  })
})

describe('switchOrg', () => {
  it('sends a JSON body with client_id, stores tokens and updates orgId', async () => {
    tokenStore.setAccessToken(makeJwt({ org_id: 'old' }))
    const access = makeJwt({ sub: 'u1', org_id: 'org-2', org_role: 'editor', permissions: ['x'], product_admin: false })
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ access_token: access, token_type: 'bearer', expires_in: 900, refresh_token: 'r2' }), { status: 200 }),
    )
    vi.stubGlobal('fetch', fetchMock)
    await switchOrg('org-2')
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe(`${ISSUER}/auth/switch-org/org-2`)
    expect(init.headers['Content-Type']).toBe('application/json')
    expect(init.headers.Authorization).toMatch(/^Bearer /)
    expect(JSON.parse(init.body)).toEqual({ client_id: 'client_test' })
    expect(tokenStore.getAccessToken()).toBe(access)
    expect(localStorage.getItem('worthwise-refresh-token')).toBe('r2')
    expect(useSession.getState()).toMatchObject({ orgId: 'org-2', orgRole: 'editor', permissions: ['x'] })
  })

  it('throws and keeps the current org on 403', async () => {
    tokenStore.setRefreshToken('keep')
    useSession.setState({ orgId: 'o1' })
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{}', { status: 403 })))
    await expect(switchOrg('o2')).rejects.toMatchObject({ status: 403 })
    expect(useSession.getState().orgId).toBe('o1')
    expect(localStorage.getItem('worthwise-refresh-token')).toBe('keep')
  })
})

describe('api request interceptor', () => {
  it('sends Authorization but no X-Household-Id', async () => {
    tokenStore.setAccessToken('tok')
    let seen: Record<string, unknown> = {}
    const res = await api.get('/ping', {
      adapter: async (config) => {
        seen = config.headers.toJSON()
        return { data: {}, status: 200, statusText: 'OK', headers: {}, config }
      },
    })
    expect(res.status).toBe(200)
    expect(seen['Authorization']).toBe('Bearer tok')
    expect(Object.keys(seen).map((k) => k.toLowerCase())).not.toContain('x-household-id')
  })
})
