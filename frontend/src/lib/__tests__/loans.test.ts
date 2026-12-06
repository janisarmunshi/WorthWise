import { describe, expect, it } from 'vitest'
import { loanBody, loanProblem, repaidPercent, type LoanForm } from '@/lib/loans'

const ok: LoanForm = {
  name: 'Car loan', lender: 'HDFC', projectId: 'p', currency: 'INR', principal: '500,000', rate: '9.5', months: '36',
  firstDue: '2027-01-05', emi: '', loanAccountId: '', interestAccountId: '', payAccountId: 'bank', disbursedOn: '',
}

describe('loanProblem', () => {
  it('is null for a complete form', () => {
    expect(loanProblem(ok)).toBeNull()
    expect(loanProblem({ ...ok, rate: '0' })).toBeNull()
  })
  it('says what is missing, in form order', () => {
    expect(loanProblem({ ...ok, name: ' ' })).toMatch(/name/i)
    expect(loanProblem({ ...ok, projectId: '' })).toMatch(/project/i)
    expect(loanProblem({ ...ok, principal: '' })).toMatch(/still owed/i)
    expect(loanProblem({ ...ok, rate: '9,5' })).toMatch(/percentage/i)
    expect(loanProblem({ ...ok, rate: '150' })).toMatch(/percentage/i)
    expect(loanProblem({ ...ok, months: '0' })).toMatch(/installments/i)
    expect(loanProblem({ ...ok, firstDue: '' })).toMatch(/next installment/i)
    expect(loanProblem({ ...ok, payAccountId: '' })).toMatch(/paid from/i)
  })
})

describe('loanBody and progress', () => {
  it('sends plain numbers and leaves the EMI to the server when blank', () => {
    expect(loanBody(ok, 'l', 'i')).toMatchObject({ principal: '500000', annual_rate: '9.5', tenure_months: 36, emi: null, loan_account_id: 'l', interest_account_id: 'i', disbursed_on: null })
    expect(loanBody({ ...ok, emi: '16,000.50', disbursedOn: '2026-12-01' }, 'l', 'i')).toMatchObject({ emi: '16000.50', disbursed_on: '2026-12-01' })
  })
  it('works out how much is repaid', () => {
    expect(repaidPercent('1000', '250')).toBe(75)
    expect(repaidPercent('1000', '1000')).toBe(0)
    expect(repaidPercent('1000', '0')).toBe(100)
    expect(repaidPercent('0', '0')).toBe(0)
  })
})
