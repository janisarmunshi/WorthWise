import type { AccessLevel } from './api'

/** What each project access level lets a member do. "none" means the project is not theirs to see. */
export const ACCESS_LEVELS: { value: AccessLevel; label: string; hint: string }[] = [
  { value: 'none', label: 'No access', hint: 'Cannot see this project' },
  { value: 'viewer', label: 'View only', hint: 'Can see entries and reports, not add or change them' },
  { value: 'editor', label: 'Enter entries', hint: 'Can add transactions and see reports' },
  { value: 'manager', label: 'Manage', hint: 'Enter entries and manage the project' },
]

export const accessLabel = (level: AccessLevel): string => ACCESS_LEVELS.find((l) => l.value === level)?.label ?? level

/** The level to suggest first for someone with this organization role: editors enter entries, viewers look. */
export function suggestedLevel(orgRole: string | null | undefined): AccessLevel {
  return orgRole === 'viewer' ? 'viewer' : 'editor'
}
