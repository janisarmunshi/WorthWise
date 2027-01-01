import { SITE, alternateTags, basicTags, breadcrumbLd, faqLd, publicUrl } from '@/components/landing/seo'
import type { GuideMeta } from './types'

/** The head of a guide page: its own canonical, the language pairing with its twin, the Devanagari font sheet
 * (Hindi pages only), the trail, and the visible questions as a FAQ description. */
export const guideHead = (p: GuideMeta): string => {
  const url = publicUrl(p.path)
  const hindi = p.lang === 'hi-IN'
  const trail: [string, string][] = p.path === '/hi'
    ? [['CountPanda', `${SITE}/`], [p.heading, url]]
    : hindi
      ? [['CountPanda', `${SITE}/`], ['हिन्दी', `${SITE}/hi/`], [p.heading, url]]
      : [['CountPanda', `${SITE}/`], ['India', `${SITE}/india/`], [p.heading, url]]
  return [
    ...basicTags({ title: p.title, description: p.description, url, image: p.picture, type: 'website', lang: p.lang }),
    ...alternateTags(p.path),
    ...(hindi ? ['<link rel="stylesheet" href="/fonts/devanagari.css" />'] : []),
    breadcrumbLd(trail),
    faqLd(p.faq),
  ].join('\n    ')
}
