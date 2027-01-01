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
  })
  it('has a not-found page that search engines are told to skip', () => {
    const nf = [...pages(), ...articles()].find((p) => p.path === '/404')!
    expect(nf.head).toContain('<meta name="robots" content="noindex" />')
    expect(nf.head).toContain('<title>Page not found | CountPanda</title>')
    expect(nf.body).toContain('href="/"')
    expect(nf.body).toContain('href="/articles/"')
  })
})
