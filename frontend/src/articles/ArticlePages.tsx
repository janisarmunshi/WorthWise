/** The articles section. These pages are plain HTML and CSS with no app behind them: they are written when the
 * site is built (scripts/prerender.mjs), so they open the same for everyone, signed in or not. To see them,
 * run `npm run build` and `npm run preview`; the dev server does not serve them. */
import type { ReactNode } from 'react'
import { Logo } from '@/components/brand/Logo'
import { AUDIENCES, publicHref, type Audience } from '@/components/landing/audiences'
import { ARTICLES, articleHref } from '.'
import type { Article } from './types'

const day = (iso: string) => new Date(`${iso}T00:00:00Z`).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' })

function Shell({ children }: { children: ReactNode }) {
  return (
    <div className="landing flex min-h-screen flex-col bg-[#EFE6D8] text-[#2B1D16]">
      <header className="bg-[#2B1D16] text-[#EFE6D8]">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-5 py-4 md:px-8">
          <a href="/" className="landing-focus-light rounded" aria-label="WorthWise home"><Logo tone="paper" size="sm" /></a>
          <a href="/articles/" className="landing-focus-light rounded-md px-2 py-2 text-sm hover:underline">Articles</a>
        </div>
      </header>
      <main className="flex-1">{children}</main>
      <footer className="bg-[#2B1D16] text-sm text-[#EFE6D8]/70">
        <div className="mx-auto max-w-6xl space-y-2 px-5 py-8 md:px-8">
          <p className="flex flex-wrap gap-x-4 gap-y-1">
            {(Object.keys(AUDIENCES) as Audience[]).map((a) => (
              <a key={a} href={publicHref(AUDIENCES[a].path)} className="landing-focus-light rounded text-[#EFE6D8] hover:underline">{AUDIENCES[a].label}</a>
            ))}
          </p>
          <p>WorthWise is a MarketYantra product.</p>
        </div>
      </footer>
    </div>
  )
}

export function ArticlePage({ article }: { article: Article }) {
  const { Body } = article
  return (
    <Shell>
      <article className="mx-auto max-w-[42rem] px-5 py-12 md:py-16">
        <h1 className="landing-display text-[2.3rem] leading-[1.1] md:text-5xl">{article.heading}</h1>
        <p className="mt-5 text-sm text-[#5E4A3C]">
          WorthWise, <time dateTime={article.published}>{day(article.published)}</time>. {article.minutes} minute read.
        </p>
        <div className="article-body mt-8"><Body /></div>
        <div className="mt-12 border-t-2 border-[#C9A227] pt-8">
          <p className="landing-display text-2xl">Keep the house money in one place you can both see.</p>
          <a href={article.next.path} className="landing-focus mt-5 inline-block rounded-[3px] bg-[#2B1D16] px-5 py-3 font-semibold text-[#EFE6D8] hover:bg-[#3d2a20]">{article.next.label}</a>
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
        <p className="mt-5 text-lg leading-relaxed">Practical articles for families who earn in one country and build in another.</p>
        <ul className="mt-8 border-b border-[#2B1D16]/15">
          {ARTICLES.map((a) => (
            <li key={a.slug} className="border-t border-[#2B1D16]/15 py-6">
              <h2 className="text-xl font-bold leading-snug"><a href={articleHref(a.slug)} className="landing-focus rounded underline decoration-[#C9A227] decoration-2 underline-offset-4 hover:decoration-[#2B1D16]">{a.heading}</a></h2>
              <p className="mt-2 leading-relaxed">{a.summary}</p>
              <p className="mt-2 text-sm text-[#5E4A3C]"><time dateTime={a.published}>{day(a.published)}</time>. {a.minutes} minute read.</p>
            </li>
          ))}
        </ul>
      </div>
    </Shell>
  )
}
