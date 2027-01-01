import { describe, expect, it } from 'vitest'
import { articles, pages } from '@/prerender'

describe('ready-made pages', () => {
  it('each page states its language, country pages with their country', () => {
    const lang = (path: string) => [...pages(), ...articles()].find((p) => p.path === path)!.lang
    expect(lang('/')).toBe('en')
    expect(lang('/india')).toBe('en-IN')
    expect(lang('/ghana')).toBe('en-GH')
    expect(lang('/nigeria')).toBe('en-NG')
    expect(lang('/nominee')).toBe('en')
    expect(lang('/articles')).toBe('en')
    expect(lang('/privacy')).toBe('en')
    expect(lang('/hi')).toBe('hi-IN')
    expect(lang('/hi/nominee')).toBe('hi-IN')
    expect(lang('/features')).toBe('en')
  })
  it('Hindi pages load the Devanagari font sheet and ship no app script; the India page keeps the app', () => {
    const all = [...pages(), ...articles()]
    const hi = all.find((p) => p.path === '/hi')!
    expect(hi.app).toBe(false)
    expect(hi.head).toContain('href="/fonts/devanagari.css"')
    expect(all.find((p) => p.path === '/india')!.app).toBe(true)
    expect(all.find((p) => p.path === '/india')!.head).not.toContain('devanagari')
  })
  it('has a not-found page that search engines are told to skip', () => {
    const nf = [...pages(), ...articles()].find((p) => p.path === '/404')!
    expect(nf.head).toContain('<meta name="robots" content="noindex" />')
    expect(nf.head).toContain('<title>Page not found | CountPanda</title>')
    expect(nf.body).toContain('href="/"')
    expect(nf.body).toContain('href="/articles/"')
  })
})
