import type { FaqItem } from '@/components/landing/Faq'

/** What every guide page has, readable without React (the sitemap and head tags use it). */
export interface GuideMeta {
  /** Without the trailing slash, like the other public pages. */
  path: string
  lang: 'hi-IN' | 'en-IN'
  /** Under 60 characters where the words allow. */
  title: string
  /** 110 to 160 characters. */
  description: string
  heading: string
  /** The preview picture in public/og/<picture>.png. */
  picture: string
  /** The page that says the same thing in the other language, if there is one. */
  twin?: string
  faqHeading: string
  faq: FaqItem[]
}

export interface GuideItem {
  title: string
  text: string
}

export interface GuideSection {
  heading: string
  white?: boolean
  /** Cards with a heading each. */
  items?: GuideItem[]
  cols?: 2 | 3
  /** Numbered steps. */
  steps?: GuideItem[]
  /** Plain paragraphs (a worked example, for instance). */
  paragraphs?: string[]
  /** A small grey line under the section. */
  note?: string
  links?: { href: string; label: string; lang?: string }[]
}

/** A guide page written as data and drawn by GuidePage. */
export interface GuideContent extends GuideMeta {
  intro: string
  /** The sign-up source the page's links carry: page-<something>. */
  source: string
  book: { caption: string; rows: [string, string][]; total: [string, string]; stamp: string }
  sections: GuideSection[]
  closing: string
}
