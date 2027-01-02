import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { SITE, sitemapXml } from '@/components/landing/seo'
import { ArticlesIndex } from '@/articles/ArticlePages'
import { LEGAL_PAGES, legalHead } from './pages'
import { CONTACT_EMAIL } from './paths'

const text = (html: string) => html.replace(/<[^>]*>/g, ' ').replace(/&#x27;|&apos;/g, "'").replace(/\s+/g, ' ')

describe('privacy notice and terms', () => {
  it.each(LEGAL_PAGES)('$path is ready to publish', (p) => {
    const html = renderToStaticMarkup(createElement(p.Page))
    expect(html.match(/<h1[ >]/g)).toHaveLength(1)
    expect(html).not.toContain('<button')  // plain pages: no script to answer one
    const words = text(html)
    for (const must of ['Fusion Corporation', 'Vadodara', 'contribute@marketyantra.com', 'Last updated']) expect(words).toContain(must)
    expect(sitemapXml()).toContain(`<loc>${SITE}${p.path}/</loc>`)
    const head = legalHead(p)
    expect(head.match(/<title>/g)).toHaveLength(1)
    expect(head).toContain(`<link rel="canonical" href="${SITE}${p.path}/" />`)
  })

  it('the terms carry the disclaimer, Indian law and Vadodara courts', () => {
    const terms = text(renderToStaticMarkup(createElement(LEGAL_PAGES.find((p) => p.path === '/terms')!.Page)))
    for (const must of ['may have bugs', 'cyberattack', 'impersonation', 'phishing', 'not a bank', 'laws of India', 'courts in Vadodara']) {
      expect(terms).toContain(must)
    }
  })

  it('the privacy notice says what is collected and who can see it, as the app works today', () => {
    const privacy = text(renderToStaticMarkup(createElement(LEGAL_PAGES.find((p) => p.path === '/privacy')!.Page)))
    for (const must of ['last 4 digits', 'no cookies', 'administrator', 'encrypted', 'not separately encrypted', 'mail.marketyantra.com', '18', 'Digital Personal Data Protection Act']) {
      expect(privacy).toContain(must)
    }
  })

  it('the privacy notice covers the bell: in-app messages, the offers switch and time zone', () => {
    const privacy = text(renderToStaticMarkup(createElement(LEGAL_PAGES.find((p) => p.path === '/privacy')!.Page)))
    for (const must of ['in-app messages', 'switch off offers', 'time zone', 'authYantra sends general messages but never sees who read them']) {
      expect(privacy).toContain(must)
    }
  })

  it('the privacy notice says visits are counted with Umami on our own server, without cookies or IP addresses', () => {
    const privacy = text(renderToStaticMarkup(createElement(LEGAL_PAGES.find((p) => p.path === '/privacy')!.Page)))
    for (const must of ['Umami', "CountPanda's own server", 'sets no cookies', 'keeps no IP address', 'Do Not Track', 'nothing after a ? or #']) {
      expect(privacy).toContain(must)
    }
    expect(privacy).not.toContain('no trackers or analytics')
    const page = LEGAL_PAGES.find((p) => p.path === '/privacy')!
    expect(page.description).toContain('no third-party trackers')
  })

  it('the privacy notice covers Zakat Manager as it works today, and never claims a scholar checked it', () => {
    const privacy = text(renderToStaticMarkup(createElement(LEGAL_PAGES.find((p) => p.path === '/privacy')!.Page)))
    for (const must of ['Zakat Manager, only if you switch it on', 'not in the family backup', 'not counted by the visit counter',
      'never shown to anyone else', 'Delete my Zakat data', 'If you leave an organisation or are removed from it, your Zakat records there are deleted']) {
      expect(privacy).toContain(must)
    }
    for (const p of LEGAL_PAGES) {
      const words = text(renderToStaticMarkup(createElement(p.Page))).toLowerCase()
      expect(words).not.toMatch(/scholar[^.]*(reviewed|checked by|approved)|(reviewed|checked|approved) by[^.]*scholar/)
    }
  })

  it('the privacy notice covers statement layouts as they work today', () => {
    const privacy = text(renderToStaticMarkup(createElement(LEGAL_PAGES.find((p) => p.path === '/privacy')!.Page)))
    for (const must of ['Statement layouts you offer', 'never holds amounts', 'label words']) expect(privacy).toContain(must)
  })

  it('the privacy notice covers notifications and WhatsApp as they work today', () => {
    const privacy = text(renderToStaticMarkup(createElement(LEGAL_PAGES.find((p) => p.path === '/privacy')!.Page)))
    for (const must of ['Notifications sent.', 'never the message itself', 'Kept for 13 months.', 'WhatsApp (Meta).',
      'to-do alerts the day before', 'your WhatsApp number and when you agreed to WhatsApp notifications']) expect(privacy).toContain(must)
    // the 13-month record holds to-do alerts, subscription alerts and automatic reminders to people who owe you
    expect(privacy).toContain('A record of each to-do alert, subscription alert and automatic reminder to someone who owes you: what it was about, when, and the email address or number it went to, never the message itself. Kept for 13 months.')
    expect(privacy).toContain('subscription alerts the day before a subscription is charged')
  })

  it('the privacy notice covers reminders to people who owe you as they work today', () => {
    const privacy = text(renderToStaticMarkup(createElement(LEGAL_PAGES.find((p) => p.path === '/privacy')!.Page)))
    expect(privacy).toContain("People who owe you. For an account you choose to send reminders from: the person's name, email and WhatsApp number, whether they agreed to WhatsApp, and when they asked to stop. Every reminder carries a link the person can use to stop them.")
    expect(privacy).toContain('automatic reminder to someone who owes you:')
    expect(privacy).toContain('reminders to people who owe you (rent, customers, loans), only for accounts you switch on, which go out in your name')
    expect(privacy).not.toContain('money-lent reminder')
    // Meta also receives the number and message of WhatsApp reminders to people who owe you
    expect(privacy).toContain('WhatsApp reminders to someone who owes you')
    expect(privacy).not.toContain('receives your number and the message')
  })

  it('the privacy notice covers statement passwords and PDF statements as they work today', () => {
    const privacy = text(renderToStaticMarkup(createElement(LEGAL_PAGES.find((p) => p.path === '/privacy')!.Page)))
    for (const must of ['statement passwords', 'never shown', 'statement file itself is not kept', 'Private amounts, vault values and statement passwords are encrypted']) {
      expect(privacy).toContain(must)
    }
  })

  it('the privacy notice says the administrator can only read the books, as support access works today', () => {
    const privacy = text(renderToStaticMarkup(createElement(LEGAL_PAGES.find((p) => p.path === '/privacy')!.Page)))
    for (const must of ['read-only', "can't change anything", "export the organisation's data or download an account's ledger"]) {
      expect(privacy).toContain(must)
    }
    // report files and attached receipts can still be opened by the administrator: claim no more than that
    expect(privacy).not.toContain('download a copy of the books')
  })

  it('the privacy notice says how long the nightly backup copies are kept', () => {
    const privacy = text(renderToStaticMarkup(createElement(LEGAL_PAGES.find((p) => p.path === '/privacy')!.Page)))
    for (const must of ['every night', '14 days', '6 months']) expect(privacy).toContain(must)
  })

  it('every legal page carries the maker and app description for search engines', () => {
    for (const p of LEGAL_PAGES) expect(legalHead(p)).toContain('"@type":"Organization"')
  })
  it('every public page footer links to both', () => {
    const footer = renderToStaticMarkup(createElement(ArticlesIndex))
    expect(footer).toContain('href="/privacy/"')
    expect(footer).toContain('href="/terms/"')
    expect(text(footer)).toContain('may have bugs')
  })
})

describe('who makes CountPanda', () => {
  it('every public footer names Fusion Corporation, Vadodara, MarketYantra and the contact email', () => {
    const footers = [renderToStaticMarkup(createElement(ArticlesIndex)), ...LEGAL_PAGES.map((p) => renderToStaticMarkup(createElement(p.Page)))]
    for (const html of footers) {
      const words = text(html)
      for (const must of ['CountPanda is a Fusion Corporation product', 'Vadodara, Gujarat, India', 'MarketYantra', CONTACT_EMAIL]) expect(words).toContain(must)
      expect(html).toContain(`href="mailto:${CONTACT_EMAIL}"`)
    }
  })
  it('no page still calls CountPanda a MarketYantra product', async () => {
    const sources = import.meta.glob(['/src/**/*.tsx', '!/src/**/*.test.tsx', '!/src/**/__tests__/**'], { query: '?raw', import: 'default', eager: true }) as Record<string, string>
    expect(Object.entries(sources).filter(([, src]) => /MarketYantra product/.test(src)).map(([f]) => f)).toEqual([])
  })
})

describe('in the app', () => {
  it('Profile links to both pages', async () => {
    const { AppLegalLinks } = await import('./LegalLinks')
    const html = renderToStaticMarkup(createElement(AppLegalLinks))
    expect(html).toContain('href="/terms/"')
    expect(html).toContain('href="/privacy/"')
  })
})

describe('the maker is named MarketYantra', () => {
  const sources = import.meta.glob(['/src/**/*.{ts,tsx}', '!/src/**/*.test.{ts,tsx}', '!/src/**/__tests__/**'], {
    query: '?raw', import: 'default', eager: true,
  }) as Record<string, string>

  it('no page or data says MarketMantra', () => {
    expect(Object.keys(sources).length).toBeGreaterThan(50)
    const left = Object.entries(sources).filter(([, src]) => /MarketMantra/.test(src)).map(([file]) => file)
    expect(left).toEqual([])
  })

  it('the privacy notice and terms name only the operator', () => {
    for (const p of LEGAL_PAGES) {
      const words = text(renderToStaticMarkup(createElement(p.Page)))
      expect(words).not.toMatch(/under the \w+ name/)
    }
  })
})
