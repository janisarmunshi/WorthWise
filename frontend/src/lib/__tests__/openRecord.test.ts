import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { scrollToRecord, tabFor, transactionsFiltersFor, useOpenRecord } from '@/lib/openRecord'

describe('opening a record from search', () => {
  beforeEach(() => {
    useOpenRecord.setState({ request: null })
    window.history.replaceState({}, '', '/')
  })

  it('goes to the screen that shows the record', () => {
    expect(tabFor({ kind: 'transaction', id: 't' })).toBe('transactions')
    expect(tabFor({ kind: 'transactions-filter', q: 'Kofi' })).toBe('transactions')
    expect(tabFor({ kind: 'loan', id: 'l' })).toBe('loans')
    expect(tabFor({ kind: 'lending', id: 'm' })).toBe('loans') // money lent lives on the Loans screen
    expect(tabFor({ kind: 'recurring', id: 'r' })).toBe('recurring')
    expect(tabFor({ kind: 'holding', id: 'h' })).toBe('investments')
    expect(tabFor({ kind: 'todo', id: 'd', folderId: 'f' })).toBe('todos')
  })

  it('open() keeps the request and moves to its screen', () => {
    useOpenRecord.getState().open({ kind: 'loan', id: 'x' })
    expect(useOpenRecord.getState().request).toEqual({ kind: 'loan', id: 'x' })
    expect(window.location.pathname).toBe('/loans')
  })

  it('take() hands a request over once, and only to its own kind', () => {
    useOpenRecord.getState().open({ kind: 'loan', id: 'x' })
    expect(useOpenRecord.getState().take('holding')).toBeNull()
    expect(useOpenRecord.getState().take('loan')).toEqual({ kind: 'loan', id: 'x' })
    expect(useOpenRecord.getState().take('loan')).toBeNull()
  })

  it('an entry opens with every Transactions filter cleared', () => {
    expect(transactionsFiltersFor({ kind: 'transaction', id: 't' })).toEqual({
      projectFilter: '', search: '', dateFrom: '', dateTo: '', accountId: '', status: '', amountMin: '', amountMax: '', offset: 0,
    })
  })

  it('a payee or account opens Transactions searched or filtered to it', () => {
    expect(transactionsFiltersFor({ kind: 'transactions-filter', q: 'Kofi' })).toMatchObject({ search: 'Kofi', accountId: '', projectFilter: '' })
    expect(transactionsFiltersFor({ kind: 'transactions-filter', accountId: 'a1' })).toMatchObject({ search: '', accountId: 'a1' })
  })
})

describe('See all in Transactions', () => {
  it('carries the amount range as well as the words', () => {
    expect(transactionsFiltersFor({ kind: 'transactions-filter', q: 'kofi', amountMin: '450', amountMax: '550' }))
      .toMatchObject({ search: 'kofi', amountMin: '450', amountMax: '550', accountId: '' })
  })
})

describe('scrollToRecord', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => { vi.useRealTimers(); document.body.innerHTML = '' })

  it('waits for the opened record to appear, then scrolls it into view', () => {
    scrollToRecord('m1')
    vi.advanceTimersByTime(200)
    const el = document.createElement('li')
    el.dataset.recordId = 'm1'
    const scroll = vi.fn()
    el.scrollIntoView = scroll
    document.body.appendChild(el)
    vi.advanceTimersByTime(200)
    expect(scroll).toHaveBeenCalledTimes(1)
    vi.advanceTimersByTime(2000)
    expect(scroll).toHaveBeenCalledTimes(1)
  })

  it('gives up quietly when the record never appears', () => {
    scrollToRecord('gone')
    expect(() => vi.advanceTimersByTime(10000)).not.toThrow()
  })
})
