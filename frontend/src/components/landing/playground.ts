import { convert } from './sampleMath'
import sample from './sample.json'

export type Viewer = 'owner' | 'member'
export interface PlayInput { salary: string; privatePct: number; viewer: Viewer; currency: string }
export interface PlayRow { name: string; primary: number; secondary: number; total: number }
export interface PlayBooks { rows: PlayRow[]; netWorth: { primary: number; secondary: number; total: number }; salaryPrimary: number; salarySecondary: number }

const SALARY_ACCOUNT = 'Dubai'
const SALARY_CURRENCY = 'AED'

/** Reads a typed salary: commas are ignored, anything that is not a non-negative number becomes 0. */
export function parseSalary(raw: string): number {
  // plain digits, with comma or space thousands separators and an optional decimal part; nothing else (no 1e9, no 0x10)
  const t = raw.trim()
  if (!/^\d+(?:[ ,]\d+)*(?:\.\d+)?$/.test(t)) return 0
  const n = Number(t.replace(/[ ,]/g, ''))
  return Number.isFinite(n) && n > 0 ? Math.round(n) : 0
}

/** The sample books in one currency, with the salary split into primary and secondary parts. */
export function playgroundBooks(input: PlayInput): PlayBooks {
  const perBase: Record<string, number> = sample.per_base
  const salary = parseSalary(input.salary)
  const pct = Math.min(100, Math.max(0, input.privatePct))
  const salarySecondary = Math.round((salary * pct) / 100)
  const salaryPrimary = salary - salarySecondary
  const shown = (secondary: number) => (input.viewer === 'member' ? 0 : secondary)

  const rows: PlayRow[] = sample.accounts.map((a) => {
    const isSalary = a.name.includes(SALARY_ACCOUNT) && a.currency === SALARY_CURRENCY
    const primaryAed = isSalary ? a.amount + salaryPrimary : a.amount
    const primary = Math.round(convert(primaryAed, a.currency, input.currency, perBase))
    const secondary = isSalary ? Math.round(convert(shown(salarySecondary), SALARY_CURRENCY, input.currency, perBase)) : 0
    return { name: a.name, primary, secondary, total: primary + secondary }
  })

  const primary = rows.reduce((s, r) => s + r.primary, 0)
  const secondary = rows.reduce((s, r) => s + r.secondary, 0)
  return {
    rows,
    netWorth: { primary, secondary, total: primary + secondary },
    salaryPrimary,
    salarySecondary,
  }
}
