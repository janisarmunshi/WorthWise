import { describe, expect, it } from 'vitest'
import { DEFAULT_FILTERS, hasNoSingleTotal, reportQuery } from '@/lib/reportParams'
import { emptyForm, toBody } from '@/lib/txnForm'

const today = new Date(2026, 10, 29)
const one = [{ id: 'a', base_currency: 'GHS' }]
const two = [...one, { id: 'b', base_currency: 'AED' }]
const filters = { ...DEFAULT_FILTERS, preset: 'this-month' as const, compare: 'previous' as const, columns: 'month' as const }

describe('reportQuery', () => {
  it('sends the period, view and options', () => {
    expect(reportQuery({ ...filters, columns: 'total', depth: 2 }, one, today, 1)).toEqual({
      date_from: '2026-11-01', date_to: '2026-11-29', currency_view: 'mine', compare: 'previous',
      columns: 'total', depth: 2,
    })
  })
  it('drops compare with columns, and both when the view has no single total', () => {
    expect(reportQuery(filters, one, today, 1)).toMatchObject({ columns: 'month', compare: 'none' })
    const entered = reportQuery({ ...filters, view: 'entered' }, one, today, 1)
    expect(entered).toMatchObject({ columns: 'total', compare: 'none' })
    expect(reportQuery({ ...filters, view: 'project' }, two, today, 1)).toMatchObject({ columns: 'total' })
    expect(reportQuery({ ...filters, view: 'project' }, one, today, 1)).toMatchObject({ columns: 'month' })
  })
  it('includes projects, custom dates, other currency and primary only', () => {
    const q = reportQuery(
      { ...DEFAULT_FILTERS, preset: 'custom', from: '2026-01-02', to: '2026-02-03', view: 'other',
        currency: 'KWD', projects: ['b'], primaryOnly: true, showZero: true },
      two, today, 1,
    )
    expect(q).toMatchObject({
      date_from: '2026-01-02', date_to: '2026-02-03', currency: 'KWD', project_ids: ['b'],
      primary_only: true, show_zero: true,
    })
  })
  it('looks only at selected projects to decide whether there is one total', () => {
    expect(hasNoSingleTotal('project', two, ['a'])).toBe(false)
    expect(hasNoSingleTotal('project', two, [])).toBe(true)
  })
})

describe('transaction currency', () => {
  it('posts the currency picked on the form', () => {
    const form = { ...emptyForm('p1', 'GHS'), currency: 'AED' }
    expect(toBody(form, 'draft').currency).toBe('AED')
    expect(emptyForm().currency).toBe('')
  })
})
