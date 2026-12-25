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
