import { describe, expect, it } from 'vitest'
import { capturePageSource, captureReferrer, captureSource, sendSignupCredit, sourceFrom, takePageSource, takeReferrer, takeSource } from '@/lib/signupSource'

const mem = () => { const m = new Map<string, string>(); return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), removeItem: (k: string) => void m.delete(k) } }

describe('signup source', () => {
  it('reads src or utm_source, lower-cased, and ignores anything odd', () => {
    expect(sourceFrom('?src=Instagram')).toBe('instagram')
    expect(sourceFrom('?utm_source=youtube&x=1')).toBe('youtube')
    expect(sourceFrom('?src=<script>')).toBeNull()
    expect(sourceFrom('')).toBeNull()
  })
  it('keeps the first source and hands it over once', () => {
    const s = mem()
    captureSource('?src=reel1', s); captureSource('?src=reel2', s)
    expect(takeSource(s)).toBe('reel1')
    expect(takeSource(s)).toBeNull()
  })
})

describe('referrer', () => {
  it('keeps the first valid ?ref= and hands it over once', () => {
    const s = mem()
    captureReferrer('?ref=AbCd1234', s); captureReferrer('?ref=zzzz9999', s); captureReferrer('?ref=<x>', s)
    expect(takeReferrer(s)).toBe('abcd1234')
    expect(takeReferrer(s)).toBeNull()
  })
})

describe('who gets the sign-up credit', () => {
  const api = () => {
    const calls: string[] = []
    return { calls, recordReferrer: async (c: string) => { calls.push(`referrer:${c}`) }, recordSignupSource: async (s: string) => { calls.push(`source:${s}`) } }
  }
  it('sends a campaign link before a referral, so the campaign is the source', async () => {
    const a = api()
    await sendSignupCredit({ referrer: 'abcd1234', source: 'instagram', page: 'ghana' }, a)
    expect(a.calls).toEqual(['source:instagram', 'referrer:abcd1234'])
  })
  it('sends a referral before the landing page, so the referral is the source', async () => {
    const a = api()
    await sendSignupCredit({ referrer: 'abcd1234', source: null, page: 'ghana' }, a)
    expect(a.calls).toEqual(['referrer:abcd1234', 'source:ghana'])
  })
  it('falls back to the landing page alone', async () => {
    const a = api()
    await sendSignupCredit({ referrer: null, source: null, page: 'nigeria' }, a)
    expect(a.calls).toEqual(['source:nigeria'])
  })
  it('keeps the landing page apart from campaign links, first page wins, sent once', () => {
    const s = mem()
    capturePageSource('ghana', s)
    capturePageSource('india', s)
    expect(takeSource(s)).toBeNull()
    expect(takePageSource(s)).toBe('ghana')
    expect(takePageSource(s)).toBeNull()
  })
})
