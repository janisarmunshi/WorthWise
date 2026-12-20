import { describe, expect, it } from 'vitest'
import { COUNTRY_SETS } from '../countries'
import { familyFeatures } from '../familyFeatures'

describe('features for families', () => {
  it('leads with six plain-English cards, in the country\'s own currency', () => {
    const gh = familyFeatures(COUNTRY_SETS.gh)
    expect(gh).toHaveLength(6)
    expect(gh.map((f) => f.title)).toEqual([
      'One total in GH₵', 'Share the house fund only', 'A private part that stays private',
      'Nominee access', 'Land papers and account numbers kept safe', 'Invite family on WhatsApp',
    ])
    expect(familyFeatures(COUNTRY_SETS.ng)[0].title).toBe('One total in ₦')
    expect(familyFeatures(COUNTRY_SETS.in)[0].title).toBe('One total in ₹')
  })
  it('uses no ledger words a family would not use', () => {
    const words = familyFeatures(COUNTRY_SETS.gh).map((f) => `${f.title} ${f.text}`).join(' ')
    expect(words).not.toMatch(/\b(journal|ledger|account codes?|void|reverse|opening balance|audit)\b/i)
  })
})
