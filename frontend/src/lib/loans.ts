import { normalizeAmount, toUnits } from './txnForm'

export interface LoanForm {
  name: string
  lender: string
  projectId: string
  currency: string
  principal: string
  rate: string
  months: string
  firstDue: string
  emi: string
  /** "" means create an account for the loan under Loans. */
  loanAccountId: string
  /** "" means create one under Loan Interest. */
  interestAccountId: string
  payAccountId: string
  /** A new loan: the day the money arrived. Blank for a loan already in the books. */
  disbursedOn: string
}

/** Why the loan cannot be saved yet, in the order the form is filled; null when it can. */
export function loanProblem(f: LoanForm): string | null {
  if (!f.name.trim()) return 'Give the loan a name, for example "Car loan".'
  if (!f.projectId) return 'Choose a project.'
  if (!f.currency) return 'Choose the loan currency.'
  if (toUnits(f.principal) <= 0n) return 'Enter the amount still owed.'
  if (!/^\d+(\.\d{1,4})?$/.test(f.rate.trim()) || Number(f.rate) > 100) return 'Enter the yearly interest rate as a percentage, such as 9.5 (0 for none).'
  if (!/^[1-9]\d{0,2}$/.test(f.months.trim()) || Number(f.months) > 600) return 'Enter the number of monthly installments left, such as 36.'
  if (!f.firstDue) return 'Choose the date of the next installment.'
  if (f.emi.trim() && toUnits(f.emi) <= 0n) return 'The EMI must be more than zero, or leave it blank to work it out.'
  if (!f.payAccountId) return 'Choose the account the installments are paid from.'
  return null
}

export function loanBody(f: LoanForm, loanAccountId: string, interestAccountId: string) {
  return {
    name: f.name.trim(),
    lender: f.lender.trim() || null,
    project_id: f.projectId,
    currency: f.currency,
    principal: normalizeAmount(f.principal) ?? f.principal.trim(),
    annual_rate: f.rate.trim(),
    tenure_months: Number(f.months),
    first_due: f.firstDue,
    emi: f.emi.trim() ? normalizeAmount(f.emi) ?? f.emi.trim() : null,
    loan_account_id: loanAccountId,
    interest_account_id: interestAccountId,
    pay_account_id: f.payAccountId,
    disbursed_on: f.disbursedOn || null,
  }
}

/** Share of the original principal already repaid, 0 to 100. */
export function repaidPercent(principal: string, outstanding: string): number {
  const p = toUnits(principal)
  if (p <= 0n) return 0
  const left = toUnits(outstanding)
  return Math.max(0, Math.min(100, Number(((p - left) * 100n) / p)))
}
