import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { hintLook } from '@/components/InstallButton'

describe('iPhone install hint', () => {
  it('uses fixed passbook colours on the public pages, never app tokens that the dark theme turns light', () => {
    const look = Object.values(hintLook('cocoa')).join(' ')
    expect(look).not.toMatch(/slate|emerald|bg-white/)
    expect(look).toContain('bg-[#EFE6D8]')
    expect(look).toContain('text-[#2B1D16]')
  })
  it('follows the app theme inside the app', () => {
    expect(hintLook('app').box).toContain('bg-white')
  })
})

describe('family business copy', () => {
  it("does not say the warehouse is the owner's alone while the accountant can post journals there", () => {
    const page = readFileSync(resolve(__dirname, '../landing/FamilyBusinessPage.tsx'), 'utf8')
    expect(page).not.toMatch(/hers alone/)
  })
})
