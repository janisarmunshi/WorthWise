import { describe, expect, it } from 'vitest'
import { canAct, formFromTemplate, formFromTransaction, formTotals, normalizeAmount, reversePreview, templateLines, toBody, toUnits, emptyForm, rebalance, nextDirection, rememberProject, startProject, oneSidedSplit, type FormRow } from '@/lib/txnForm'
import type { Template, Transaction, TxnLine } from '@/lib/api'
import { localToday } from '@/lib/dates'

function line(over: Partial<TxnLine> = {}): TxnLine {
  return {
    id: 'l', account_id: 'a1', direction: 'debit', amount: '100.0000', primary_amount: '100.0000',
    shadow_amount: '0.0000', restricted: false, memo: null, ...over,
  }
}
function txn(over: Partial<Transaction> = {}): Transaction {
  return {
    id: 't1', date: '2026-01-05', description: 'Rent', currency: 'INR', status: 'posted', project_id: 'p1',
    notes: 'n', reference_no: 'R1', payee_id: 'py1', payee_name: 'Landlord', replaces_id: null,
    replaced_by_id: null, reversed_by_id: null, reversal_of_id: null, voided_at: null, void_reason: null, is_opening: false,
    attachment_name: null, has_attachment: false,
    lines: [line(), line({ id: 'l2', account_id: 'a2', direction: 'credit' })], ...over,
  }
}
const today = localToday()

describe('formFromTransaction', () => {
  it('correct keeps the date and copies fields and lines', () => {
    const f = formFromTransaction(txn(), 'correct')
    expect(f.date).toBe('2026-01-05')
    expect(f.payee_id).toBe('py1')
    expect(f.reference_no).toBe('R1')
    expect(f.notes).toBe('n')
    expect(f.lines).toHaveLength(2)
    expect(f.lines[1]).toMatchObject({ account_id: 'a2', direction: 'credit', amount: '100.0000' })
  })
  it('duplicate sets today', () => {
    const f = formFromTransaction(txn(), 'duplicate')
    expect(f.date).toBe(today)
    expect(f.payee_id).toBe('py1')
    expect(f.status).toBe('posted')
  })
  it('keeps a split as the primary amount', () => {
    const f = formFromTransaction(
      txn({ lines: [line({ shadow_amount: '40', primary_amount: '60' }), line({ direction: 'credit' })] }),
      'correct',
    )
    expect(f.lines[0].split_primary).toBe('60')
    expect(f.lines[1].split_primary).toBe('')
  })
})

describe('formFromTemplate', () => {
  it('maps template lines with blank amounts allowed', () => {
    const t: Template = {
      id: 't', name: 'Rent', project_id: 'p1', description: 'Monthly rent', payee_id: 'py1',
      lines: [{ account_id: 'a1', direction: 'debit', amount: '500', memo: 'm' }, { account_id: 'a2', direction: 'credit' }],
    }
    const f = formFromTemplate(t)
    expect(f.description).toBe('Monthly rent')
    expect(f.payee_id).toBe('py1')
    expect(f.project_id).toBe('p1')
    expect(f.date).toBe(today)
    expect(f.lines[0]).toMatchObject({ account_id: 'a1', amount: '500', memo: 'm' })
    expect(f.lines[1].amount).toBe('')
  })
})

describe('reversePreview', () => {
  it('swaps directions', () => {
    expect(reversePreview(txn())).toEqual([
      { account_id: 'a1', direction: 'credit' },
      { account_id: 'a2', direction: 'debit' },
    ])
  })
})

describe('canAct', () => {
  const perms = ['transaction.create']
  it('draft: edit and void only', () => {
    expect(canAct(txn({ status: 'draft' }), perms)).toEqual({ edit: true, void: true, correct: false, reverse: false })
  })
  it('posted: void, correct, reverse', () => {
    expect(canAct(txn(), perms)).toEqual({ edit: false, void: true, correct: true, reverse: true })
  })
  it('void entry: nothing', () => {
    expect(canAct(txn({ status: 'void' }), perms)).toEqual({ edit: false, void: false, correct: false, reverse: false })
  })
  it('needs transaction.create', () => {
    expect(canAct(txn(), [])).toEqual({ edit: false, void: false, correct: false, reverse: false })
  })
  it('reversed entry: nothing (void the reversal first)', () => {
    expect(canAct(txn({ reversed_by_id: 'r1' }), perms)).toEqual({ edit: false, void: false, correct: false, reverse: false })
  })
  it('a reversal can be voided or reversed but not corrected', () => {
    expect(canAct(txn({ reversal_of_id: 'o1' }), perms)).toEqual({ edit: false, void: true, correct: false, reverse: true })
  })
  it('restricted lines do not change the offered actions (R11)', () => {
    const lines = [line({ restricted: true, shadow_amount: null }), line({ direction: 'credit' })]
    expect(canAct(txn({ lines }), perms)).toEqual({ edit: false, void: true, correct: true, reverse: true })
    expect(canAct(txn({ status: 'draft', lines }), perms)).toEqual({ edit: true, void: true, correct: false, reverse: false })
  })
})

describe('money helpers', () => {
  it('normalizeAmount adds a leading zero and strips commas', () => {
    expect(normalizeAmount('.5')).toBe('0.5')
    expect(normalizeAmount('1,000')).toBe('1000')
    expect(normalizeAmount('12.')).toBe('12')
    expect(normalizeAmount('abc')).toBeNull()
    expect(normalizeAmount('-3')).toBeNull()
  })
  it('toUnits handles .5, commas and truncates beyond 4 decimals', () => {
    expect(toUnits('.5')).toBe(5000n)
    expect(toUnits('1,000')).toBe(10000000n)
    expect(toUnits('1.23456')).toBe(12345n)
    expect(toUnits('x')).toBe(0n)
  })
  it('formTotals compares exactly', () => {
    const r = (direction: 'debit' | 'credit', amount: string) => ({ key: amount + direction, account_id: 'a', direction, amount, split_primary: '', memo: '' })
    expect(formTotals([r('debit', '0.1'), r('debit', '0.2'), r('credit', '.3')]).balanced).toBe(true)
    expect(formTotals([r('debit', '1'), r('credit', '2')]).balanced).toBe(false)
    expect(formTotals([]).balanced).toBe(false)
  })
  it('toBody normalises amounts and omits empty optional fields', () => {
    const f = emptyForm('p1')
    f.lines[0] = { ...f.lines[0], account_id: 'a1', amount: '1,000', split_primary: '.5', memo: ' m ' }
    f.lines[1] = { ...f.lines[1], account_id: 'a2', amount: '1000' }
    const b = toBody(f, 'posted')
    expect(b.lines[0]).toMatchObject({ amount: '1000', split_mode: 'absolute', split_primary: '0.5', memo: 'm' })
    expect(b.lines[1].split_mode).toBeUndefined()
    expect(b.payee_id).toBeNull()
    expect(b.notes).toBeNull()
  })
})

describe('templateLines', () => {
  const row = (over: Partial<FormRow> = {}): FormRow => ({
    key: 'k', account_id: 'a1', direction: 'debit', amount: '1,000', split_primary: '', memo: ' m ', ...over,
  })
  it('a split row stores only its primary part (never the full amount)', () => {
    expect(templateLines([row({ amount: '1234.56', split_primary: '600' })])).toEqual([
      { account_id: 'a1', direction: 'debit', amount: '600', memo: 'm' },
    ])
  })
  it('plain rows keep their amount; blank amounts and accountless rows are dropped', () => {
    expect(templateLines([row(), row({ account_id: '' }), row({ amount: ' ', memo: '' })])).toEqual([
      { account_id: 'a1', direction: 'debit', amount: '1000', memo: 'm' },
      { account_id: 'a1', direction: 'debit', amount: null, memo: null },
    ])
  })
})

describe('auto balancing', () => {
  const row = (key: string, direction: 'debit' | 'credit', amount = '', over: Partial<FormRow> = {}): FormRow => ({
    key, account_id: 'a', direction, amount, split_primary: '', memo: '', ...over,
  })
  const amounts = (rows: FormRow[]) => rows.map((r) => r.amount)
  /** Types into one row, the way the form does. */
  const type = (rows: FormRow[], key: string, amount: string) =>
    rebalance(rows.map((r) => (r.key === key ? { ...r, amount, auto: false } : r)), key)

  it('fills the credit with the debit just typed', () => {
    const rows = type([row('d', 'debit'), row('c', 'credit')], 'd', '1,000')
    expect(amounts(rows)).toEqual(['1,000', '1000'])
    expect(rows[1].auto).toBe(true)
  })
  it('works the other way round too', () => {
    expect(amounts(type([row('d', 'debit'), row('c', 'credit')], 'c', '.5'))).toEqual(['0.5', '.5'])
  })
  it('follows each keystroke', () => {
    let rows = [row('d', 'debit'), row('c', 'credit')]
    for (const v of ['1', '12', '12.5']) rows = type(rows, 'd', v)
    expect(amounts(rows)).toEqual(['12.5', '12.5'])
  })
  it('moves the residual to the next knock-off account', () => {
    let rows = type([row('d', 'debit'), row('c1', 'credit'), row('c2', 'credit')], 'd', '1000')
    expect(amounts(rows)).toEqual(['1000', '1000', ''])
    rows = type(rows, 'c1', '600')
    expect(amounts(rows)).toEqual(['1000', '600', '400'])
    rows = type(rows, 'c2', '300')
    expect(amounts(rows)).toEqual(['1000', '600', '300'])
  })
  it('fills a line added afterwards with what is left', () => {
    let rows = type([row('d', 'debit'), row('c1', 'credit')], 'd', '100')
    rows = type(rows, 'c1', '33.3333')
    rows = rebalance([...rows, row('c2', nextDirection(rows))])
    expect(rows[2]).toMatchObject({ direction: 'credit', amount: '66.6667', auto: true })
  })
  it('never refills the box being cleared', () => {
    const rows = type(type([row('d', 'debit'), row('c', 'credit')], 'd', '50'), 'c', '')
    expect(amounts(rows)).toEqual(['50', ''])
  })
  it('clears app-filled amounts when nothing is left over', () => {
    let rows = type([row('d', 'debit'), row('c', 'credit')], 'd', '50')
    rows = type(rows, 'd', '')
    expect(amounts(rows)).toEqual(['', ''])
  })
  it('never overwrites a typed amount', () => {
    const rows = type([row('d', 'debit', '10'), row('c', 'credit', '7')], 'd', '20')
    expect(amounts(rows)).toEqual(['20', '7'])
  })
  it('adds up several debits', () => {
    let rows = type([row('d1', 'debit'), row('c', 'credit'), row('d2', 'debit')], 'd1', '100')
    rows = type(rows, 'd2', '25.5')
    expect(amounts(rows)).toEqual(['100', '125.5', '25.5'])
  })
  it('a new line goes on the short side, else beside the last line', () => {
    expect(nextDirection([row('d', 'debit', '5'), row('c', 'credit', '9')])).toBe('debit')
    expect(nextDirection([row('d', 'debit', '5'), row('c', 'credit', '5')])).toBe('credit')
    expect(nextDirection([])).toBe('debit')
  })
  it('a copied two-line entry keeps following the first amount', () => {
    const f = formFromTransaction(txn(), 'duplicate')
    const rows = type(f.lines, f.lines[0].key, '250')
    expect(amounts(rows)).toEqual(['250', '250'])
  })
  it('a copied entry with three lines keeps its amounts', () => {
    const lines = [line({ amount: '100' }), line({ id: 'l2', direction: 'credit', amount: '60' }), line({ id: 'l3', direction: 'credit', amount: '40' })]
    const f = formFromTransaction(txn({ lines }), 'duplicate')
    expect(amounts(type(f.lines, f.lines[0].key, '250'))).toEqual(['250', '60', '40'])
  })
})

describe('last project', () => {
  const ps = [{ id: 'ghana' }, { id: 'uae' }]
  it('starts in the first project when none was used', () => {
    localStorage.clear()
    expect(startProject(ps)?.id).toBe('ghana')
  })
  it('starts in the project used last', () => {
    rememberProject('uae')
    expect(startProject(ps)?.id).toBe('uae')
  })
  it('falls back to the first project when the last one is gone', () => {
    rememberProject('deleted')
    expect(startProject(ps)?.id).toBe('ghana')
  })
})

describe('oneSidedSplit', () => {
  const row = (direction: 'debit' | 'credit', amount: string, split_primary = ''): FormRow =>
    ({ key: Math.random().toString(), account_id: 'a', direction, amount, split_primary, memo: '' })
  it('is true when only the debit side hides something', () => {
    expect(oneSidedSplit([row('debit', '100', '70'), row('credit', '100')])).toBe(true)
  })
  it('is false when both sides are split', () => {
    expect(oneSidedSplit([row('debit', '100', '70'), row('credit', '100', '70')])).toBe(false)
  })
  it('is false when neither is split', () => {
    expect(oneSidedSplit([row('debit', '100'), row('credit', '100')])).toBe(false)
  })
  it('is false when a split hides nothing', () => {
    expect(oneSidedSplit([row('debit', '100', '100'), row('credit', '100')])).toBe(false)
  })
  it('is true for two split debit rows against an unsplit credit', () => {
    expect(oneSidedSplit([row('debit', '60', '40'), row('debit', '40', '10'), row('credit', '100')])).toBe(true)
  })
  it('ignores blank or partial input', () => {
    expect(oneSidedSplit([row('debit', '', '5'), row('credit', 'abc', 'x')])).toBe(false)
  })
  it('does not count an unparsable split beside a valid amount as hiding', () => {
    expect(oneSidedSplit([row('debit', '100', '.'), row('credit', '100')])).toBe(false)
    expect(oneSidedSplit([row('debit', '100', 'x'), row('credit', '100')])).toBe(false)
  })
})
