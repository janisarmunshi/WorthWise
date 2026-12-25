import { describe, expect, it } from 'vitest'
import { askedToChoose, chipRemoved, dueLabel, folderBadge, parseQuickAdd, shareMessage, shareChoices, sortOpen, quickAddTarget } from '@/lib/todos'
import type { Todo, TodoFolder } from '@/lib/api'

describe('parseQuickAdd', () => {
  it('takes a day phrase from the end of the line', () => {
    expect(parseQuickAdd('Buy groceries from Carrefour by 26 Dec', '2026-12-22')).toEqual({ title: 'Buy groceries from Carrefour', due_on: '2026-12-26', due_is_month: false, matched: 'by 26 Dec' })
    expect(parseQuickAdd('Pay fees 05/01', '2026-12-27').due_on).toBe('2027-01-05')
    expect(parseQuickAdd('Call the bank tomorrow', '2026-12-31')).toMatchObject({ title: 'Call the bank', due_on: '2027-01-01' })
    expect(parseQuickAdd('Call the bank today', '2026-12-31')).toMatchObject({ title: 'Call the bank', due_on: '2026-12-31' })
  })
  it('never lands a date in the past', () => {
    expect(parseQuickAdd('Buy groceries by 26 Dec', '2026-12-27').due_on).toBe('2027-12-26')
    expect(parseQuickAdd('Car service feb', '2027-03-05')).toMatchObject({ due_on: '2028-02-01', due_is_month: true })
  })
  it('takes a month', () => {
    expect(parseQuickAdd('Car service Feb 2027', '2026-12-27')).toMatchObject({ title: 'Car service', due_on: '2027-02-01', due_is_month: true })
    expect(parseQuickAdd('Visit Sharmistha Masi next month', '2026-12-27')).toMatchObject({ due_on: '2027-01-01', due_is_month: true })
    expect(parseQuickAdd('Renew insurance in December', '2026-12-10')).toMatchObject({ title: 'Renew insurance', due_on: '2026-12-01', due_is_month: true, matched: 'in December' })
  })
  it('guesses nothing else', () => {
    expect(parseQuickAdd('Sindhudurg next winter', '2026-12-27')).toEqual({ title: 'Sindhudurg next winter', due_on: null, due_is_month: false, matched: null })
    expect(parseQuickAdd('Buy 2 kg rice', '2026-12-27').due_on).toBeNull()
    expect(parseQuickAdd('Pay 31 Feb', '2026-12-27').due_on).toBeNull()
  })
  it('leaves an empty title when the line is only a date', () => {
    expect(parseQuickAdd('tomorrow', '2026-12-27')).toMatchObject({ title: '', due_on: '2026-12-28' })
  })
})

describe('chipRemoved', () => {
  it('puts the phrase back into the title', () => {
    expect(chipRemoved('Car service Feb 2027')).toBe('Car service Feb 2027')
    expect(chipRemoved('  Car service  ')).toBe('Car service')
  })
})

describe('dueLabel', () => {
  it('names the day or the month', () => {
    expect(dueLabel('2027-02-01', true, '2027-02-20')).toEqual({ text: 'Feb 2027', overdue: false })
    expect(dueLabel('2027-01-01', true, '2027-02-01')).toEqual({ text: 'Jan 2027', overdue: true })
    expect(dueLabel('2026-12-26', false, '2026-12-27')).toEqual({ text: '26 Dec', overdue: true })
    expect(dueLabel('2026-12-27', false, '2026-12-27')).toEqual({ text: 'Today', overdue: false })
    expect(dueLabel('2026-12-28', false, '2026-12-27')).toEqual({ text: 'Tomorrow', overdue: false })
    expect(dueLabel('2027-03-04', false, '2026-12-27')).toEqual({ text: '4 Mar 2027', overdue: false })
    expect(dueLabel(null, false, '2026-12-27')).toEqual({ text: '', overdue: false })
  })
})

describe('shareMessage and folderBadge', () => {
  it('uses the exact wording', () => {
    expect(shareMessage(1, 'Home')).toBe('Its 1 to-do will become visible to everyone who can open Home.')
    expect(shareMessage(3, 'Home')).toBe('Its 3 to-dos will become visible to everyone who can open Home.')
  })
  it('says who sees a folder', () => {
    const f = (over: Partial<TodoFolder>): TodoFolder => ({ id: 'f', name: 'x', project_id: null, project_name: null, mine: true, can_add: true, can_manage: true, open_count: 0, is_default: false, ...over })
    expect(folderBadge(f({}))).toBe('Only me')
    expect(folderBadge(f({ project_id: 'p', project_name: 'Home' }))).toBe('Home')
  })
})

describe('sortOpen', () => {
  it('orders by date, undated last, then by when added', () => {
    const t = (id: string, due_on: string | null, created: string): Todo => ({ id, folder_id: 'f', title: id, notes: null, due_on, due_is_month: false, assignee_id: null, assignee_label: null, done_at: null, created_by: 'u', mine: true, created_at: created })
    const got = sortOpen([t('c', null, '2026-12-01'), t('b', '2027-01-02', '2026-12-02'), t('a', '2026-12-30', '2026-12-03'), t('d', null, '2026-11-01')])
    expect(got.map((x) => x.id)).toEqual(['a', 'b', 'd', 'c'])
  })
})

describe('shareChoices', () => {
  const projects = [
    { id: 'h', name: 'Home', is_archived: false, can_write: true },
    { id: 'o', name: 'Old flat', is_archived: true, can_write: true },
    { id: 'v', name: 'Shop', is_archived: false, can_write: false },
  ]
  it('offers live projects you can add to', () => {
    expect(shareChoices(projects, '').map((p) => p.id)).toEqual(['h'])
  })
  it("keeps the folder's own project so the form does not read Only me", () => {
    expect(shareChoices(projects, 'o').map((p) => p.id)).toEqual(['h', 'o'])
    expect(shareChoices(projects, 'v').map((p) => p.id)).toEqual(['h', 'v'])
  })
})

describe('askedToChoose', () => {
  it('spots the server asking whether to move or delete', () => {
    expect(askedToChoose({ response: { status: 409, data: { detail: 'choose whether to move or delete its to-dos' } } })).toBe(true)
    expect(askedToChoose({ response: { status: 409, data: { detail: 'this is your default folder; choose another default first' } } })).toBe(false)
    expect(askedToChoose(new Error('network'))).toBe(false)
  })
})

describe('quickAddTarget', () => {
  const addable = ['a', 'b']
  it('uses the choice, then the page folder, then the default, then the first', () => {
    expect(quickAddTarget({ chosen: 'b', page: 'a', defaultId: 'a', addable })).toBe('b')
    expect(quickAddTarget({ chosen: null, page: 'b', defaultId: 'a', addable })).toBe('b')
    expect(quickAddTarget({ chosen: null, page: null, defaultId: 'b', addable })).toBe('b')
    expect(quickAddTarget({ chosen: null, page: null, defaultId: undefined, addable })).toBe('a')
  })
  it('never aims at a folder you can no longer add to', () => {
    expect(quickAddTarget({ chosen: null, page: 'x', defaultId: 'gone', addable })).toBe('a')
    expect(quickAddTarget({ chosen: 'x', page: null, defaultId: null, addable: [] })).toBe('')
  })
})
