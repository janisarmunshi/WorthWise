import { describe, expect, it } from 'vitest'
import { AUDIENCES, countryFor, resolvePublicPath } from '../audiences'

describe('public pages', () => {
  it('sends the old audience pages to their new homes and still credits them', () => {
    expect(resolvePublicPath('/families')).toEqual({ audience: 'ghana', redirectTo: '/ghana/', source: 'page-families' })
    expect(resolvePublicPath('/business/').redirectTo).toBe('/family-business/')
    expect(resolvePublicPath('/business').source).toBe('page-business')
  })
  it('maps each page path to its page and anything else to the general page', () => {
    expect(resolvePublicPath('/nigeria')).toEqual({ audience: 'nigeria', source: 'page-nigeria' })
    expect(resolvePublicPath('/nominee').audience).toBe('nominee')
    expect(resolvePublicPath('/family-business').source).toBe('page-family-business')
    expect(resolvePublicPath('/self-hosting').audience).toBe('self-hosting')
    expect(resolvePublicPath('/')).toEqual({ audience: 'home', source: 'home' })
    expect(resolvePublicPath('/transactions').audience).toBe('home')
  })
  it('fixes the country on country pages only', () => {
    expect(countryFor('ghana')).toBe('gh')
    expect(countryFor('nigeria')).toBe('ng')
    expect(countryFor('india')).toBe('in')
    expect(countryFor('home')).toBeNull()
    expect(countryFor('nominee')).toBeNull()
  })
  it('gives every page its own title and path', () => {
    const pages = Object.values(AUDIENCES)
    expect(new Set(pages.map((p) => p.title)).size).toBe(pages.length)
    expect(new Set(pages.map((p) => p.path)).size).toBe(pages.length)
  })
})
