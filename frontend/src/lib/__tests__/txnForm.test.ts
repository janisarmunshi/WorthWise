import { describe, expect, it } from 'vitest'
import { canAct, formFromTemplate, formFromTransaction, reversePreview } from '@/lib/txnForm'
import type { Template, Transaction, TxnLine } from '@/lib/api'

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
    replaced_by_id: null, reversal_of_id: null, voided_at: null, void_reason: null, is_opening: false,
    attachment_name: null, has_attachment: false,
    lines: [line(), line({ id: 'l2', account_id: 'a2', direction: 'credit' })], ...over,
  }
}
const today = new Date().toISOString().slice(0, 10)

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
  it('restricted lines with a hidden part block void, correct and edit but not reverse', () => {
    const r = txn({ lines: [line({ restricted: true, shadow_amount: null }), line({ direction: 'credit' })] })
    expect(canAct(r, perms)).toEqual({ edit: false, void: false, correct: false, reverse: true })
    const d = txn({ status: 'draft', lines: r.lines })
    expect(canAct(d, perms).edit).toBe(false)
  })
})
