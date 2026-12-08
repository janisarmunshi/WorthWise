import { describe, expect, it } from 'vitest'
import { ACCESS_LEVELS, accessLabel, suggestedLevel } from '@/lib/access'

describe('access levels', () => {
  it('offers every level the server knows, least access first', () => {
    expect(ACCESS_LEVELS.map((l) => l.value)).toEqual(['none', 'viewer', 'editor', 'manager'])
  })
  it('names a level in plain words', () => {
    expect(accessLabel('editor')).toBe('Enter entries')
    expect(accessLabel('viewer')).toBe('View only')
  })
  it('suggests entering for editors and viewing for viewers', () => {
    expect(suggestedLevel('editor')).toBe('editor')
    expect(suggestedLevel('viewer')).toBe('viewer')
    expect(suggestedLevel(null)).toBe('editor')
  })
})
