import { useEffect, useState } from 'react'
import { InstallButton } from '@/components/InstallButton'
import { startLogin } from '@/lib/auth'
import links from './content.json'
import { FeatureBoard } from './FeatureBoard'
import { Hero } from './Hero'
import { TileDemo } from './TileDemo'
import { LegalLinks } from '@/legal/LegalLinks'
import { PassbookHero } from './PassbookHero'
import { COUNTRY_SETS, chosenCountry, rememberCountry, type Country } from './countries'
import { CountrySwitcher } from './CountrySwitcher'
import { FamilyFeatures, FreeBand, NomineeBlock, SharingBlock, ThreeCards, TrustRow } from './HomeSections'
import { NomineePage } from './NomineePage'
import { BusinessQuote } from './FamilyBusinessPage'
import { HomeArticles } from './HomeArticles'
import { Logo } from '@/components/brand/Logo'
import { AUDIENCES, countryFor, publicHref, type Audience } from './audiences'
import { IndiaPage } from './IndiaPage'
import { hindiFor } from './seo'

const selfHostMail = () =>
  `mailto:${links.contact_email}?subject=${encodeURIComponent('CountPanda on my own server')}`

/** The public pages for people who are not signed in: the general one, or one written for an audience. */
export function Landing({ audience = 'home', country }: { audience?: Audience; country?: Country }) {
  const page = AUDIENCES[audience]
  const steps = page.steps ?? STEPS
  const fixed = countryFor(audience)
  const [picked, setPicked] = useState<Country>(() => fixed ?? country ?? chosenCountry())
  const set = COUNTRY_SETS[fixed ?? picked]
  const passbookPage = audience === 'home' || (fixed != null && audience !== 'india')
  // the Hindi page that says the same: always for the India pages, on the general page once India is chosen
  const hindi = hindiFor(page.path)
  const showHindi = hindi != null && (audience !== 'home' || (fixed ?? picked) === 'in')
  // a country page is its own address; elsewhere the choice changes the sample family in place
  const pickCountry = (c: Country) => {
    rememberCountry(c)
    if (fixed) window.location.assign(publicHref(COUNTRY_SETS[c].path))
    else setPicked(c)
  }

  // each page has its own title and description for search results and link previews
  useEffect(() => {
    document.title = page.title
    let meta = document.querySelector<HTMLMetaElement>('meta[name="description"]')
    if (!meta) {
      meta = document.createElement('meta')
      meta.name = 'description'
      document.head.appendChild(meta)
    }
    meta.content = page.description
  }, [page])

  return (
    <div className="landing min-h-screen bg-[#F4FBF6] text-[#1A1A1A]">
      <header className="border-b-2 border-[#1A1A1A] bg-white text-[#1A1A1A]">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-2 px-4 sm:gap-3 sm:px-5 py-4 md:px-8">
          <a href="/" className="landing-focus flex shrink-0 items-center rounded" aria-label="CountPanda home">
            <Logo size="sm" className="max-[399px]:[&>span:last-child]:sr-only" />
          </a>
          <nav className="flex items-center gap-0.5 sm:gap-2">
            {(['family-business', 'nominee', 'self-hosting'] as Audience[]).map((a) => (
              <a key={a} href={publicHref(AUDIENCES[a].path)}
                className={`landing-focus hidden whitespace-nowrap rounded-full px-2 py-2 text-sm xl:inline ${audience === a ? 'bg-[#DDF5E8] font-semibold text-[#1A1A1A]' : 'text-[#1A1A1A]/75 hover:text-[#1A1A1A]'}`}>
                {AUDIENCES[a].label}
              </a>
            ))}
            <a href="#features" className="landing-focus hidden whitespace-nowrap rounded-full px-2 py-2 text-sm text-[#1A1A1A]/75 hover:text-[#1A1A1A] md:inline">Features</a>
            <span className="hidden md:inline"><InstallButton tone="public" /></span>
            <span className="hidden md:inline"><CountrySwitcher value={fixed ?? picked} onChange={pickCountry} /></span>
            {showHindi && (
              <a href={hindi} hrefLang="hi-IN" lang="hi" className="landing-focus hidden whitespace-nowrap rounded-full px-3 py-2 text-sm font-medium text-[#1A1A1A] hover:underline sm:inline">हिन्दी</a>
            )}
            <button onClick={() => void startLogin()} className="landing-focus whitespace-nowrap rounded-full px-1.5 py-2 text-[13px] font-medium sm:text-sm text-[#1A1A1A] hover:underline sm:px-3">Sign in</button>
            <button onClick={() => void startLogin({ signup: true })} className="landing-focus whitespace-nowrap rounded-full bg-[#0E8250] px-2.5 py-2 text-[13px] font-semibold sm:text-sm text-white hover:bg-[#0B6E43] sm:px-4">
              Create free account
            </button>
          </nav>
        </div>
        <div className="flex items-center justify-between gap-3 border-t border-[#1A1A1A]/10 px-4 py-1.5 md:hidden">
          <InstallButton tone="public" />
          {showHindi && <a href={hindi} hrefLang="hi-IN" lang="hi" className="landing-focus rounded px-1 py-1 text-sm font-medium text-[#1A1A1A] underline sm:hidden">हिन्दी</a>}
          <span className="ml-auto"><CountrySwitcher value={fixed ?? picked} onChange={pickCountry} /></span>
        </div>
      </header>

      <main>
        {passbookPage ? (
          <>
            <PassbookHero key={set.country} set={set} />
            <FreeBand />
            <ThreeCards set={set} />
            <TrustRow />
            <NomineeBlock set={set} />
            <SharingBlock set={set} />
          </>
        ) : audience === 'india' ? (
          <IndiaPage set={set} />
        ) : audience === 'nominee' ? (
          <NomineePage set={set} />
        ) : audience === 'features' ? (
          <section className="bg-[#F4FBF6]">
            <div className="mx-auto max-w-6xl px-5 py-14 md:px-8 md:py-20">
              <h1 className="landing-display max-w-2xl text-[2.6rem] leading-[1.06] sm:text-5xl">Everything CountPanda does</h1>
              <p className="mt-6 max-w-xl text-lg leading-relaxed text-[#4A5550]">
                Every feature, by area, with what is built and what is still planned. Nothing here is promised before it works.
              </p>
            </div>
          </section>
        ) : (
          <>
            <Hero page={page} set={set} />
            {audience === 'family-business' && <BusinessQuote set={set} />}
          </>
        )}

        {page.highlights && (
          <section>
            <div className="mx-auto max-w-6xl px-5 py-20 md:px-8">
              <h2 className="landing-display max-w-2xl text-3xl text-[#1A1A1A] md:text-4xl">{page.highlightsTitle}</h2>
              <ul className="mt-10 grid gap-x-10 border-b border-[#1A1A1A]/15 sm:grid-cols-2">
                {page.highlights.map((h) => (
                  <li key={h.title} className="border-t border-[#1A1A1A]/15 py-5">
                    <h3 className="text-lg font-semibold text-[#1A1A1A]">{h.title}</h3>
                    <p className="mt-1.5 max-w-prose leading-relaxed">{h.text}</p>
                  </li>
                ))}
              </ul>
            </div>
          </section>
        )}

        {passbookPage && <FamilyFeatures set={set} />}
        {audience !== 'india' && <FeatureBoard renderDemo={(id) => <TileDemo id={id} />} showStrip={!passbookPage} forBusiness={passbookPage} />}


        <section>
          <div className="mx-auto max-w-6xl px-5 py-20 md:px-8">
            <h2 className="landing-display text-3xl text-[#1A1A1A] md:text-4xl">{page.steps ? 'How self-hosting works' : 'Getting started takes three steps'}</h2>
            <ol className="landing-steps mt-10 grid gap-8 md:grid-cols-3 md:gap-10">
              {steps.map((s, i) => (
                <li key={s.title} className="landing-step relative pl-14 md:pl-0 md:pt-16">
                  <span className="landing-display absolute left-0 top-0 flex h-10 w-10 items-center justify-center rounded-full border-2 border-[#1A1A1A] bg-[#FFB627] text-lg text-[#1A1A1A]" aria-hidden="true">{i + 1}</span>
                  <h3 className="text-lg font-semibold text-[#1A1A1A]">{s.title}</h3>
                  <p className="mt-2 max-w-sm leading-relaxed">{s.text}</p>
                </li>
              ))}
            </ol>

            {audience !== 'self-hosting' && (
              <div className="mt-16 grid gap-6 rounded-[22px] border-2 border-[#1A1A1A] bg-white p-6 md:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)] md:items-center md:p-8">
                <div>
                  <h2 className="landing-display text-2xl text-[#1A1A1A] md:text-3xl">Prefer your own server?</h2>
                  <p className="mt-3 max-w-xl leading-relaxed">
                    Run CountPanda on a server you control. We set it up with you for a small one-time fee, and every
                    later upgrade is installed for you at no extra cost.
                  </p>
                </div>
                {links.contact_email && (
                  <div className="md:text-right">
                    <a href={selfHostMail()}
                      className="landing-focus inline-block rounded-full bg-[#1A1A1A] px-6 py-3 font-semibold text-white hover:bg-[#333333]">
                      Ask about self-hosting
                    </a>
                    <p className="mt-2 break-words text-sm text-[#4A5550]">{links.contact_email}</p>
                    <a href="/self-hosting/" className="landing-focus mt-1 inline-block rounded text-sm text-[#1A1A1A] underline">More about self-hosting</a>
                  </div>
                )}
              </div>
            )}
          </div>
        </section>

        {(passbookPage || audience === 'india') && <HomeArticles countryPath={set.path} />}

        <section className="bg-[#1A1A1A] text-[#F4FBF6]">
          <div className="mx-auto max-w-6xl px-5 py-20 md:px-8">
            <div className="grid gap-10 border-t-2 border-[#FFB627] pt-10 md:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)] md:items-end">
              <div>
                <h2 className="landing-display text-3xl md:text-5xl">Your books stay yours</h2>
                <p className="mt-5 max-w-xl leading-relaxed text-[#F4FBF6]/85">
                  Each family&apos;s records are kept apart in the database itself, not just hidden on screen. People you
                  invite see only the projects you give them, and full amounts stay with those you choose. Nothing is
                  sold or shared with advertisers. Sign-in runs on authYantra, our own identity service, with two-step
                  sign-in available for every account.
                </p>
              </div>
              <div className="flex flex-wrap gap-3 md:justify-end">
                <button onClick={() => void startLogin({ signup: true })} className="landing-focus-light rounded-full bg-[#FFB627] px-6 py-3 font-semibold text-[#1A1A1A] hover:bg-[#FFC54D]">
                  Create free account
                </button>
                <button onClick={() => void startLogin()} className="landing-focus-light rounded-full border-2 border-[#F4FBF6]/60 px-6 py-3 font-semibold text-[#F4FBF6] hover:bg-[#F4FBF6]/10">
                  Sign in
                </button>
              </div>
            </div>
          </div>
        </section>
      </main>

      <footer className="bg-[#1A1A1A] text-[#F4FBF6]/70">
        <div className="mx-auto max-w-6xl px-5 md:px-8">
        <div className="flex flex-wrap items-start justify-between gap-x-8 gap-y-4 border-t border-[#F4FBF6]/10 py-8 text-sm">
          <div className="space-y-1">
            <p className="flex flex-wrap gap-x-4 gap-y-1">
              {(Object.keys(AUDIENCES) as Audience[]).filter((a) => a !== audience).map((a) => (
                <a key={a} href={publicHref(AUDIENCES[a].path)} className="landing-focus-light rounded text-[#F4FBF6] hover:underline">{AUDIENCES[a].label}</a>
              ))}
              <a href="/articles/" className="landing-focus-light rounded text-[#F4FBF6] hover:underline">Articles</a>
              <a href="/hi/" hrefLang="hi-IN" lang="hi" className="landing-focus-light rounded text-[#F4FBF6] hover:underline">हिन्दी</a>
            </p>
            <p>Sign-in and access control are provided by authYantra, MarketYantra&apos;s identity and access management service.</p>
            <LegalLinks />
          </div>
          <button onClick={() => void startLogin()} className="landing-focus-light rounded px-1 text-[#F4FBF6] hover:underline">Sign in</button>
        </div>
        </div>
      </footer>
    </div>
  )
}


const STEPS = [
  { title: 'Create your free account', text: 'Use your email and a password you choose. No card needed.' },
  { title: 'Set up your first project', text: 'Pick your main currency and name a project: your home, a business, or the money you keep in another country.' },
  { title: 'Invite the people involved', text: 'Send an invitation by email and choose what each person can do before they arrive.' },
]
