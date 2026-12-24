import { useEffect, useState } from 'react'
import { InstallButton } from '@/components/InstallButton'
import { startLogin } from '@/lib/auth'
import links from './content.json'
import { FeatureBoard } from './FeatureBoard'
import { Hero } from './Hero'
import { TileDemo } from './TileDemo'
import { PassbookHero } from './PassbookHero'
import { COUNTRY_SETS, chosenCountry, rememberCountry, type Country } from './countries'
import { CountrySwitcher } from './CountrySwitcher'
import { FamilyFeatures, FreeBand, NomineeBlock, SharingBlock, ThreeCards, TrustRow } from './HomeSections'
import { NomineePage } from './NomineePage'
import { BusinessQuote } from './FamilyBusinessPage'
import { HomeArticles } from './HomeArticles'
import { Logo } from '@/components/brand/Logo'
import { AUDIENCES, countryFor, publicHref, type Audience } from './audiences'

const selfHostMail = () =>
  `mailto:${links.contact_email}?subject=${encodeURIComponent('WorthWise on my own server')}`

/** The public pages for people who are not signed in: the general one, or one written for an audience. */
export function Landing({ audience = 'home', country }: { audience?: Audience; country?: Country }) {
  const page = AUDIENCES[audience]
  const steps = page.steps ?? STEPS
  const fixed = countryFor(audience)
  const [picked, setPicked] = useState<Country>(() => fixed ?? country ?? chosenCountry())
  const set = COUNTRY_SETS[fixed ?? picked]
  const passbookPage = audience === 'home' || fixed != null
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
    <div className="landing min-h-screen bg-[#EFE6D8] text-[#2B1D16]">
      <header className="border-b border-[#EFE6D8]/10 bg-[#2B1D16] text-[#EFE6D8]">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-2 px-4 sm:gap-3 sm:px-5 py-4 md:px-8">
          <a href="/" className="landing-focus-light flex shrink-0 items-center rounded" aria-label="WorthWise home">
            <Logo tone="paper" size="sm" className="max-[359px]:[&>span:last-child]:sr-only" />
          </a>
          <nav className="flex items-center gap-0.5 sm:gap-2">
            {(['family-business', 'nominee', 'self-hosting'] as Audience[]).map((a) => (
              <a key={a} href={publicHref(AUDIENCES[a].path)}
                className={`landing-focus-light hidden rounded-md px-3 py-2 text-sm lg:inline ${audience === a ? 'bg-[#EFE6D8]/15 text-[#EFE6D8]' : 'text-[#EFE6D8]/80 hover:text-[#EFE6D8]'}`}>
                {AUDIENCES[a].label}
              </a>
            ))}
            <a href="#features" className="landing-focus-light hidden rounded-md px-3 py-2 text-sm text-[#EFE6D8]/80 hover:text-[#EFE6D8] md:inline">Features</a>
            <span className="hidden md:inline"><InstallButton tone="cocoa" /></span>
            <span className="hidden md:inline"><CountrySwitcher value={fixed ?? picked} onChange={pickCountry} /></span>
            <button onClick={() => void startLogin()} className="landing-focus-light whitespace-nowrap rounded-md px-1.5 py-2 text-[13px] font-medium sm:text-sm text-[#EFE6D8] hover:underline sm:px-3">Sign in</button>
            <button onClick={() => void startLogin({ signup: true })} className="landing-focus-light whitespace-nowrap rounded-md bg-[#C9A227] px-2.5 py-2 text-[13px] font-semibold sm:text-sm text-[#2B1D16] hover:bg-[#d9b443] sm:px-4">
              Create free account
            </button>
          </nav>
        </div>
        <div className="flex items-center justify-between gap-3 border-t border-[#EFE6D8]/10 px-4 py-1.5 md:hidden">
          <InstallButton tone="cocoa" />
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
        ) : audience === 'nominee' ? (
          <NomineePage set={set} />
        ) : (
          <>
            <Hero page={page} set={set} />
            {audience === 'family-business' && <BusinessQuote set={set} />}
          </>
        )}

        {page.highlights && (
          <section>
            <div className="mx-auto max-w-6xl px-5 py-20 md:px-8">
              <h2 className="landing-display max-w-2xl text-3xl text-[#2B1D16] md:text-4xl">{page.highlightsTitle}</h2>
              <ul className="mt-10 grid gap-x-10 border-b border-[#2B1D16]/15 sm:grid-cols-2">
                {page.highlights.map((h) => (
                  <li key={h.title} className="border-t border-[#2B1D16]/15 py-5">
                    <h3 className="text-lg font-semibold text-[#2B1D16]">{h.title}</h3>
                    <p className="mt-1.5 max-w-prose leading-relaxed">{h.text}</p>
                  </li>
                ))}
              </ul>
            </div>
          </section>
        )}

        {passbookPage && <FamilyFeatures set={set} />}
        <FeatureBoard renderDemo={(id) => <TileDemo id={id} />} showStrip={!passbookPage} forBusiness={passbookPage} />


        <section>
          <div className="mx-auto max-w-6xl px-5 py-20 md:px-8">
            <h2 className="landing-display text-3xl text-[#2B1D16] md:text-4xl">{page.steps ? 'How self-hosting works' : 'Getting started takes three steps'}</h2>
            <ol className="landing-steps mt-10 grid gap-8 md:grid-cols-3 md:gap-10">
              {steps.map((s, i) => (
                <li key={s.title} className="landing-step relative pl-14 md:pl-0 md:pt-16">
                  <span className="landing-display absolute left-0 top-0 flex h-10 w-10 items-center justify-center rounded-full border-2 border-[#8A6A12] bg-[#EFE6D8] text-lg text-[#2B1D16]" aria-hidden="true">{i + 1}</span>
                  <h3 className="text-lg font-semibold text-[#2B1D16]">{s.title}</h3>
                  <p className="mt-2 max-w-sm leading-relaxed">{s.text}</p>
                </li>
              ))}
            </ol>

            {audience !== 'self-hosting' && (
              <div className="mt-16 grid gap-6 rounded-2xl border border-[#2B1D16]/20 bg-[#F7F2EA] p-6 md:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)] md:items-center md:p-8">
                <div>
                  <h2 className="landing-display text-2xl text-[#2B1D16] md:text-3xl">Prefer your own server?</h2>
                  <p className="mt-3 max-w-xl leading-relaxed">
                    Run WorthWise on a server you control. We set it up with you for a small one-time fee, and every
                    later upgrade is installed for you at no extra cost.
                  </p>
                </div>
                {links.contact_email && (
                  <div className="md:text-right">
                    <a href={selfHostMail()}
                      className="landing-focus inline-block rounded-md bg-[#2B1D16] px-5 py-3 font-semibold text-[#EFE6D8] hover:bg-[#3d2a20]">
                      Ask about self-hosting
                    </a>
                    <p className="mt-2 break-words text-sm text-[#5E4A3C]">{links.contact_email}</p>
                    <a href="/self-hosting/" className="landing-focus mt-1 inline-block rounded text-sm text-[#2B1D16] underline">More about self-hosting</a>
                  </div>
                )}
              </div>
            )}
          </div>
        </section>

        {passbookPage && <HomeArticles countryPath={set.path} />}

        <section className="bg-[#2B1D16] text-[#EFE6D8]">
          <div className="mx-auto max-w-6xl px-5 py-20 md:px-8">
            <div className="grid gap-10 border-t-2 border-[#C9A227]/60 pt-10 md:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)] md:items-end">
              <div>
                <h2 className="landing-display text-3xl md:text-5xl">Your books stay yours</h2>
                <p className="mt-5 max-w-xl leading-relaxed text-[#EFE6D8]/85">
                  Each family&apos;s records are kept apart in the database itself, not just hidden on screen. People you
                  invite see only the projects you give them, and full amounts stay with those you choose. Nothing is
                  sold or shared with advertisers. Sign-in runs on authYantra, our own identity service, with two-step
                  sign-in available for every account.
                </p>
              </div>
              <div className="flex flex-wrap gap-3 md:justify-end">
                <button onClick={() => void startLogin({ signup: true })} className="landing-focus-light rounded-md bg-[#C9A227] px-5 py-3 font-semibold text-[#2B1D16] hover:bg-[#d9b443]">
                  Create free account
                </button>
                <button onClick={() => void startLogin()} className="landing-focus-light rounded-md border border-[#EFE6D8]/40 px-5 py-3 font-medium text-[#EFE6D8] hover:bg-[#EFE6D8]/10">
                  Sign in
                </button>
              </div>
            </div>
          </div>
        </section>
      </main>

      <footer className="bg-[#2B1D16] text-[#EFE6D8]/70">
        <div className="mx-auto max-w-6xl px-5 md:px-8">
        <div className="flex flex-wrap items-start justify-between gap-x-8 gap-y-4 border-t border-[#EFE6D8]/10 py-8 text-sm">
          <div className="space-y-1">
            <p className="flex flex-wrap gap-x-4 gap-y-1">
              {(Object.keys(AUDIENCES) as Audience[]).filter((a) => a !== audience).map((a) => (
                <a key={a} href={publicHref(AUDIENCES[a].path)} className="landing-focus-light rounded text-[#EFE6D8] hover:underline">{AUDIENCES[a].label}</a>
              ))}
              <a href="/articles/" className="landing-focus-light rounded text-[#EFE6D8] hover:underline">Articles</a>
            </p>
            <p>WorthWise is a MarketMantra product.</p>
            <p>Sign-in and access control are provided by authYantra, MarketMantra&apos;s identity and access management service.</p>
          </div>
          <button onClick={() => void startLogin()} className="landing-focus-light rounded px-1 text-[#EFE6D8] hover:underline">Sign in</button>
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
