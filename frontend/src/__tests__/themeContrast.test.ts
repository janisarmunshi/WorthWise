import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { contrast, hue, readVars, type Rgb } from './contrast'

const css = readFileSync(resolve(__dirname, '../theme.css'), 'utf8')
const light = readVars(css, ':root')
const dark = readVars(css, '.dark')
const WHITE: Rgb = [255, 255, 255]
const TEXT = ['slate-400', 'slate-500', 'slate-600', 'slate-700', 'slate-800', 'slate-900', 'emerald-700', 'rose-700', 'red-700', 'amber-800']
const near = (a: Rgb, b: Rgb, d: number) => a.every((v, i) => Math.abs(v - b[i]) <= d)

describe('passbook colour tokens', () => {
  it('keeps every light text shade at 4.5:1 on page, card and input', () => {
    for (const t of TEXT) for (const bg of [light['slate-50'], WHITE, light['slate-100']]) {
      expect(contrast(light[t], bg), `${t} on ${bg}`).toBeGreaterThanOrEqual(4.5)
    }
  })
  it('keeps every dark text shade at 4.5:1 on page, card and input', () => {
    for (const t of TEXT) for (const bg of [dark['slate-50'], dark['card'], dark['slate-100']]) {
      expect(contrast(dark[t], bg), `${t} on ${bg}`).toBeGreaterThanOrEqual(4.5)
    }
  })
  it('keeps white button text readable on the brand button in both themes', () => {
    expect(contrast(WHITE, light['emerald-600'])).toBeGreaterThanOrEqual(4.5)
    expect(contrast(WHITE, dark['emerald-600'])).toBeGreaterThanOrEqual(4.5)
    expect(contrast(WHITE, light['rose-600'])).toBeGreaterThanOrEqual(4.5)
  })
  it('is cocoa on paper, not slate', () => {
    expect(near(light['slate-900'], [43, 29, 22], 12)).toBe(true)
    const p = light['slate-50']
    expect(p[0] >= 235 && p[0] > p[2]).toBe(true)
  })
  it('has a brand ink that is no longer green', () => {
    const h = hue(light['emerald-700'])
    expect(h).toBeGreaterThanOrEqual(15)
    expect(h).toBeLessThanOrEqual(45)
  })
})

describe('black and violet dark theme', () => {
  it('is near-black with charcoal cards', () => {
    for (const k of ['slate-50', 'card']) expect(Math.max(...dark[k]), k).toBeLessThanOrEqual(36)
  })
  it('uses a violet accent', () => {
    for (const k of ['emerald-600', 'emerald-700']) {
      expect(hue(dark[k]), k).toBeGreaterThanOrEqual(255)
      expect(hue(dark[k]), k).toBeLessThanOrEqual(285)
    }
  })
  it('shows gains in green in the dark, and in the brand ink in the light', () => {
    const h = hue(dark['gain'])
    expect(h >= 120 && h <= 160).toBe(true)
    expect(light['gain']).toEqual(light['emerald-700'])
    for (const bg of [dark['slate-50'], dark['card'], dark['slate-100']]) expect(contrast(dark['gain'], bg)).toBeGreaterThanOrEqual(4.5)
  })
})
