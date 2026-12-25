import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { SITE } from '@/components/landing/seo'

const src = resolve(__dirname, '..')

/** every source file a visitor's page or the app can show text from */
const sources = (dir: string): string[] => readdirSync(dir).flatMap((name) => {
  const p = join(dir, name)
  if (statSync(p).isDirectory()) return name === '__tests__' ? [] : sources(p)
  return /\.(ts|tsx|json)$/.test(name) ? [p] : []
})

/** drop comments so notes about the old name do not count; keeps strings like 'https://...' intact */
const code = (text: string) => text.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|\s)\/\/.*$/gm, '$1')

describe('CountPanda rename', () => {
  it('no visible WorthWise left in the web app', () => {
    const left = sources(src).filter((f) => code(readFileSync(f, 'utf8')).includes('WorthWise')).map((f) => f.slice(src.length + 1))
    expect(left).toEqual([])
  })
  it('site address is countpanda.com', () => {
    expect(SITE).toBe('https://countpanda.com')
    const env = readFileSync(resolve(src, '../.env.production'), 'utf8')
    expect(env).not.toContain('marketmantra.tech')
    expect(env).toContain('https://countpanda.com/callback')
    expect(env).toContain('https://auth.marketyantra.com')
  })
})
