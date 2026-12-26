import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { authorizeParams, decodeJwtPayload, handleCallback, listMyOrgs, refreshAccessToken, revokeAndSignOut, switchOrg, tokenStore } from '../auth'
import { orgKey, useSession } from '../store'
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

const tokenResp = (access: string, refresh?: string) =>
  new Response(JSON.stringify({ access_token: access, token_type: 'bearer', expires_in: 900, refresh_token: refresh }), { status: 200 })

describe('orgKey', () => {
  it('scopes keys by org so another org never shares a cache entry', () => {
    expect(orgKey('a', 'accounts')).not.toEqual(orgKey('b', 'accounts'))
    expect(orgKey('a', 'transactions', 'p1')).toEqual(['org', 'a', 'transactions', 'p1'])
  })
})

describe('switchOrg ordering and robustness', () => {
  it('runs beforeApply (cache clear) before the new identity reaches the session', async () => {
    tokenStore.setAccessToken(makeJwt({ org_id: 'old' }))
    useSession.setState({ orgId: 'old' })
    const order: string[] = []
    const unsub = useSession.subscribe((st, prev) => {
      if (st.orgId !== prev.orgId) order.push('identity')
    })
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(tokenResp(makeJwt({ org_id: 'new' }), 'r2')))
    await switchOrg('new', () => order.push('clear'))
    unsub()
    expect(order).toEqual(['clear', 'identity'])
  })

  it('waits for an in-flight refresh and is not undone by it', async () => {
    tokenStore.setRefreshToken('r1')
    let resolveRefresh!: (r: Response) => void
    const fetchMock = vi
      .fn()
      .mockImplementationOnce(() => new Promise<Response>((res) => (resolveRefresh = res)))
      .mockResolvedValueOnce(tokenResp(makeJwt({ org_id: 'new' }), 'r3'))
    vi.stubGlobal('fetch', fetchMock)
    const refresh = refreshAccessToken()
    const sw = switchOrg('new')
    resolveRefresh(tokenResp(makeJwt({ org_id: 'old' }), 'r2'))
    await Promise.all([refresh, sw])
    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(useSession.getState().orgId).toBe('new')
    expect(localStorage.getItem('worthwise-refresh-token')).toBe('r3')
  })

  it('ignores a refresh that completes after a switch started elsewhere', async () => {
    tokenStore.setRefreshToken('r1')
    let resolveRefresh!: (r: Response) => void
    vi.stubGlobal('fetch', vi.fn().mockImplementationOnce(() => new Promise<Response>((res) => (resolveRefresh = res))))
    const refresh = refreshAccessToken()
    // a newer token generation (e.g. a switch finishing) invalidates the older refresh
    tokenStore.setAccessToken(makeJwt({ org_id: 'new' }))
    useSession.setState({ orgId: 'new' })
    ;(await import('../auth')).bumpTokenGeneration()
    resolveRefresh(tokenResp(makeJwt({ org_id: 'old' }), 'r2'))
    await refresh
    expect(useSession.getState().orgId).toBe('new')
  })

  it('keeps the stored refresh token when the response has none', async () => {
    tokenStore.setRefreshToken('keepme')
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(tokenResp(makeJwt({ org_id: 'o' }))))
    await refreshAccessToken()
    expect(localStorage.getItem('worthwise-refresh-token')).toBe('keepme')
  })

  it('listMyOrgs refreshes once and retries on 401', async () => {
    tokenStore.setAccessToken('expired')
    tokenStore.setRefreshToken('r1')
    const orgs = [{ id: 'o', name: 'O', role: 'owner', is_default: true }]
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response('{}', { status: 401 }))
      .mockResolvedValueOnce(tokenResp(makeJwt({ org_id: 'o' }), 'r2'))
      .mockResolvedValueOnce(new Response(JSON.stringify(orgs), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    await expect(listMyOrgs()).resolves.toEqual(orgs)
    expect(fetchMock).toHaveBeenCalledTimes(3)
    expect(fetchMock.mock.calls[2][1].headers.Authorization).toBe(`Bearer ${tokenStore.getAccessToken()}`)
  })

  it('listMyOrgs asks authYantra only for orgs connected to CountPanda', async () => {
    tokenStore.setAccessToken('acc')
    const fetchMock = vi.fn().mockResolvedValue(new Response('[]', { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    await listMyOrgs()
    expect(fetchMock.mock.calls[0][0]).toBe(`${ISSUER}/auth/my-orgs?client_id=client_test`)
  })
})

describe('signing in again after signing out', () => {
  const ok = () => vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{}', { status: 200 })))

  it('a normal sign-in does not ask for the password again', () => {
    expect(authorizeParams({}, 's', 'c').get('prompt')).toBeNull()
  })

  it('after signing out, the next sign-in asks for the password, not the remembered session', async () => {
    tokenStore.setRefreshToken('refresh-1')
    ok()
    await revokeAndSignOut()
    expect(authorizeParams({}, 's', 'c').get('prompt')).toBe('login')
  })

  it('once signed in again, later sign-ins go back to normal', async () => {
    ok()
    await revokeAndSignOut()
    sessionStorage.setItem('worthwise-pkce', JSON.stringify({ verifier: 'v', state: 'st' }))
    const access = makeJwt({ sub: 'u1', org_id: 'o1', permissions: [] })
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ access_token: access, refresh_token: 'r2', token_type: 'Bearer', expires_in: 3600 }), { status: 200 })))
    await handleCallback('code', 'st')
    expect(authorizeParams({}, 's', 'c').get('prompt')).toBeNull()
  })
})
