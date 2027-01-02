import { describe, expect, it } from 'vitest'
import { AREAS, FEATURES, STATUS_LABEL, countByStatus, filterFeatures } from '../features'
import { GUIDES } from '../guides'

const find = (re: RegExp) => FEATURES.filter((f) => re.test(f.title))

describe('feature list', () => {
  it('every feature has a known area and status', () => {
    const areas = AREAS.map((a) => a.id)
    const statuses = Object.keys(STATUS_LABEL)
    expect(FEATURES.filter((f) => !areas.includes(f.area) || !statuses.includes(f.status))).toEqual([])
    expect(AREAS).toHaveLength(11)
  })
  it('counts match the list', () => {
    const c = countByStatus(FEATURES)
    expect(c.built + c.progress + c.planned).toBe(FEATURES.length)
    expect(c.all).toBe(FEATURES.length)
    expect(filterFeatures(FEATURES, 'planned')).toHaveLength(c.planned)
  })
  it('filterFeatures returns nothing for an unused status', () =>
    expect(filterFeatures(FEATURES.filter((f) => f.status !== 'progress'), 'progress')).toEqual([]))
  it('primary and secondary is built, so nothing is in progress; WhatsApp reminders are planned; the rate feed, card dues, WhatsApp invites, install and dark mode are built', () => {
    expect(find(/Primary and secondary/).map((f) => f.status)).toEqual(['built'])
    expect(countByStatus(FEATURES)).toMatchObject({ built: 64, progress: 0, planned: 10 })
    expect(find(/Zakat Manager/).map((f) => f.status)).toEqual(['built'])
    expect(find(/WhatsApp reminders/).map((f) => f.status)).toEqual(['planned'])
    expect(find(/invites on WhatsApp/).map((f) => f.status)).toEqual(['built'])
    expect(find(/Install on your phone/).map((f) => f.status)).toEqual(['built'])
    expect(find(/Exchange rates fetched/).map((f) => f.status)).toEqual(['built'])
    expect(find(/Card due dates/).map((f) => f.status)).toEqual(['built'])
    expect(find(/Dark mode/).map((f) => f.status)).toEqual(['built'])
  })
  it('nothing decided against is listed', () => {
    const banned = /\b(tags?|payroll|invoic|bank feeds?|tax filing|native app|scheduled report|legal will)/i
    expect(FEATURES.filter((f) => banned.test(`${f.title} ${f.line}`))).toEqual([])
  })
  it('every guide id exists', () =>
    expect(FEATURES.filter((f) => f.guide && !GUIDES.some((g) => g.id === f.guide))).toEqual([]))
  it('ids are unique and eight features carry a demo', () => {
    expect(new Set(FEATURES.map((f) => f.id)).size).toBe(FEATURES.length)
    const demos = FEATURES.filter((f) => f.demo).map((f) => f.demo).sort()
    expect(demos).toEqual(['budget', 'drill', 'import', 'investment', 'loan', 'nominee', 'reminder', 'vault'])
  })
  it('the import guide names CSV, OFX and QIF', () => {
    const g = GUIDES.find((x) => x.id === 'import')!
    const text = `${g.what} ${g.steps.join(' ')} ${g.tip}`
    for (const f of ['CSV', 'OFX', 'QIF']) expect(text).toContain(f)
  })
})
