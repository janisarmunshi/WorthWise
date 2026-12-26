import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { Logo } from './Logo'

const imgs = (html: string) => [...html.matchAll(/<img[^>]*>/g)].map((m) => m[0])

describe('Logo', () => {
  it('shows the panda mark and the CountPanda wordmark pictures', () => {
    const tags = imgs(renderToStaticMarkup(<Logo />))
    expect(tags.some((t) => /src="[^"]*mark[^"]*"/.test(t) && !t.includes('wordmark'))).toBe(true)
    expect(tags.some((t) => t.includes('wordmark') && t.includes('alt="CountPanda"'))).toBe(true)
  })
  it('keeps the name for screen readers when only the mark shows', () => {
    const html = renderToStaticMarkup(<Logo showName={false} />)
    expect(html).not.toContain('wordmark')
    expect(html).toContain('<span class="sr-only">CountPanda</span>')
  })
  it('uses only the white-text wordmark on dark backgrounds', () => {
    const words = imgs(renderToStaticMarkup(<Logo tone="paper" />)).filter((t) => t.includes('wordmark'))
    expect(words).toHaveLength(1)
    expect(words[0]).toContain('wordmark-white')
  })
})
