import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { resolvePublicPath } from '@/components/landing/audiences'

describe('the /nominee address', () => {
  it('is the nominee page when there is no emailed token', () => {
    expect(resolvePublicPath('/nominee')).toEqual({ audience: 'nominee', source: 'page-nominee' })
  })
  it('still sends an emailed nominee link to the accept flow before any public page', () => {
    const app = readFileSync(resolve(__dirname, '../App.tsx'), 'utf8')
    const keep = app.indexOf("isNomineeAddress(window.location.pathname) && keepNomineeToken(")
    const welcome = app.indexOf('if (hasNomineeToken()) return <NomineeWelcome />')
    const landing = app.indexOf('return <Landing audience=')
    expect(keep).toBeGreaterThan(-1)
    expect(welcome).toBeGreaterThan(-1)
    expect(landing).toBeGreaterThan(welcome)
  })
})
