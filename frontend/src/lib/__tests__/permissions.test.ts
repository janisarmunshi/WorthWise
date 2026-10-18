import { describe, expect, it } from 'vitest'
import { canSeeTab, projectAccess, vaultAccess } from '@/lib/permissions'

describe('tab permissions', () => {
  it('hides Vaults without vault.read and Members without member.manage', () => {
    expect(canSeeTab('vaults', ['report.view'])).toBe(false)
    expect(canSeeTab('vaults', ['vault.read'])).toBe(true)
    expect(canSeeTab('members', ['vault.read'])).toBe(false)
    expect(canSeeTab('members', ['member.manage'])).toBe(true)
    expect(canSeeTab('transactions', [])).toBe(true)
  })

  it('vault form needs vault.manage', () => {
    expect(vaultAccess(['vault.read'])).toEqual({ canRead: true, canManage: false })
    expect(vaultAccess(['vault.read', 'vault.manage'])).toEqual({ canRead: true, canManage: true })
  })

  it('Projects tab and project setup need project.manage', () => {
    expect(canSeeTab('projects', ['transaction.create'])).toBe(false)
    expect(canSeeTab('projects', ['project.manage'])).toBe(true)
    expect(projectAccess(['report.view'])).toEqual({ canManage: false })
    expect(projectAccess(['project.manage'])).toEqual({ canManage: true })
  })
})
