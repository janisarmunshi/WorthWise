import { describe, expect, it } from 'vitest'
import { COUNTRY_SETS, PER_BASE, chosenCountry, detectCountry, rememberCountry, type Country } from '../countries'

describe('country detection', () => {
  it('reads Nigeria, India or Ghana from the browser time zone and languages', () => {
    expect(detectCountry('Africa/Lagos', ['en-GB'])).toBe('ng')
    expect(detectCountry('Europe/London', ['en-NG'])).toBe('ng')
    expect(detectCountry('Asia/Dubai', [])).toBe('in')
    expect(detectCountry('Asia/Calcutta', [])).toBe('in')
    expect(detectCountry(undefined, ['hi-IN'])).toBe('in')
    expect(detectCountry('Europe/London', ['en-GB'])).toBe('gh')
    expect(detectCountry('America/New_York', ['en-US'])).toBe('gh')
    expect(detectCountry('Africa/Accra', [])).toBe('gh')
  })
  it('prefers a stored choice and ignores a bad or unreadable one', () => {
    expect(chosenCountry({ getItem: () => 'ng' }, 'Europe/London', ['en-GB'])).toBe('ng')
    expect(chosenCountry({ getItem: () => 'xx' }, 'Asia/Kolkata', [])).toBe('in')
    expect(chosenCountry({ getItem: () => { throw new Error('blocked') } }, undefined, [])).toBe('gh')
  })
  it('remembers a choice under ww-country and survives blocked storage', () => {
    const saved: Record<string, string> = {}
    rememberCountry('in', { setItem: (k, v) => { saved[k] = v } })
    expect(saved['ww-country']).toBe('in')
    expect(() => rememberCountry('gh', { setItem: () => { throw new Error('full') } })).not.toThrow()
  })
})

describe('country sets', () => {
  it('gives each set three cards, five rows, one house and one private row, all in known currencies', () => {
    for (const c of Object.keys(COUNTRY_SETS) as Country[]) {
      const s = COUNTRY_SETS[c]
      expect(s.cards).toHaveLength(3)
      expect(s.rows).toHaveLength(5)
      expect(s.rows.filter((r) => r.scope === 'house')).toHaveLength(1)
      expect(s.rows.filter((r) => r.scope === 'private')).toHaveLength(1)
      for (const r of s.rows) expect(PER_BASE[r.currency], r.currency).toBeGreaterThan(0)
      expect(PER_BASE[s.home]).toBeGreaterThan(0)
    }
  })
  it('uses the marketing copy for Ghana word for word', () => {
    expect(COUNTRY_SETS.gh.headline).toBe('Family money in GH₵, £ and $. One clear total.')
    expect(COUNTRY_SETS.gh.sub).toBe('Savings in Accra, salary in London, land back home. Share the house fund with family, keep your private money private. No bank login.')
    expect(COUNTRY_SETS.gh.cards[0].text).toBe('GH₵, £, $, €, CFA. Net worth in the currency you think in.')
    expect(COUNTRY_SETS.gh.cards[1].text).toBe('House in Ghana. Life in London. Kept apart, or seen together.')
  })
})
