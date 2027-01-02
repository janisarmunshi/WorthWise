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

  it('never counts a Zakat page, nor names one as where a visit came from', () => {
    const tag = umamiTag(ID)
    expect(tag).toContain('data-before-send="cpUmamiBeforeSend"')
    // the hook is defined before the tracker loads
    const inline = /<script>([\s\S]*?)<\/script>/.exec(tag)
    expect(inline).not.toBeNull()
    expect(tag.indexOf('<script>')).toBeLessThan(tag.indexOf('src="/u/script.js"'))
    const win: { cpUmamiBeforeSend?: (type: string, p: Record<string, unknown> | null) => unknown } = {}
    new Function('window', inline![1])(win)
    const send = win.cpUmamiBeforeSend!
    expect(send('event', { url: '/zakat' })).toBe(false)
    expect(send('event', { url: '/zakat/settings' })).toBe(false)
    expect(send('event', { url: '/zakat?x=1' })).toBe(false)
    expect(send('event', { url: '/zakatx', referrer: '' })).toEqual({ url: '/zakatx', referrer: '' })
    expect(send('event', { url: '/' })).toEqual({ url: '/' })
    expect(send('event', { url: '/investments', referrer: '/zakat' })).toEqual({ url: '/investments', referrer: '' })
    expect(send('event', { url: '/investments', referrer: 'https://www.google.com/' })).toEqual({ url: '/investments', referrer: 'https://www.google.com/' })
    expect(send('event', null)).toBe(null)
    // the live tracker sends the page as a full address (new URL(href).toString()), same-site referrers as paths
    expect(send('event', { url: 'https://countpanda.com/zakat' })).toBe(false)
    expect(send('event', { url: 'https://countpanda.com/zakat/settings' })).toBe(false)
    expect(send('event', { url: 'https://countpanda.com/zakatx' })).toEqual({ url: 'https://countpanda.com/zakatx' })
    expect(send('event', { url: 'https://countpanda.com/investments', referrer: 'https://countpanda.com/zakat' }))
      .toEqual({ url: 'https://countpanda.com/investments', referrer: '' })
    expect(send('event', { url: 'https://countpanda.com/', referrer: 'https://www.google.com/search' }))
      .toEqual({ url: 'https://countpanda.com/', referrer: 'https://www.google.com/search' })
  })

  it('refuses anything but a website id, so a bad setting cannot put markup in every page', () => {
    expect(() => umamiTag('"><script>alert(1)</script>')).toThrow(/website id/)
    expect(() => umamiTag('not-an-id')).toThrow(/website id/)
  })
})
