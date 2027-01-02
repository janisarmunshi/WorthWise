import { describe, expect, it } from 'vitest'
import { umamiTag } from '../umami'

const ID = '2f4a1c9e-8b3d-4e6f-9a1b-0c2d3e4f5a6b'

describe('Umami visit counter tag', () => {
  it('is empty when no website id is set, so dev and test builds count nothing', () => {
    expect(umamiTag('')).toBe('')
    expect(umamiTag(undefined)).toBe('')
  })

  it('loads the script from our own address and sends visits back to it', () => {
    const tag = umamiTag(ID)
    expect(tag).toContain('src="/u/script.js"')
    expect(tag).toContain('data-host-url="https://countpanda.com/u"')
    expect(tag).toContain(`data-website-id="${ID}"`)
    expect(tag).toContain(' defer ')
    expect(tag).not.toMatch(/https?:\/\/(?!countpanda\.com)/) // no other host
  })

  it('never sends what follows ? or # (our links can carry private tokens there) and honours Do Not Track', () => {
    const tag = umamiTag(ID)
    expect(tag).toContain('data-exclude-search="true"')
    expect(tag).toContain('data-exclude-hash="true"')
    expect(tag).toContain('data-do-not-track="true"')
  })

  it('refuses anything but a website id, so a bad setting cannot put markup in every page', () => {
    expect(() => umamiTag('"><script>alert(1)</script>')).toThrow(/website id/)
    expect(() => umamiTag('not-an-id')).toThrow(/website id/)
  })
})
