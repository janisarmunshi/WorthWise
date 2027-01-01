import { describe, expect, it } from 'vitest'
import { autoSignIn, wantsAutoSignIn } from '../profile'

describe('links from the Hindi pages and invitations', () => {
  it('?signin=1 starts sign-in, ?signup=1 starts sign-up, anything else does nothing', () => {
    expect(autoSignIn('?signin=1')).toBe('signin')
    expect(autoSignIn('?signup=1&src=page-hi')).toBe('signup')
    expect(autoSignIn('?src=page-hi')).toBeNull()
    expect(wantsAutoSignIn('?signup=1')).toBe(true)
    expect(wantsAutoSignIn('?signin=1')).toBe(true)
    expect(wantsAutoSignIn('')).toBe(false)
  })
})
