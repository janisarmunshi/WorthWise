import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { INFO } from '@/lib/info'
import { GUIDES } from '@/components/landing/guides'

const tabs = [...readFileSync(resolve(__dirname, '../../App.tsx'), 'utf8').matchAll(/\{ key: '([a-z-]+)', label:/g)].map((m) => m[1])
const FIELDS = ['field.rate', 'field.project', 'field.secondary', 'field.frequency', 'field.loanSchedule', 'field.openingBalance', 'field.statementBalance']

describe('info coverage', () => {
  it('finds the tabs', () => expect(tabs.length).toBeGreaterThan(15))
  it('explains every screen', () => {
    expect(tabs.filter((t) => !(`${t}.screen` in INFO))).toEqual([])
  })
  it('explains the important fields', () => {
    expect(FIELDS.filter((f) => !(f in INFO))).toEqual([])
  })
  it('links only guides that exist', () => {
    const ids = new Set(GUIDES.map((g) => g.id))
    expect(Object.entries(INFO).filter(([, e]) => e.guide && !ids.has(e.guide)).map(([k]) => k)).toEqual([])
  })
  it('gives every entry what it is, how to use it and an example', () => {
    expect(Object.entries(INFO).filter(([, e]) => !e.title || !e.what || e.how.length === 0 || e.how.some((h) => !h) || !e.example).map(([k]) => k)).toEqual([])
  })
  it('tells people to use the Change button for a projected figure', () => {
    const how = INFO['budget.projected'].how.join(' ')
    expect(how).toContain('Change')
    expect(how).not.toContain('click it')
  })
  it('explains the words in the Against plan column', () => {
    const e = INFO['budget.difference']
    expect(e.title).toBe('Against plan')
    for (const w of ['left', 'over', 'to come', 'short', 'extra']) expect([e.what, ...e.how].join(' ')).toContain(w)
  })
  it('explains In advance for, with an example', () => {
    const e = INFO['txn.advance']
    expect(e.title).toBe('In advance for')
    expect(e.example).toContain('January')
  })
})
