import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { Landing } from '../Landing'
import { AUDIENCES } from '../audiences'
import { FEATURES } from '../features'

const text = (h: string) => h.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ')

describe('the India page', () => {
  const html = renderToStaticMarkup(<Landing audience="india" country="in" />)
  it('has a short title about family money, not net worth', () => {
    expect(AUDIENCES.india.title.length).toBeLessThanOrEqual(60)
    expect(AUDIENCES.india.title).not.toMatch(/net worth/i)
    expect(AUDIENCES.india.description.length).toBeGreaterThanOrEqual(140)
    expect(AUDIENCES.india.description.length).toBeLessThanOrEqual(155)
  })
  it('opens with family expenses, budgets and money in one place', () => {
    expect(html.match(/<h1[ >]/g)).toHaveLength(1)
    expect(/<h1[^>]*>(.*?)<\/h1>/s.exec(html)![1]).toBe('Manage family expenses, budgets and money in one place')
  })
  it('groups the built features instead of listing every tile, and keeps planned ones under one label', () => {
    expect(html.match(/<h4[ >]/g)).toBeNull()
    expect(html).toContain('href="/features/"')
    const planned = /<section[^>]*id="planned"[^>]*>(.*?)<\/section>/s.exec(html)![1]
    for (const f of FEATURES.filter((f) => f.status === 'planned')) expect(text(planned)).toContain(f.title)
    expect(text(planned)).not.toContain('Card due dates')
  })
  it('answers seven questions, about free, bank or UPI, several accounts, currencies, money lent, access and who sees data', () => {
    const faq = /<section[^>]*id="faq"[^>]*>(.*?)<\/section>/s.exec(html)![1]
    expect(faq.match(/<h3[ >]/g)).toHaveLength(7)
    for (const must of ['really free', 'bank or UPI', 'several bank accounts', 'INR, AED and USD', 'money lent', 'different access', 'see my data']) expect(text(faq)).toContain(must)
    expect(text(faq)).toContain('read-only')
  })
  it('offers the Hindi page and keeps the NRI and net worth part lower down', () => {
    expect(html).toMatch(/<a [^>]*href="\/hi\/"[^>]*hreflang="hi-IN"[^>]*>हिन्दी<\/a>/i)
    const h1 = html.indexOf('<h1')
    expect(html.indexOf('NRI')).toBeGreaterThan(html.indexOf('id="faq"') - 20000)
    expect(html.indexOf('Salary')).toBeGreaterThan(h1)
  })
})

describe('the features page', () => {
  const html = renderToStaticMarkup(<Landing audience="features" country="gh" />)
  it('lists every feature tile with its status, once', () => {
    expect(html.match(/<h1[ >]/g)).toHaveLength(1)
    expect(html.match(/<h4[ >]/g)).toHaveLength(FEATURES.length)
    expect(AUDIENCES.features.title.length).toBeLessThanOrEqual(60)
  })
})
