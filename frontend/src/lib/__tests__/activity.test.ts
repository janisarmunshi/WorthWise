import { describe, expect, it } from 'vitest'
import { actionLabel, describe as describeRow, groupByDay } from '@/lib/activity'
import type { ActivityRow } from '@/lib/api'

const row = (at: string, over: Partial<ActivityRow> = {}): ActivityRow => ({ id: at, at, actor: 'alice', action: 'txn.create', transaction_id: null, details: null, ...over })

describe('activity', () => {
  it('names actions in plain words and passes unknown ones through', () => {
    expect(actionLabel('txn.void')).toBe('Voided a transaction')
    expect(actionLabel('vault.reveal')).toBe('Revealed a vault secret')
    expect(actionLabel('something.new')).toBe('something.new')
  })
  it('summarises an entry or a vault change from its details', () => {
    expect(describeRow({ action: 'txn.create', details: { date: '2026-12-01', line_count: 2, source: 'import' } })).toBe('2026-12-01 · 2 lines · from a statement import')
    expect(describeRow({ action: 'txn.void', details: { reason: 'typo' } })).toBe('reason: typo')
    expect(describeRow({ action: 'vault.reveal', details: { name: 'Bank login' } })).toBe('Bank login')
    expect(describeRow({ action: 'txn.create', details: null })).toBe('')
    expect(actionLabel('nominee.projects')).toBe("Changed a nominee's projects")
    expect(describeRow({ action: 'nominee.projects', details: { email: 'a@example.com', scope: 'UAE' } })).toBe('a@example.com · UAE')
  })
  it('groups rows by day, newest first as given', () => {
    const got = groupByDay([row('2026-12-06T10:00:00Z'), row('2026-12-06T09:00:00Z'), row('2026-12-05T20:00:00Z')])
    expect(got.map((g) => [g.day, g.rows.length])).toEqual([['2026-12-06', 2], ['2026-12-05', 1]])
  })
})
