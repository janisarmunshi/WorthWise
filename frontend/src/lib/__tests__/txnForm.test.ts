import { describe, expect, it } from 'vitest'
import { advanceAllowed, advanceLabel, advanceMonths, keepAdvanceMonth, canAct, formFromTemplate, formFromTransaction, formTotals, normalizeAmount, reversePreview, templateLines, toBody, toUnits, emptyForm, rebalance, clearSecondary, nextDirection, rememberProject, startProject, secondaryTotals, secondaryUneven, lineParts, rowTotal, secondaryInvalid, secondaryAllowed, secondaryAtRisk, sendableForm, type FormRow } from '@/lib/txnForm'
import type { Account, Template, Transaction, TxnLine } from '@/lib/api'
import { localToday } from '@/lib/dates'
import { postingAccounts } from '@/lib/accounts'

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
    expect(f.lines[1]).toMatchObject({ account_id: 'a2', direction: 'credit', primary: '100.0000', secondary: '' })
  })
  it('duplicate sets today', () => {
    const f = formFromTransaction(txn(), 'duplicate')
    expect(f.date).toBe(today)
    expect(f.payee_id).toBe('py1')
    expect(f.status).toBe('posted')
  })
  it('copies an entry with its primary and secondary', () => {
    const f = formFromTransaction(
      txn({ lines: [line({ amount: '100', primary_amount: '70', shadow_amount: '30' }), line({ direction: 'credit', amount: '100', primary_amount: '70', shadow_amount: '30' })] }),
      'duplicate',
    )
    expect(f.lines.map((r) => [r.primary, r.secondary])).toEqual([['70', '30'], ['70', '30']])
  })
  it('a redacted line copies as primary with secondary blank', () => {
    const f = formFromTransaction(
      txn({ lines: [line({ amount: '70', primary_amount: '70', shadow_amount: null, restricted: true }), line({ direction: 'credit', amount: '70', primary_amount: '70', shadow_amount: null, restricted: true })] }),
      'duplicate',
    )
    expect(f.lines.map((r) => [r.primary, r.secondary])).toEqual([['70', ''], ['70', '']])
  })
  it('editing a redacted entry never sends a secondary part', () => {
    const lines = [line({ amount: '70', primary_amount: '70', shadow_amount: null, restricted: true }), line({ id: 'l2', account_id: 'a2', direction: 'credit', amount: '70', primary_amount: '70', shadow_amount: null, restricted: true })]
    const f = { ...formFromTransaction(txn({ status: 'draft', lines }), 'correct'), status: 'draft' as const }
    const b = toBody(f, 'draft')
    for (const l of b.lines) {
      expect(l.split_mode).toBeUndefined()
      expect(l.split_primary).toBeUndefined()
      expect(l.amount).toBe('70')
    }
  })
  it('without access every secondary is cleared before sending', () => {
    const f = emptyForm('p1')
    f.lines = [
      { ...f.lines[0], account_id: 'a', primary: '70', secondary: '30' },
      { ...f.lines[1], account_id: 'b', primary: '70', secondary: '30', autoSecondary: true },
    ]
    const cleared = { ...f, lines: clearSecondary(f.lines) }
    expect(cleared.lines.map((r) => [r.secondary, r.autoSecondary])).toEqual([['', false], ['', false]])
    expect(toBody(cleared, 'posted').lines.map((l) => [l.amount, l.split_mode])).toEqual([['70', undefined], ['70', undefined]])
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
    expect(f.lines[0]).toMatchObject({ account_id: 'a1', primary: '500', secondary: '', memo: 'm' })
    expect(f.lines[1].primary).toBe('')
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
    const r = (direction: 'debit' | 'credit', primary: string) => ({ key: primary + direction, account_id: 'a', direction, primary, secondary: '', memo: '' })
    expect(formTotals([r('debit', '0.1'), r('debit', '0.2'), r('credit', '.3')]).balanced).toBe(true)
    expect(formTotals([r('debit', '1'), r('credit', '2')]).balanced).toBe(false)
    expect(formTotals([]).balanced).toBe(false)
  })
  it('toBody normalises amounts and omits empty optional fields', () => {
    const f = emptyForm('p1')
    f.lines[0] = { ...f.lines[0], account_id: 'a1', primary: '1,000', secondary: '.5', memo: ' m ' }
    f.lines[1] = { ...f.lines[1], account_id: 'a2', primary: '1000' }
    const b = toBody(f, 'posted')
    expect(b.lines[0]).toMatchObject({ amount: '1000.5000', split_mode: 'absolute', split_primary: '1000', memo: 'm' })
    expect(b.lines[1]).toMatchObject({ amount: '1000' })
    expect(b.lines[1].split_mode).toBeUndefined()
    expect(b.payee_id).toBeNull()
    expect(b.notes).toBeNull()
  })
})

describe('templateLines', () => {
  const row = (over: Partial<FormRow> = {}): FormRow => ({
    key: 'k', account_id: 'a1', direction: 'debit', primary: '1,000', secondary: '', memo: ' m ', ...over,
  })
  it('a row with a secondary part stores only its primary part', () => {
    expect(templateLines([row({ primary: '600', secondary: '634.56' })])).toEqual([
      { account_id: 'a1', direction: 'debit', amount: '600', memo: 'm' },
    ])
  })
  it('plain rows keep their amount; blank amounts and accountless rows are dropped', () => {
    expect(templateLines([row(), row({ account_id: '' }), row({ primary: ' ', memo: '' })])).toEqual([
      { account_id: 'a1', direction: 'debit', amount: '1000', memo: 'm' },
      { account_id: 'a1', direction: 'debit', amount: null, memo: null },
    ])
  })
})

describe('auto balancing', () => {
  const row = (key: string, direction: 'debit' | 'credit', primary = '', over: Partial<FormRow> = {}): FormRow => ({
    key, account_id: 'a', direction, primary, secondary: '', memo: '', ...over,
  })
  const amounts = (rows: FormRow[]) => rows.map((r) => r.primary)
  /** Types into one row, the way the form does. */
  const type = (rows: FormRow[], key: string, primary: string) =>
    rebalance(rows.map((r) => (r.key === key ? { ...r, primary, auto: false } : r)), key)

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
    expect(rows[2]).toMatchObject({ direction: 'credit', primary: '66.6667', auto: true })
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
    const lines = [line({ primary_amount: '100' }), line({ id: 'l2', direction: 'credit', primary_amount: '60' }), line({ id: 'l3', direction: 'credit', primary_amount: '40' })]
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

describe('primary and secondary', () => {
  const row: FormRow = { key: 'k', account_id: 'a', direction: 'debit', primary: '', secondary: '', memo: '' }
  const d = (primary: string, secondary: string): FormRow => ({ ...row, key: Math.random().toString(), direction: 'debit', primary, secondary })
  const c = (primary: string, secondary: string): FormRow => ({ ...row, key: Math.random().toString(), direction: 'credit', primary, secondary })

  it('a line total is primary plus secondary', () => expect(rowTotal({ ...row, primary: '70', secondary: '30' })).toBe('100.0000'))
  it('a line total with a blank secondary is the primary', () => expect(rowTotal({ ...row, primary: '1,000.5' })).toBe('1000.5000'))
  it('toBody sends the total and the primary as an absolute split', () => {
    const f = emptyForm('p1')
    f.lines = [{ ...row, account_id: 'a', primary: '70', secondary: '30' }]
    const [line] = toBody(f, 'posted').lines
    expect(line).toEqual({ account_id: 'a', direction: 'debit', amount: '100.0000', split_mode: 'absolute', split_primary: '70' })
  })
  it('toBody sends a plain amount without secondary', () => {
    const f = emptyForm('p1')
    f.lines = [{ ...row, account_id: 'a', primary: '70', secondary: '0' }]
    const [line] = toBody(f, 'posted').lines
    expect(line.split_mode).toBeUndefined()
    expect(line).toEqual({ account_id: 'a', direction: 'debit', amount: '70' })
  })
  it('sums secondary per side', () => {
    expect(secondaryTotals([d('70', '30'), d('1', '.5'), c('100', '20')])).toEqual({ debit: 305000n, credit: 200000n })
  })
  it('secondary must be the same on both sides', () => {
    expect(secondaryUneven([d('70', '30'), c('100', '')])).toBe(true)
    expect(secondaryUneven([d('70', '30'), c('70', '30')])).toBe(false)
    expect(secondaryUneven([d('70', ''), c('70', '')])).toBe(false)
  })
  it('formTotals counts the primary only', () => {
    expect(formTotals([d('70', '30'), c('70', '')])).toMatchObject({ debit: 700000n, credit: 700000n, balanced: true })
  })
  it('fills the short side of each part separately', () => {
    let rows = [{ ...d('', ''), key: 'd' }, { ...c('', ''), key: 'c' }]
    rows = rebalance(rows.map((r) => (r.key === 'd' ? { ...r, primary: '70', auto: false } : r)), 'd')
    rows = rebalance(rows.map((r) => (r.key === 'd' ? { ...r, secondary: '30', autoSecondary: false } : r)), 'd')
    expect(rows[1]).toMatchObject({ primary: '70', secondary: '30', auto: true, autoSecondary: true })
    // a typed secondary on the credit is never overwritten
    rows = rebalance(rows.map((r) => (r.key === 'c' ? { ...r, secondary: '10', autoSecondary: false } : r)), 'c')
    rows = rebalance(rows.map((r) => (r.key === 'd' ? { ...r, secondary: '40', autoSecondary: false } : r)), 'd')
    expect(rows[1]).toMatchObject({ primary: '70', secondary: '10' })
    expect(secondaryUneven(rows)).toBe(true)
  })
  it('clearing the typed secondary clears the filled one', () => {
    let rows = [{ ...d('70', ''), key: 'd' }, { ...c('', ''), key: 'c' }]
    rows = rebalance(rows.map((r) => (r.key === 'd' ? { ...r, secondary: '30', autoSecondary: false } : r)), 'd')
    rows = rebalance(rows.map((r) => (r.key === 'd' ? { ...r, secondary: '', autoSecondary: false } : r)), 'd')
    expect(rows.map((r) => r.secondary)).toEqual(['', ''])
  })
  it('a mistyped secondary is invalid', () => {
    for (const bad of ['3o', '-5', '30.5.1', '1.23456']) expect(secondaryInvalid([d('70', bad), c('70', '')])).toBe(true)
  })
  it('a blank or well-typed secondary is valid', () => {
    expect(secondaryInvalid([d('70', ''), c('70', ' ')])).toBe(false)
    expect(secondaryInvalid([d('70', '1,000.1234'), c('70', '.5')])).toBe(false)
  })
  it('lineParts shows each part of a line', () => {
    expect(lineParts({ id: 'l', account_id: 'a', direction: 'debit', amount: '100.0000', primary_amount: '70.0000', shadow_amount: '30.0000', restricted: false, memo: null }))
      .toEqual({ primary: '70.0000', secondary: '30.0000', total: '100.0000' })
  })
  it('lineParts shows 0 secondary for a redacted line', () => {
    const redacted = { id: 'l', account_id: 'a', direction: 'debit' as const, amount: '70.0000', primary_amount: '70.0000', shadow_amount: null, restricted: true, memo: null }
    expect(lineParts(redacted).secondary).toBe('0')
    expect(lineParts(redacted).total).toBe('70.0000')
  })
})

describe('secondary access on edit and correct', () => {
  const archived = { id: 'p-old', full_amounts: true, is_archived: true }
  const active = { id: 'p1', full_amounts: true }
  const withSecondary = () => formFromTransaction(txn({
    project_id: 'p-old',
    lines: [
      line({ amount: '100.0000', primary_amount: '70.0000', shadow_amount: '30.0000' }),
      line({ id: 'l2', account_id: 'a2', direction: 'credit', amount: '100.0000', primary_amount: '70.0000', shadow_amount: '30.0000' }),
    ],
  }), 'correct')

  it('finds an archived project in the all-projects list', () => {
    expect(secondaryAllowed('p-old', [active], [active, archived])).toBe(true)
  })

  it('without the all-projects list an archived project is not allowed', () => {
    expect(secondaryAllowed('p-old', [active], undefined)).toBe(false)
  })

  it('an entry whose project is missing from the list blocks Save and keeps its secondary', () => {
    const initial = withSecondary()
    const on = secondaryAllowed('p-old', [active], [active])
    expect(on).toBe(false)
    for (const mode of ['edit', 'correct'] as const) {
      expect(secondaryAtRisk(mode, initial, on)).toBe(true)
      const sent = sendableForm(initial, on, secondaryAtRisk(mode, initial, on))
      expect(sent.lines.map((r) => r.secondary)).toEqual(['30.0000', '30.0000'])
    }
  })

  it('is not at risk with access, for a new entry, or with no secondary to lose', () => {
    const initial = withSecondary()
    expect(secondaryAtRisk('edit', initial, true)).toBe(false)
    expect(secondaryAtRisk('new', initial, false)).toBe(false)
    const plain = formFromTransaction(txn(), 'correct')
    expect(secondaryAtRisk('correct', plain, false)).toBe(false)
    // nothing at risk and no access: the secondary is cleared, as before
    expect(sendableForm(initial, false, false).lines.map((r) => r.secondary)).toEqual(['', ''])
  })
})

describe('advance entries', () => {
  const acct = (id: string, type: string) => ({ id, type }) as Account
  const accounts = [acct('bank', 'asset'), acct('lla', 'income'), acct('fees', 'expense'), acct('adv', 'liability')]
  const row = (account_id: string) => ({ key: account_id, account_id, direction: 'debit' as const, primary: '1', secondary: '', memo: '' })

  it('offers the 12 months after the entry month', () => {
    const months = advanceMonths('2026-12-18')
    expect(months).toHaveLength(12)
    expect(months[0]).toEqual({ value: '2027-01', label: 'January 2027' })
    expect(months[11]).toEqual({ value: '2027-12', label: 'December 2027' })
  })
  it('is offered only for entries with an income or spending line', () => {
    expect(advanceAllowed([row('bank'), row('lla')], accounts)).toBe(true)
    expect(advanceAllowed([row('fees'), row('bank')], accounts)).toBe(true)
    expect(advanceAllowed([row('bank'), row('adv')], accounts)).toBe(false)
  })
  it('labels both entries of the pair', () => {
    expect(advanceLabel(txn({ advance_month: '2027-01' }))).toBe('Advance for January 2027')
    expect(advanceLabel(txn({ advance_of_id: 'a1', advance_of_date: '2026-12-18' }))).toBe('From the advance of 18 Dec 2026')
    expect(advanceLabel(txn())).toBeNull()
  })
  it('Correct shows the income account again and keeps the month; Duplicate drops the month', () => {
    const t = txn({
      advance_month: '2027-01', advance_entry_id: 'c1',
      lines: [line({ account_id: 'bank' }), line({ id: 'l2', account_id: 'adv', direction: 'credit' })],
      advance_source_accounts: [null, 'lla'],
    })
    const f = formFromTransaction(t, 'correct')
    expect(f.lines.map((l) => l.account_id)).toEqual(['bank', 'lla'])
    expect(f.advance_month).toBe('2027-01')
    expect(toBody(f, 'posted').advance_month).toBe('2027-01-01')
    const d = formFromTransaction(t, 'duplicate')
    expect(d.lines.map((l) => l.account_id)).toEqual(['bank', 'lla'])
    expect(d.advance_month).toBe('')
    expect(toBody(d, 'posted').advance_month).toBeNull()
  })
})

describe('advance review fixes', () => {
  it('drops a chosen month that a new date no longer allows', () => {
    expect(keepAdvanceMonth('2027-01', '2026-12-30')).toBe('2027-01')
    expect(keepAdvanceMonth('2027-01', '2027-01-05')).toBe('')
    expect(keepAdvanceMonth('', '2027-01-05')).toBe('')
  })
  it('never offers the advance accounts for a line', () => {
    const a = (id: string, system_key: string | null) => ({ id, code: id, name: id, is_active: true, is_heading: false, system_key }) as unknown as Account
    const ids = postingAccounts([a('1', null), a('2', 'advance_received'), a('3', 'advance_paid'), a('4', 'currency_exchange')]).map((x) => x.id)
    expect(ids).toEqual(['1'])
  })
})

