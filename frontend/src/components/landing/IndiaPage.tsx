import { startLogin } from '@/lib/auth'
import type { CountrySet } from './countries'
import { FEATURES } from './features'
import { Faq } from './Faq'
import { FreeBand, NomineeBlock } from './HomeSections'
import { INDIA } from './india'

const H2 = ({ children }: { children: string }) => (
  <h2 className="landing-display max-w-2xl text-3xl text-[#1A1A1A] md:text-[2.6rem] md:leading-tight">{children}</h2>
)

/** /india/: everyday problems first, then the built features in six groups, NRI and net worth lower down,
 * the planned features under one label, and the questions families ask. */
export function IndiaPage({ set }: { set: CountrySet }) {
  const planned = FEATURES.filter((f) => f.status === 'planned')
  return (
    <>
      <section className="bg-[#F4FBF6] text-[#1A1A1A]">
        <div className="mx-auto grid max-w-6xl gap-12 px-5 py-14 md:px-8 md:py-20 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)] lg:items-center lg:gap-16">
          <div>
            <h1 className="landing-display max-w-xl text-[2.6rem] leading-[1.06] sm:text-5xl lg:text-[3.4rem]">{INDIA.heading}</h1>
            <p className="mt-6 max-w-lg text-lg leading-relaxed text-[#4A5550]">{INDIA.intro}</p>
            <div className="mt-8 flex flex-wrap gap-3">
              <button onClick={() => void startLogin({ signup: true })}
                className="landing-focus rounded-full bg-[#0E8250] px-6 py-3 font-semibold text-white hover:bg-[#0B6E43]">
                Create free account
              </button>
              <a href="#faq" className="landing-focus rounded-full border-2 border-[#1A1A1A] bg-white px-6 py-3 font-semibold hover:bg-[#1A1A1A]/5">
                Questions answered
              </a>
            </div>
            <p className="mt-5 text-sm text-[#4A5550]">Free for ever, every feature. No ads, no bank login, and your data is never sold.</p>
            <p className="mt-2 text-sm text-[#4A5550]">
              यह पेज <a href="/hi/" hrefLang="hi-IN" lang="hi" className="underline">हिन्दी में</a> भी है।
            </p>
          </div>
          <figure className="landing-book px-6 py-6 text-[#1A1A1A] sm:px-8">
            <figcaption className="text-sm text-[#4A5550]">{INDIA.book.caption}</figcaption>
            <ul className="mt-2">
              {INDIA.book.rows.map(([label, amount]) => (
                <li key={label} className="landing-book-row flex justify-between gap-4 py-3 text-lg">
                  <span>{label}</span><b className="tabular-nums font-semibold">{amount}</b>
                </li>
              ))}
            </ul>
            <p className="landing-display mt-4 flex justify-between gap-4 border-t-2 border-[#1A1A1A] pt-4 text-xl">
              <span>{INDIA.book.total[0]}</span><span className="tabular-nums">{INDIA.book.total[1]}</span>
            </p>
            <span className="landing-stamp mt-5">An example family</span>
          </figure>
        </div>
      </section>

      <section className="bg-[#FFFFFF]">
        <div className="mx-auto max-w-6xl px-5 py-16 md:px-8 md:py-20">
          <H2>{INDIA.problemsHeading}</H2>
          <ul className="mt-10 grid gap-x-10 border-b border-[#1A1A1A]/15 sm:grid-cols-2">
            {INDIA.problems.map((p) => (
              <li key={p.title} className="border-t border-[#1A1A1A]/15 py-5">
                <h3 className="text-lg font-semibold text-[#1A1A1A]">{p.title}</h3>
                <p className="mt-1.5 max-w-prose leading-relaxed">{p.text}</p>
              </li>
            ))}
          </ul>
        </div>
      </section>

      <FreeBand />

      <section id="features" className="scroll-mt-4">
        <div className="mx-auto max-w-6xl px-5 py-16 md:px-8 md:py-20">
          <H2>{INDIA.groupsHeading}</H2>
          <ul className="mt-10 grid gap-x-10 border-b border-[#1A1A1A]/15 sm:grid-cols-2 lg:grid-cols-3">
            {INDIA.groups.map((g) => (
              <li key={g.title} className="border-t border-[#1A1A1A]/15 py-5">
                <h3 className="text-lg font-semibold text-[#1A1A1A]">{g.title}</h3>
                <p className="mt-1.5 leading-relaxed">{g.text}</p>
              </li>
            ))}
          </ul>
          <a href="/features/" className="landing-focus mt-8 inline-block rounded-full border-2 border-[#1A1A1A] bg-white px-6 py-3 font-semibold hover:bg-[#DDF5E8]">
            Everything CountPanda does, on one page
          </a>
        </div>
      </section>

      <NomineeBlock set={set} />

      <section className="bg-[#FFFFFF]">
        <div className="mx-auto grid max-w-6xl gap-8 px-5 py-16 md:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)] md:px-8 md:py-20">
          <div>
            <H2>{INDIA.nri.title}</H2>
            <p className="mt-5 max-w-xl text-lg leading-relaxed text-[#4A5550]">{INDIA.nri.text}</p>
          </div>
          <ul className="space-y-3 md:pt-3">
            {INDIA.nri.links.map(([href, label]) => (
              <li key={href}><a href={href} className="landing-focus rounded text-lg font-semibold underline">{label}</a></li>
            ))}
          </ul>
        </div>
      </section>

      <section id="planned" className="border-y border-[#1A1A1A]/15">
        <div className="mx-auto max-w-6xl px-5 py-12 md:px-8">
          <h2 className="text-xl font-semibold text-[#1A1A1A]">{INDIA.plannedHeading}</h2>
          <p className="mt-2 max-w-prose leading-relaxed text-[#4A5550]">{INDIA.plannedIntro}</p>
          <ul className="mt-4 flex flex-wrap gap-2">
            {planned.map((f) => (
              <li key={f.id} className="rounded-full border border-dashed border-[#1A1A1A]/50 px-3 py-1 text-sm">{f.title}</li>
            ))}
          </ul>
        </div>
      </section>

      <Faq heading={INDIA.faqHeading} items={INDIA.faq} />
    </>
  )
}
