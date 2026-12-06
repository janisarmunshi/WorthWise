import { describe, expect, it } from 'vitest'
import { hasContent, openingRowProblem, projectNameFor } from '@/lib/onboarding'

describe('set-up helpers', () => {
  it('names the first project after the kind of organization', () => {
    expect(projectNameFor('personal')).toBe('Personal')
    expect(projectNameFor('family')).toBe('Family')
    expect(projectNameFor('business')).toBe('Business')
  })
  it('ignores an empty bank account row and explains an incomplete one', () => {
    expect(openingRowProblem({ name: '', currency: 'AED', balance: '' })).toBeNull()
    expect(openingRowProblem({ name: '', currency: 'AED', balance: '100' })).toMatch(/name/i)
    expect(openingRowProblem({ name: 'Mashreq', currency: '', balance: '' })).toMatch(/currency/i)
    expect(openingRowProblem({ name: 'Mashreq', currency: 'AED', balance: '1,2' })).toBeNull()
    expect(openingRowProblem({ name: 'Mashreq', currency: 'AED', balance: 'abc' })).toMatch(/number/i)
  })
  it('accepts a bank account with no balance yet', () => {
    expect(openingRowProblem({ name: 'Mashreq', currency: 'AED', balance: '' })).toBeNull()
    expect(hasContent({ name: ' ', currency: 'AED', balance: '5' })).toBe(false)
    expect(hasContent({ name: 'Mashreq', currency: 'AED', balance: '' })).toBe(true)
  })
})
