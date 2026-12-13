import { describe, expect, it } from 'vitest'
import { AUDIENCES, audienceFromPath } from '../audiences'

describe('audience pages', () => {
  it('maps each path to its page and anything else to the general page', () => {
    expect(audienceFromPath('/families')).toBe('families')
    expect(audienceFromPath('/business/')).toBe('business')
    expect(audienceFromPath('/self-hosting')).toBe('self-hosting')
    expect(audienceFromPath('/')).toBe('home')
    expect(audienceFromPath('/transactions')).toBe('home')
  })
  it('gives every page its own title, headline and path', () => {
    const pages = Object.values(AUDIENCES)
    expect(new Set(pages.map((p) => p.title)).size).toBe(pages.length)
    expect(new Set(pages.map((p) => p.headline)).size).toBe(pages.length)
    expect(new Set(pages.map((p) => p.path)).size).toBe(pages.length)
  })
})
