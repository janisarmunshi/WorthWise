import { describe, expect, it } from 'vitest'
import { captureReferrer, captureSource, sourceFrom, takeReferrer, takeSource } from '@/lib/signupSource'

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
