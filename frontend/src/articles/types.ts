import type { ComponentType } from 'react'

export interface ArticleMeta {
  /** Its address: /articles/<slug>/. Never change it once published. */
  slug: string
  /** For search results and link previews, CountPanda included; at most 70 characters. */
  title: string
  /** At most 160 characters. */
  description: string
  /** The heading on the page. */
  heading: string
  /** One or two sentences under the heading and in the list of articles. */
  summary: string
  /** YYYY-MM-DD */
  published: string
  /** YYYY-MM-DD, when the text was changed after publishing; the sitemap tells search engines. */
  updated?: string
  /** Set for articles not in English: 'hi-Latn' is Hindi in Latin letters (Hinglish). No language pairs for those. */
  lang?: 'hi-Latn'
  minutes: number
  /** The line above the closing button. */
  closing: string
  /** The public page the closing button opens. */
  next: { path: string; label: string }
}

export interface Article extends ArticleMeta {
  Body: ComponentType
}
