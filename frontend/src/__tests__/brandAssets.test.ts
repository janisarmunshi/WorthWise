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
  it('draws the panda mark in ink and bamboo, with nothing of the passbook stamp', () => {
    const svg = read('public/favicon.svg')
    expect(svg).toContain('#1A1A1A')
    expect(svg).toContain('#19B36B')
    expect(svg).not.toContain('#2B1D16')
    expect(svg).not.toContain('#C9A227')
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
