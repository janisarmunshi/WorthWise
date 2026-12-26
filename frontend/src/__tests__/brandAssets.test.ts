import { existsSync, readFileSync, statSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const root = resolve(__dirname, '../..')
const read = (p: string) => readFileSync(resolve(root, p), 'utf8')

describe('CountPanda brand assets', () => {
  it('colours the manifest and the browser bar bamboo', () => {
    const manifest = JSON.parse(read('public/site.webmanifest'))
    expect(manifest.name).toBe('CountPanda')
    expect(manifest.short_name).toBe('CountPanda')
    expect(manifest.theme_color).toBe('#19B36B')
    expect(manifest.background_color).toBe('#F4FBF6')
    expect(read('index.html')).toContain('name="theme-color" content="#19B36B"')
  })
  it('uses the owner-supplied panda face for the tab icon, with nothing of the old drawn mark or passbook stamp', () => {
    const svg = read('public/favicon.svg')
    expect(svg).toContain('#1F2421')
    expect(svg).toContain('#FF8E86')
    expect(svg).not.toContain('#19B36B')
    expect(svg).not.toContain('#2B1D16')
    expect(svg).not.toContain('#C9A227')
  })
  it('keeps the browser-tab and home-screen icons linked from the page', () => {
    const html = read('index.html')
    for (const href of ['/favicon.ico', '/favicon.svg', '/favicon-32x32.png', '/favicon-16x16.png', '/apple-touch-icon.png', '/site.webmanifest']) {
      expect(html, href).toContain(`href="${href}"`)
    }
  })
  it('ships every icon the manifest names', () => {
    const manifest = JSON.parse(read('public/site.webmanifest'))
    for (const icon of manifest.icons as { src: string }[]) {
      const file = resolve(root, 'public', icon.src.replace(/^\//, ''))
      expect(existsSync(file), icon.src).toBe(true)
      expect(statSync(file).size).toBeGreaterThan(200)
    }
  })
  it('loads no fonts from Google', () => {
    const html = read('index.html')
    expect(html).not.toContain('fonts.googleapis.com')
    expect(html).not.toContain('fonts.gstatic.com')
  })
})
