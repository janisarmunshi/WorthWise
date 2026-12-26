import { describe, expect, it } from 'vitest'
import { renderToStaticMarkup } from 'react-dom/server'
import { COUNTRY_SETS } from '../countries'
import { PassbookHero } from '../PassbookHero'

describe('passbook hero', () => {
  it('announces the total together with what it is', () => {
    const html = renderToStaticMarkup(<PassbookHero set={COUNTRY_SETS.gh} />)
    const live = html.match(/<div[^>]*aria-live="polite"[^>]*aria-atomic="true"[^>]*>(.*?)<\/div>/)
    expect(live).not.toBeNull()
    expect(live![1]).toContain('Family total')
    expect(live![1]).toMatch(/\d/)
  })
})

describe('agreeing on sign-up', () => {
  it('says signing up means agreeing to the terms and privacy notice, with links', async () => {
    const { Hero } = await import('../Hero')
    const { AUDIENCES } = await import('../audiences')
    for (const html of [
      renderToStaticMarkup(<PassbookHero set={COUNTRY_SETS.gh} />),
      renderToStaticMarkup(<Hero page={AUDIENCES.nominee} set={COUNTRY_SETS.gh} />),
    ]) {
      expect(html).toContain('href="/terms/"')
      expect(html).toContain('href="/privacy/"')
      expect(html.replace(/<[^>]*>/g, '')).toMatch(/By creating an account you agree to the Terms of service and the Privacy notice/)
    }
  })
})
