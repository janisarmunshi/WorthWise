import { describe, expect, it } from 'vitest'
import { otherOrgs } from '@/lib/orgs'

const orgs = [{ id: 'a', name: 'Mine' }, { id: 'b', name: 'My Household' }]

describe('otherOrgs', () => {
  it('lists the organizations other than the current one', () => {
    expect(otherOrgs(orgs, 'a')).toEqual([{ id: 'b', name: 'My Household' }])
  })
  it('is empty with one organization, no list yet, or no current organization', () => {
    expect(otherOrgs([orgs[0]], 'a')).toEqual([])
    expect(otherOrgs(undefined, 'a')).toEqual([])
    expect(otherOrgs(orgs, null)).toEqual([])
  })
})
