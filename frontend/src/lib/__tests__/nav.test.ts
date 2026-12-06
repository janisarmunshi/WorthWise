import { describe, expect, it } from 'vitest'
import { pathForTab, tabFromPath } from '@/lib/nav'

const keys = ['dashboard', 'transactions', 'accounts', 'reports']

describe('tab addresses', () => {
  it('reads the tab from the path', () => {
    expect(tabFromPath('/accounts', keys)).toBe('accounts')
    expect(tabFromPath('/reports/', keys)).toBe('reports')
    expect(tabFromPath('/reports/net-worth', keys)).toBe('reports')
  })
  it('gives nothing for the home page, the sign-in callback and unknown paths', () => {
    expect(tabFromPath('/', keys)).toBeNull()
    expect(tabFromPath('/callback', keys)).toBeNull()
    expect(tabFromPath('/nope', keys)).toBeNull()
  })
  it('keeps the plain address for the first tab', () => {
    expect(pathForTab('dashboard')).toBe('/')
    expect(pathForTab('transactions')).toBe('/transactions')
    expect(pathForTab('accounts')).toBe('/accounts')
  })
})
