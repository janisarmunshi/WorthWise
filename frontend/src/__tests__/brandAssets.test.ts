import { existsSync, readFileSync, statSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const root = resolve(__dirname, '../..')
const read = (p: string) => readFileSync(resolve(root, p), 'utf8')

describe('passbook brand assets', () => {
  it('colours the manifest and the browser bar cocoa', () => {
    const manifest = JSON.parse(read('public/site.webmanifest'))
    expect(manifest.theme_color).toBe('#2B1D16')
    expect(manifest.background_color).toBe('#2B1D16')
    expect(read('index.html')).toContain('name="theme-color" content="#2B1D16"')
  })
  it('draws the mark in cocoa and gold, with nothing of the old teal', () => {
    const svg = read('public/favicon.svg')
    expect(svg).toContain('#2B1D16')
    expect(svg).toContain('#C9A227')
    expect(svg).not.toContain('#0E3B39')
  })
  it('ships every icon the manifest names', () => {
    const manifest = JSON.parse(read('public/site.webmanifest'))
    for (const icon of manifest.icons as { src: string }[]) {
      const file = resolve(root, 'public', icon.src.replace(/^\//, ''))
      expect(existsSync(file), icon.src).toBe(true)
      expect(statSync(file).size).toBeGreaterThan(200)
    }
  })
})
