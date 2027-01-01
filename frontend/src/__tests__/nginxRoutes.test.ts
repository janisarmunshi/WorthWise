import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

/** The server answers the app's own screens with the app shell and everything else unknown with the 404 page,
 * so its list of screens must match the app's tabs. */
describe('server route list', () => {
  it('names every app tab, the borrower page and the sign-in return address', () => {
    const app = readFileSync(resolve(__dirname, '../App.tsx'), 'utf8')
    const tabs = [...app.matchAll(/key: '([a-z]+)'/g)].map((m) => m[1]).filter((k) => k !== 'dashboard')
    expect(tabs.length).toBeGreaterThan(10)
    const nginx = readFileSync(resolve(__dirname, '../../../deploy/countpanda/nginx-setup.sh'), 'utf8')
    const list = /APP_PATHS="([a-z|]+)"/.exec(nginx)![1].split('|')
    expect(list.sort()).toEqual([...tabs, 'borrower', 'callback'].sort())
  })
})
