/** UI gating that mirrors the backend permission checks (the backend stays authoritative). */
const TAB_PERMISSION: Record<string, string> = {
  vaults: 'vault.read',
  members: 'member.manage',
  projects: 'project.manage',
  recurring: 'transaction.create',
}

export function canSeeTab(key: string, permissions: readonly string[]): boolean {
  const needed = TAB_PERMISSION[key]
  return !needed || permissions.includes(needed)
}

export function vaultAccess(permissions: readonly string[]) {
  return { canRead: permissions.includes('vault.read'), canManage: permissions.includes('vault.manage') }
}

export function projectAccess(permissions: readonly string[]) {
  return { canManage: permissions.includes('project.manage') }
}
