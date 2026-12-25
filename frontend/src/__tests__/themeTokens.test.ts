import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const read = (p: string) => readFileSync(resolve(__dirname, p), 'utf8').replace(/\r\n/g, '\n')
const css = read('../theme.css')

/** the text of the first block that starts with `selector {` */
const block = (selector: string) => {
  const at = css.indexOf(`${selector} {`)
  expect(at, selector).toBeGreaterThanOrEqual(0)
  return css.slice(at, css.indexOf('}', at) + 1)
}
const tokens = (text: string) => Object.fromEntries([...text.matchAll(/--c-([\w-]+):\s*(\d+) (\d+) (\d+);/g)].map((m) => [m[1], [+m[2], +m[3], +m[4]]]))

/** WCAG relative luminance and contrast ratio */
const lum = ([r, g, b]: number[]) => {
  const ch = (v: number) => { const c = v / 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4 }
  return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)
}
const contrast = (a: number[], b: number[]) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05) }

describe('theme tokens', () => {
  const light = tokens(block(':root'))

  it('keeps the dark theme exactly as it was', () => {
    expect(block('.dark').trim()).toBe(read('fixtures/dark-theme.css').trim())
  })

  it('page background is the Bamboo pop page', () => {
    expect(light['slate-50']).toEqual([244, 251, 246])
    expect(light['card']).toEqual([255, 255, 255])
  })

  it('light text tokens reach WCAG AA', () => {
    const texts = ['slate-500', 'slate-600', 'slate-700', 'slate-800', 'slate-900', 'emerald-600', 'emerald-700', 'rose-600', 'red-600', 'sky-700']
    for (const t of texts) {
      for (const bg of ['slate-50', 'card']) {
        expect(contrast(light[t], light[bg]), `${t} on ${bg}`).toBeGreaterThanOrEqual(4.5)
      }
    }
    for (const t of ['emerald-600', 'rose-600', 'sky-700']) {
      expect(contrast(light[t], [255, 255, 255]), `white on ${t}`).toBeGreaterThanOrEqual(4.5)
    }
  })

  it('uses bamboo for the brand accent and mango for amber', () => {
    expect(light['emerald-500']).toEqual([25, 179, 107])
    expect(light['amber-400']).toEqual([255, 182, 39])
  })
})
