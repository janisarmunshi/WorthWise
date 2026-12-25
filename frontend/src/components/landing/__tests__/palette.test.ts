import { readdirSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const src = resolve(__dirname, '../../..')
const read = (p: string) => readFileSync(resolve(src, p), 'utf8')

const landingFiles = readdirSync(resolve(src, 'components/landing')).filter((f) => f.endsWith('.tsx')).map((f) => `components/landing/${f}`)
const publicFiles = [...landingFiles, 'articles/ArticlePages.tsx', 'components/InstallButton.tsx']

/** the landing and article rules of theme.css: from the landing comment to the end of the file */
const publicCss = () => {
  const css = read('theme.css')
  const at = css.indexOf('/* public landing page')
  expect(at).toBeGreaterThan(0)
  return css.slice(at)
}

const PASSBOOK = ['#2B1D16', '#EFE6D8', '#C9A227', '#8A6A12', '#F7F2EA', '#B3261E', '#B8A88E', '#5E4A3C', '#CDBFAA', '#d9b443', '#DCCFBB', '#6B4F10', '#3d2a20']

describe('public page palette', () => {
  it('public pages use none of the passbook colours', () => {
    const found: string[] = []
    for (const f of publicFiles) {
      const text = read(f).toLowerCase()
      for (const hex of PASSBOOK) if (text.includes(hex.toLowerCase())) found.push(`${f}: ${hex}`)
    }
    const css = publicCss().toLowerCase()
    for (const hex of PASSBOOK) if (css.includes(hex.toLowerCase())) found.push(`theme.css: ${hex}`)
    expect(found).toEqual([])
  })

  it('public pages use the Bamboo pop colours', () => {
    const text = (read('components/landing/Landing.tsx') + read('components/landing/PassbookHero.tsx') + publicCss()).toUpperCase()
    expect(text).toMatch(/#19B36B|#0E8250/)
    expect(text).toContain('#FFB627')
  })
})
