export interface OrgChoice {
  id: string
  name: string
}

/** The organizations a person could switch to: every one they belong to except the one they are in. */
export function otherOrgs(orgs: OrgChoice[] | undefined, currentId: string | null): OrgChoice[] {
  if (!orgs || !currentId) return []
  return orgs.filter((o) => o.id !== currentId)
}
