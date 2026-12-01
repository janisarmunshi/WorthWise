import { describe, expect, it } from 'vitest'
import { visibleRows } from '@/lib/rows'

const row = (key: string, depth: number, has_children = false, kind = 'account') => ({ key, depth, has_children, kind })
const rows = [
  row('top', 1, true),
  row('food', 2, true),
  row('fruit', 3),
  row('rent', 2),
  row('total', 1, false, 'total'),
]
const keys = (open: string[]) => visibleRows(rows, new Set(open)).map((r) => r.key)

describe('visibleRows', () => {
  it('starts with headings below the top closed', () => {
    expect(keys([])).toEqual(['top', 'food', 'rent', 'total'])
  })
  it('shows a heading’s children once opened', () => {
    expect(keys(['food'])).toEqual(['top', 'food', 'fruit', 'rent', 'total'])
  })
})
