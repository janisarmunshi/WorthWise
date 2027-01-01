/** The articles section. These pages are plain HTML and CSS with no app behind them: they are written when the
 * site is built (scripts/prerender.mjs), so they open the same for everyone, signed in or not. To see them,
 * run `npm run build` and `npm run preview`; the dev server does not serve them. */
import type { ReactNode } from 'react'
import { Logo } from '@/components/brand/Logo'
import { AUDIENCES, publicHref, type Audience } from '@/components/landing/audiences'
import { ARTICLES, articleHref } from '.'
import type { Article } from './types'
import { LegalLinks } from '@/legal/LegalLinks'

/** A date as public pages show it: 26 December 2026. */
export const day = (iso: string) => new Date(`${iso}T00:00:00Z`).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' })

export function Shell({ children }: { children: ReactNode }) {
  return (
    <div className="landing flex min-h-screen flex-col bg-[#F4FBF6] text-[#1A1A1A]">
      <header className="border-b-2 border-[#1A1A1A] bg-white text-[#1A1A1A]">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-5 py-4 md:px-8">
          <a href="/" className="landing-focus rounded" aria-label="CountPanda home"><Logo size="sm" /></a>
          <a href="/articles/" className="landing-focus rounded-md px-2 py-2 text-sm hover:underline">Articles</a>
        </div>
      </header>
      <main className="flex-1">{children}</main>
      <footer className="bg-[#1A1A1A] text-sm text-[#F4FBF6]/70">
        <div className="mx-auto max-w-6xl space-y-2 px-5 py-8 md:px-8">
          <p className="flex flex-wrap gap-x-4 gap-y-1">
            {(Object.keys(AUDIENCES) as Audience[]).map((a) => (
              <a key={a} href={publicHref(AUDIENCES[a].path)} className="landing-focus-light rounded text-[#F4FBF6] hover:underline">{AUDIENCES[a].label}</a>
            ))}
          </p>
          <LegalLinks />
        </div>
      </footer>
    </div>
  )
}

/** Where an inner page sits: CountPanda › Articles › this page. The last step is the page itself and has no link. */
export function Breadcrumb({ trail }: { trail: [string, string][] }) {
  return (
    <nav aria-label="Breadcrumb" className="mb-6 text-sm text-[#4A5550]">
      <ol className="flex flex-wrap items-center gap-x-2 gap-y-1">
        {trail.map(([name, href], i) => (
          <li key={i} className="flex items-center gap-x-2">
            {i > 0 && <span aria-hidden="true">›</span>}
            {i < trail.length - 1 ? <a href={href} className="landing-focus rounded underline">{name}</a> : <span aria-current="page">{name}</span>}
          </li>
        ))}
      </ol>
    </nav>
  )
}

/** Shown for an address that does not exist (dist/404.html). */
export function NotFoundPage() {
  return (
    <Shell>
      <div className="mx-auto max-w-[42rem] px-5 py-12 md:py-16">
        <h1 className="landing-display text-[2.3rem] leading-[1.1] md:text-5xl">This page does not exist</h1>
        <p className="mt-5 text-lg">The address may have a typo, or the page has moved. These do exist:</p>
        <ul className="mt-6 list-disc space-y-2 pl-6 text-lg">
          <li><a href="/" className="landing-focus rounded underline">CountPanda home</a></li>
          <li><a href="/articles/" className="landing-focus rounded underline">Articles</a></li>
          <li><a href="/nominee/" className="landing-focus rounded underline">Nominee access</a></li>
          <li><a href="/family-business/" className="landing-focus rounded underline">Family business</a></li>
        </ul>
      </div>
    </Shell>
  )
}

export function ArticlePage({ article }: { article: Article }) {
  const { Body } = article
  return (
    <Shell>
      <article className="mx-auto max-w-[42rem] px-5 py-12 md:py-16">
        <Breadcrumb trail={[['CountPanda', '/'], ['Articles', '/articles/'], [article.heading, '']]} />
        <h1 className="landing-display text-[2.3rem] leading-[1.1] md:text-5xl">{article.heading}</h1>
        <p className="mt-5 text-sm text-[#4A5550]">
          CountPanda, <time dateTime={article.published}>{day(article.published)}</time>. {article.minutes} minute read.
        </p>
        <div className="article-body mt-8"><Body /></div>
        <div className="mt-12 border-t-2 border-[#FFB627] pt-8">
          <p className="landing-display text-2xl">{article.closing}</p>
          <a href={article.next.path} className="landing-focus mt-5 inline-block rounded-full bg-[#1A1A1A] px-6 py-3 font-semibold text-white hover:bg-[#333333]">{article.next.label}</a>
        </div>
      </article>
    </Shell>
  )
}

export function ArticlesIndex() {
  return (
    <Shell>
      <div className="mx-auto max-w-[42rem] px-5 py-12 md:py-16">
        <h1 className="landing-display text-[2.3rem] leading-[1.1] md:text-5xl">Family money, in plain words</h1>
        <p className="mt-5 text-lg leading-relaxed">Practical articles for families who earn in one country and build in another. Some are in Hinglish, for families in India.</p>
        <ul className="mt-8 border-b border-[#1A1A1A]/15">
          {ARTICLES.map((a) => (
            <li key={a.slug} lang={a.lang} className="border-t border-[#1A1A1A]/15 py-6">
              <h2 className="text-xl font-bold leading-snug"><a href={articleHref(a.slug)} className="landing-focus rounded underline decoration-[#FFB627] decoration-2 underline-offset-4 hover:decoration-[#1A1A1A]">{a.heading}</a></h2>
              <p className="mt-2 leading-relaxed">{a.summary}</p>
              <p className="mt-2 text-sm text-[#4A5550]" lang="en"><time dateTime={a.published}>{day(a.published)}</time>. {a.minutes} minute read.{a.lang === 'hi-Latn' && ' In Hinglish.'}</p>
            </li>
          ))}
        </ul>
      </div>
    </Shell>
  )
}
