/** UI gating that mirrors the backend permission checks (the backend stays authoritative). */
const TAB_PERMISSION: Record<string, string> = {
  vaults: 'vault.read',
  members: 'member.manage',
  projects: 'project.manage',
  recurring: 'transaction.create',
  // screens that only serve entering entries: nothing to do there without entering
  import: 'transaction.create',
  rules: 'transaction.create',
  reconcile: 'transaction.create',
}

/** Screens a nominee limited to some projects cannot use: the envelope budget spans every project. */
const ALL_PROJECTS_ONLY = new Set(['envelope'])

export function canSeeTab(key: string, permissions: readonly string[], opts: { limitedNominee?: boolean } = {}): boolean {
  if (opts.limitedNominee && ALL_PROJECTS_ONLY.has(key)) return false
  const needed = TAB_PERMISSION[key]
  return !needed || permissions.includes(needed)
}

export function vaultAccess(permissions: readonly string[]) {
  return { canRead: permissions.includes('vault.read'), canManage: permissions.includes('vault.manage') }
}

export function projectAccess(permissions: readonly string[]) {
  return { canManage: permissions.includes('project.manage') }
}

/** Creating and changing accounts (editors and admins; members use the accounts that exist). */
export function accountAccess(permissions: readonly string[]) {
  return { canManage: permissions.includes('account.manage') }
}

/** Recording loans, holdings and money lent: the backend asks for transaction.create on every change. */
export function recordAccess(permissions: readonly string[]) {
  return { canRecord: permissions.includes('transaction.create') }
}

/** Entering entries: everyone with transaction.create; auditors (transaction.journal) post journal entries only. */
export function entryAccess(permissions: readonly string[]) {
  const full = permissions.includes('transaction.create')
  const journal = permissions.includes('transaction.journal')
  return { canEnter: full || journal, journalOnly: !full && journal }
}
