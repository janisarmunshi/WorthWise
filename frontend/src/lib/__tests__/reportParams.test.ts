import { describe, expect, it } from 'vitest'
import { DEFAULT_FILTERS, chooseProjects, hasNoSingleTotal, projectChoice, reportQuery, type ReportFilters } from '@/lib/reportParams'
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
  it('reads in my currency while another currency has none chosen', () => {
    expect(reportQuery({ ...filters, view: 'other', currency: '' }, two, today, 1)).toMatchObject({ currency_view: 'mine' })
    const q = reportQuery({ ...filters, view: 'other', currency: 'USD' }, two, today, 1)
    expect(q).toMatchObject({ currency_view: 'other', currency: 'USD' })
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

describe('project choice', () => {
  const f = (projects: string[], columns: ReportFilters['columns']) => ({ projects, columns })
  it('opens with every project side by side', () => {
    expect(DEFAULT_FILTERS.columns).toBe('project')
    expect(projectChoice(DEFAULT_FILTERS)).toBe('side')
  })
  it('reads the current choice', () => {
    expect(projectChoice(f([], 'total'))).toBe('combined')
    expect(projectChoice(f([], 'month'))).toBe('combined')
    expect(projectChoice(f(['p1'], 'total'))).toBe('p1')
    expect(projectChoice(f(['p1', 'p2'], 'total'))).toBe('some')
  })
  it('side by side means project columns over every project', () => {
    expect(chooseProjects(f(['p1'], 'month'), 'side')).toEqual({ projects: [], columns: 'project' })
  })
  it('combined and one project drop project columns but keep period columns', () => {
    expect(chooseProjects(f([], 'project'), 'combined')).toEqual({ projects: [], columns: 'total' })
    expect(chooseProjects(f([], 'project'), 'p1')).toEqual({ projects: ['p1'], columns: 'total' })
    expect(chooseProjects(f([], 'quarter'), 'p2')).toEqual({ projects: ['p2'], columns: 'quarter' })
  })
  it('each choice round-trips', () => {
    for (const choice of ['side', 'combined', 'p1']) {
      expect(projectChoice({ ...f([], 'total'), ...chooseProjects(f([], 'total'), choice) })).toBe(choice)
    }
  })
})
