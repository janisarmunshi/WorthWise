import { ARTICLE_META, articleHref } from '@/articles/meta'
import type { ArticleMeta } from '@/articles/types'

const COUNTRY_PAGES = ['/ghana/', '/nigeria/', '/india/']

/** The country's own articles first (those that send readers to its page; the Hinglish ones count as India's,
 * after its English ones), then the newest ones written for everyone; never another country's. */
export function pickArticles(countryPath: string, count = 3): ArticleMeta[] {
  const hinglish = (a: ArticleMeta) => a.lang === 'hi-Latn'
  const own = [
    ...ARTICLE_META.filter((a) => !hinglish(a) && a.next.path.startsWith(`${countryPath}/`)),
    ...(countryPath === '/india' ? ARTICLE_META.filter(hinglish) : []),
  ]
  const general = ARTICLE_META.filter((a) => !hinglish(a) && !COUNTRY_PAGES.some((c) => a.next.path.startsWith(c)))
  return [...own, ...general].slice(0, count)
}

/** A few articles on the home and country pages, so readers and search engines find them. */
export function HomeArticles({ countryPath }: { countryPath: string }) {
  const picked = pickArticles(countryPath)
  return (
    <section>
      <div className="mx-auto max-w-6xl px-5 pb-20 pt-2 md:px-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <h2 className="landing-display max-w-2xl text-3xl text-[#1A1A1A] md:text-4xl">Guides for keeping family money in order</h2>
          <a href="/articles/" className="landing-focus rounded font-medium text-[#1A1A1A] underline">All articles</a>
        </div>
        <ul className="mt-10 grid gap-x-10 border-b border-[#1A1A1A]/15 md:grid-cols-3">
          {picked.map((a) => (
            <li key={a.slug} className="border-t border-[#1A1A1A]/15 py-5">
              <h3 className="text-lg font-semibold leading-snug text-[#1A1A1A]">
                <a href={articleHref(a.slug)} className="landing-focus rounded hover:underline">{a.heading}</a>
              </h3>
              <p className="mt-2 max-w-prose leading-relaxed">{a.summary}</p>
              <p className="mt-2 text-sm text-[#4A5550]">{a.minutes} min read</p>
            </li>
          ))}
        </ul>
      </div>
    </section>
  )
}
