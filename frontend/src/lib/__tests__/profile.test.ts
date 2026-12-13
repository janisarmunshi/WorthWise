import { describe, expect, it } from 'vitest'
import { displayName, passwordChangeUrl } from '@/lib/profile'

describe('passwordChangeUrl', () => {
  it('prefers an exact reset page, then the console, then the sign-in server', () => {
    const all = { passwordUrl: 'https://auth.example.com/account/password', consoleUrl: 'https://auth.example.com/console', issuer: 'https://auth.example.com' }
    expect(passwordChangeUrl(all)).toBe('https://auth.example.com/account/password')
    expect(passwordChangeUrl({ ...all, passwordUrl: '' })).toBe('https://auth.example.com/console')
    expect(passwordChangeUrl({ issuer: 'https://auth.example.com' })).toBe('https://auth.example.com')
  })
  it('only ever sends the user to a web address', () => {
    expect(passwordChangeUrl({ passwordUrl: 'javascript:alert(1)', consoleUrl: ' ', issuer: undefined })).toBeNull()
    expect(passwordChangeUrl({})).toBeNull()
  })
})

describe('displayName', () => {
  it('uses the name, then the email, then the id', () => {
    expect(displayName({ name: 'Alice', email: 'a@x.io', sub: 's' })).toBe('Alice')
    expect(displayName({ name: null, email: 'a@x.io', sub: 's' })).toBe('a@x.io')
    expect(displayName({ name: null, email: null, sub: 's' })).toBe('s')
    expect(displayName(null)).toBe('')
  })
})

import { wantsAutoSignIn } from '@/lib/profile'
describe('wantsAutoSignIn', () => {
  it('is on only for signin=1', () => {
    expect(wantsAutoSignIn('?signin=1')).toBe(true)
    expect(wantsAutoSignIn('')).toBe(false)
    expect(wantsAutoSignIn('?signin=0')).toBe(false)
  })
})
