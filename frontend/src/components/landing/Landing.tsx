import { useEffect } from 'react'
import { startLogin } from '@/lib/auth'
import links from './content.json'
import { FeatureGuide } from './FeatureGuide'
import { Hero, slideFor, type Slide } from './Hero'
import { QuickPick } from './QuickPick'
import { AUDIENCES, type Audience } from './audiences'

/** The general page turns over four messages; each audience page keeps its own. */
const HOME_SLIDES: Slide[] = [
  { headline: 'All your money, in every currency, adding up.', intro: 'Savings at home, a salary abroad, a flat somewhere else: WorthWise keeps the books and shows the total in the currency you think in.', visual: 'currency', primary: 'signup', more: { label: 'For families', href: '/families' } },
  { headline: 'Proper books for a family business.', intro: 'Projects for each business or branch, and the right access for partners, staff and your accountant.', visual: 'access', primary: 'signup', more: { label: 'For family businesses', href: '/business' } },
  { headline: 'Three zeros. Free for ever.', intro: 'Nothing to pay, no adverts, and your data is never sold. If WorthWise earns its place, pay what you think it is worth.', visual: 'zero', primary: 'signup' },
  { headline: 'Your own server, kept up to date.', intro: 'WorthWise set up on your server for a small one-time fee, with every later upgrade installed at no extra cost.', visual: 'server', primary: 'selfhost', more: { label: 'About self-hosting', href: '/self-hosting' } },
]

const selfHostMail = () =>
  `mailto:${links.contact_email}?subject=${encodeURIComponent('WorthWise on my own server')}`

/** The public pages for people who are not signed in: the general one, or one written for an audience. */
export function Landing({ audience = 'home' }: { audience?: Audience }) {
  const page = AUDIENCES[audience]
  const steps = page.steps ?? STEPS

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
    <div className="landing min-h-screen bg-[#EEF4F0] text-[#28322F]">
      <header className="bg-[#0E3B39] text-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-5 py-4 md:px-8">
          <a href="/" className="landing-focus-light landing-display flex items-center gap-2 rounded text-xl font-bold">
            <img src="/favicon.svg" alt="" className="h-7 w-7" />WorthWise
          </a>
          <nav className="flex items-center gap-1 sm:gap-2">
            {(['families', 'business', 'self-hosting'] as Audience[]).map((a) => (
              <a key={a} href={AUDIENCES[a].path}
                className={`landing-focus-light hidden rounded-md px-3 py-2 text-sm lg:inline ${audience === a ? 'bg-white/15 text-white' : 'text-white/80 hover:text-white'}`}>
                {AUDIENCES[a].label}
              </a>
            ))}
            <a href="#how-it-works" className="landing-focus-light hidden rounded-md px-3 py-2 text-sm text-white/80 hover:text-white md:inline">How it works</a>
            <button onClick={() => void startLogin()} className="landing-focus-light rounded-md px-3 py-2 text-sm font-medium text-white hover:underline">Sign in</button>
            <button onClick={() => void startLogin({ signup: true })} className="landing-focus-light rounded-md bg-[#E8C47C] px-4 py-2 text-sm font-semibold text-[#0E3B39] hover:bg-[#f0d293]">
              Create free account
            </button>
          </nav>
        </div>
      </header>

      <main>
        <Hero slides={audience === 'home' ? HOME_SLIDES : [slideFor(page)]} />
        <QuickPick />

        {page.highlights && (
          <section>
            <div className="mx-auto max-w-6xl px-5 py-20 md:px-8">
              <h2 className="landing-display max-w-2xl text-3xl font-bold text-[#0E3B39] md:text-4xl">{page.highlightsTitle}</h2>
              <div className="mt-10 grid gap-x-10 gap-y-8 sm:grid-cols-2 lg:grid-cols-3">
                {page.highlights.map((h) => (
                  <div key={h.title} className="max-w-sm">
                    <h3 className="text-lg font-semibold text-[#0E3B39]">{h.title}</h3>
                    <p className="mt-2 leading-relaxed">{h.text}</p>
                  </div>
                ))}
              </div>
            </div>
          </section>
        )}

        <section className="mx-auto max-w-6xl px-5 pt-16 md:px-8">
          <p className="max-w-3xl leading-relaxed text-[#5b6763]">
            Also included: receipts attached to entries, vaults for account numbers and documents, a log of who
            changed what, nominee access for emergencies, a full export of your data whenever you want it, dark mode,
            and a layout that works on your phone.
          </p>
        </section>

        <FeatureGuide />

        <section className="bg-white">
          <div className="mx-auto max-w-6xl px-5 py-20 md:px-8">
          <h2 className="landing-display max-w-2xl text-3xl font-bold text-[#0E3B39] md:text-4xl">Free, and staying that way</h2>
          <div className="mt-10 grid gap-10 md:grid-cols-3">
            {PROMISES.map((pr) => (
              <div key={pr.title} className="max-w-sm">
                <h3 className="text-lg font-semibold text-[#0E3B39]">{pr.title}</h3>
                <p className="mt-2 leading-relaxed">{pr.text}</p>
              </div>
            ))}
          </div>
          {links.contribute_url && (
            <div className="mt-8 flex flex-wrap items-center gap-4">
              <a href={links.contribute_url} {...(links.contribute_url.startsWith('mailto:') ? {} : { target: '_blank', rel: 'noreferrer' })}
                className="landing-focus inline-block rounded-md border border-[#B07D22] px-5 py-3 font-medium text-[#7a5614] hover:bg-[#B07D22]/10">
                Contribute to WorthWise
              </a>
              {links.contribute_url.startsWith('mailto:') && (
                <span className="text-sm text-[#5b6763]">or write to {links.contribute_url.slice(7).split('?')[0]}</span>
              )}
            </div>
          )}
          </div>
        </section>

        {audience !== 'self-hosting' && (<section>
          <div className="mx-auto grid max-w-6xl gap-8 px-5 py-16 md:grid-cols-[1.4fr_1fr] md:items-center md:px-8">
            <div>
              <h2 className="landing-display text-3xl font-bold text-[#0E3B39] md:text-4xl">Prefer your own server?</h2>
              <p className="mt-4 max-w-xl leading-relaxed">
                Run WorthWise on a server you control. We set it up with you for a small one-time fee, and every
                later upgrade is installed for you at no extra cost.
              </p>
            </div>
            {links.contact_email && (
              <div className="md:text-right">
                <a href={selfHostMail()}
                  className="landing-focus inline-block rounded-md bg-[#0E3B39] px-5 py-3 font-semibold text-white hover:bg-[#164f4c]">
                  Ask about self-hosting
                </a>
                <p className="mt-2 text-sm text-[#5b6763]">{links.contact_email}</p>
                <a href="/self-hosting" className="landing-focus mt-1 inline-block rounded text-sm text-[#0E3B39] underline">More about self-hosting</a>
              </div>
            )}
          </div>
        </section>)}

        <section className="bg-white">
          <div className="mx-auto max-w-6xl px-5 py-20 md:px-8">
          <h2 className="landing-display text-3xl font-bold text-[#0E3B39] md:text-4xl">{page.steps ? 'How self-hosting works' : 'Getting started takes three steps'}</h2>
          <ol className="mt-10 grid gap-8 md:grid-cols-3">
            {steps.map((s, i) => (
              <li key={s.title} className="max-w-sm">
                <span className="landing-display text-5xl font-bold text-[#0E3B39]/20" aria-hidden="true">{i + 1}</span>
                <h3 className="mt-2 text-lg font-semibold text-[#0E3B39]">{s.title}</h3>
                <p className="mt-2 leading-relaxed">{s.text}</p>
              </li>
            ))}
          </ol>
          </div>
        </section>

        <section className="bg-[#0E3B39] text-white">
          <div className="mx-auto grid max-w-6xl gap-10 px-5 py-16 md:grid-cols-[1.4fr_1fr] md:items-center md:px-8">
            <div>
              <h2 className="landing-display text-3xl font-bold md:text-4xl">Your books stay yours</h2>
              <p className="mt-4 max-w-xl leading-relaxed text-white/85">
                Each family&apos;s records are kept apart in the database itself, not just hidden on screen. People you
                invite see only the projects you give them, and full amounts stay with those you choose. Nothing is
                sold or shared with advertisers. Sign-in runs on authYantra, our own identity service, with two-step
                sign-in available for every account.
              </p>
            </div>
            <div className="flex flex-wrap gap-3 md:justify-end">
              <button onClick={() => void startLogin({ signup: true })} className="landing-focus-light rounded-md bg-[#E8C47C] px-5 py-3 font-semibold text-[#0E3B39] hover:bg-[#f0d293]">
                Create free account
              </button>
              <button onClick={() => void startLogin()} className="landing-focus-light rounded-md border border-white/40 px-5 py-3 font-medium text-white hover:bg-white/10">
                Sign in
              </button>
            </div>
          </div>
        </section>
      </main>

      <footer className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-5 py-8 text-sm text-[#5b6763] md:px-8">
        <div className="space-y-1">
          <p className="flex flex-wrap gap-x-4 gap-y-1">
            {(Object.keys(AUDIENCES) as Audience[]).filter((a) => a !== audience).map((a) => (
              <a key={a} href={AUDIENCES[a].path} className="landing-focus rounded text-[#0E3B39] hover:underline">{AUDIENCES[a].label}</a>
            ))}
          </p>
          <p>WorthWise is made by MarketMantra.</p>
          <p>Sign-in and access control are provided by authYantra, MarketMantra&apos;s identity and access management service.</p>
        </div>
        <button onClick={() => void startLogin()} className="landing-focus rounded px-1 hover:underline">Sign in</button>
      </footer>
    </div>
  )
}

const PROMISES = [
  {
    title: 'Free for ever',
    text: 'Every feature, for every account, with no paid tier waiting later. Invite as many family members or staff as you need.',
  },
  {
    title: 'Your data is never sold',
    text: 'No ads and no selling or sharing your records with third parties. Export everything whenever you want and take it with you.',
  },
  {
    title: 'Pay what you think it is worth',
    text: 'Once WorthWise has earned its place, contribute whatever you like, whenever you like. Every contribution goes into making it better.',
  },
]

const STEPS = [
  { title: 'Create your free account', text: 'Use your email and a password you choose. No card needed.' },
  { title: 'Set up your first project', text: 'Pick your main currency and name a project: your home, a business, or the money you keep in another country.' },
  { title: 'Invite the people involved', text: 'Send an invitation by email and choose what each person can do before they arrive.' },
]
