interface TreeLike {
  key: string
  depth: number
  has_children: boolean
}

/**
 * The rows of an account tree that show: the top level and its children always, deeper rows only
 * under a heading the reader has opened. Rows arrive in tree order.
 */
export function visibleRows<T extends TreeLike>(rows: T[], open: Set<string>): T[] {
  let closedAt: number | null = null // depth of the closed heading being skipped
  return rows.filter((row) => {
    if (closedAt !== null) {
      if (row.depth > closedAt) return false
      closedAt = null
    }
    if (row.has_children && row.depth > 1 && !open.has(row.key)) closedAt = row.depth
    return true
  })
}
