import { describe, expect, it } from 'vitest'
import { keepNomineeToken, nomineeStatus, ownerStatus, pickerProjects, projectLabel, scopeText, takeNomineeToken } from '@/lib/nominee'
import { NOMINEE_PERMISSIONS } from '@/lib/store'

const mem = () => { const m = new Map<string, string>(); return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), removeItem: (k: string) => void m.delete(k) } }

describe('nominee', () => {
  it('describes each state in plain words', () => {
    expect(ownerStatus({ status: 'invited', requested_by: null, opens_at: null })).toMatch(/not accepted/i)
    expect(ownerStatus({ status: 'invited', requested_by: null, opens_at: null, notified: false, inactivity_days: 90 }))
      .toBe('Not told yet. They are emailed only after you have been away for 90 days')
    expect(ownerStatus({ status: 'requested', requested_by: 'request', opens_at: '2026-12-20T10:00:00Z' })).toMatch(/unless you refuse/i)
    expect(ownerStatus({ status: 'requested', requested_by: 'inactivity', opens_at: '2026-12-20T10:00:00Z' })).toMatch(/signing in cancels/i)
    expect(nomineeStatus({ status: 'ready', opens_at: null }, 7)).toMatch(/7 days later/)
    expect(nomineeStatus({ status: 'open', opens_at: null }, 1)).toMatch(/read-only/i)
  })
  it('describes a nominee scope', () => {
    expect(scopeText(true, [])).toBe('All projects')
    expect(scopeText(false, ['India', 'UAE'])).toBe('India, UAE')
    expect(scopeText(false, [])).toBe('No projects')
  })
  it('keeps the emailed token across sign-in, once', () => {
    const s = mem()
    expect(keepNomineeToken('?token=abcdefghijk123', s)).toBe(true)
    expect(keepNomineeToken('?token=<bad>', s)).toBe(false)
    expect(takeNomineeToken(s)).toBe('abcdefghijk123')
    expect(takeNomineeToken(s)).toBeNull()
  })
  it('gives a nominee read permissions only', () => {
    expect(NOMINEE_PERMISSIONS).not.toContain('transaction.create')
    expect(NOMINEE_PERMISSIONS).toContain('vault.read')
  })
})

describe('project picker for a nominee', () => {
  const live = [{ id: 'a', name: 'Home' }, { id: 'b', name: 'Shop' }]
  it('adds chosen projects that are archived, labelled, after the live ones', () => {
    const chosen = [{ id: 'b', name: 'Shop', archived: false }, { id: 'c', name: 'Old flat', archived: true }]
    expect(pickerProjects(live, chosen)).toEqual([{ id: 'a', name: 'Home' }, { id: 'b', name: 'Shop' }, { id: 'c', name: 'Old flat (archived)' }])
  })
  it('lists only live projects when nothing archived is chosen', () => {
    expect(pickerProjects(live, [])).toEqual(live)
  })
  it('labels an archived project in the nominee list', () => {
    expect(projectLabel({ name: 'Old flat', archived: true })).toBe('Old flat (archived)')
    expect(projectLabel({ name: 'Home', archived: false })).toBe('Home')
  })
})
