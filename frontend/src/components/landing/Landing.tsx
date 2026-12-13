import { useEffect } from 'react'
import { startLogin } from '@/lib/auth'
import links from './content.json'
import { FeatureGuide } from './FeatureGuide'
import { CurrencyCard } from './CurrencyCard'
import { AccessCard } from './AccessCard'
import { ServerCard } from './ServerCard'
import { AUDIENCES, type Audience } from './audiences'

const selfHostMail = () =>
  `mailto:${links.contact_email}?subject=${encodeURIComponent('WorthWise on my own server')}`

/** The public pages for people who are not signed in: the general one, or one written for an audience. */
export function Landing({ audience = 'home' }: { audience?: Audience }) {
  const page = AUDIENCES[audience]
  const selfHostFirst = page.primary === 'selfhost' && !!links.contact_email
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
      <header className="mx-auto flex max-w-6xl items-center justify-between px-5 py-5 md:px-8">
        <a href="/" className="landing-focus landing-display rounded text-xl font-bold text-[#0E3B39]">WorthWise</a>
        <nav className="flex items-center gap-2 sm:gap-4">
          <a href="#how-it-works" className="landing-focus hidden rounded-md px-3 py-2 text-sm font-medium text-[#0E3B39] hover:underline sm:inline">
            How it works
          </a>
          <button onClick={() => void startLogin()} className="landing-focus rounded-md px-3 py-2 text-sm font-medium text-[#0E3B39] hover:underline">
            Sign in
          </button>
          <button onClick={() => void startLogin({ signup: true })} className="landing-focus rounded-md bg-[#0E3B39] px-4 py-2 text-sm font-semibold text-white hover:bg-[#164f4c]">
            Create free account
          </button>
        </nav>
      </header>

      <main>
        <section className="mx-auto grid max-w-6xl items-center gap-12 px-5 pb-20 pt-8 md:grid-cols-[1.1fr_1fr] md:px-8 md:pt-16">
          <div className="max-w-xl">
            <h1 className="landing-display text-[2.6rem] font-bold leading-[1.05] text-[#0E3B39] md:text-[3.6rem]">
              {page.headline}
            </h1>
            <p className="mt-6 text-lg leading-relaxed">{page.intro}</p>
            <div className="mt-8 flex flex-wrap gap-3">
              {selfHostFirst ? (
                <>
                  <a href={selfHostMail()} className="landing-focus rounded-md bg-[#0E3B39] px-5 py-3 font-semibold text-white hover:bg-[#164f4c]">
                    Ask about self-hosting
                  </a>
                  <button onClick={() => void startLogin({ signup: true })} className="landing-focus rounded-md border border-[#0E3B39]/30 px-5 py-3 font-medium text-[#0E3B39] hover:bg-white/60">
                    Try it free first
                  </button>
                </>
              ) : (
                <>
                  <button onClick={() => void startLogin({ signup: true })} className="landing-focus rounded-md bg-[#0E3B39] px-5 py-3 font-semibold text-white hover:bg-[#164f4c]">
                    Create free account
                  </button>
                  <button onClick={() => void startLogin()} className="landing-focus rounded-md border border-[#0E3B39]/30 px-5 py-3 font-medium text-[#0E3B39] hover:bg-white/60">
                    Sign in
                  </button>
                </>
              )}
            </div>
            <p className="mt-5 text-sm text-[#5b6763]">
              {selfHostFirst ? `Or write to ${links.contact_email}. ` : ''}Free for ever, every feature. No ads, and your data is never sold.
            </p>
          </div>

          {page.visual === 'access' ? <AccessCard /> : page.visual === 'server' ? <ServerCard /> : <CurrencyCard />}
        </section>

        {page.highlights && (
          <section className="bg-white">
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

        <section className={page.highlights ? '' : 'bg-white'}>
          <div className="mx-auto max-w-6xl px-5 py-20 md:px-8">
            <h2 className="landing-display max-w-2xl text-3xl font-bold text-[#0E3B39] md:text-4xl">{page.highlights ? 'Everything else that is included' : 'What you can do with it'}</h2>
            <div className="mt-12 grid gap-x-12 gap-y-10 md:grid-cols-2">
              {FEATURES.map((f) => (
                <div key={f.title} className="max-w-prose border-l-2 border-[#B07D22] pl-5">
                  <h3 className="text-lg font-semibold text-[#0E3B39]">{f.title}</h3>
                  <p className="mt-2 leading-relaxed">{f.text}</p>
                  <p className="mt-3 text-sm text-[#5b6763]">{f.detail}</p>
                </div>
              ))}
            </div>
            <p className="mt-12 max-w-3xl leading-relaxed text-[#5b6763]">
              Also included: receipts attached to entries, vaults for account numbers and documents, a log of who
              changed what, a full export of your data whenever you want it, dark mode, and a layout that works on
              your phone.
            </p>
          </div>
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

const FEATURES = [
  {
    title: 'Track every account',
    text: 'Record income, spending and transfers in any currency. Salaries and bills repeat on schedule, bank statements import in a few clicks, and you can tick entries off against your statement.',
    detail: 'Cash, bank accounts, cards, wallets, loans and investments, in as many currencies as you hold.',
  },
  {
    title: 'Plan ahead',
    text: 'Budgets by category or by envelope, savings goals tied to the account that holds the money, and loans with every instalment worked out for you.',
    detail: 'Bills coming up are on one calendar, so nothing is a surprise.',
  },
  {
    title: 'See where you stand',
    text: 'Income and expenses, balance sheet, cash flow and net worth, for one project or all of them together, in whichever currency you pick.',
    detail: 'Investments show what they cost, what they are worth and what you gained.',
  },
  {
    title: 'Share it safely',
    text: 'Invite family, staff or an accountant. Decide who enters entries, who only looks, and who sees full amounts, project by project.',
    detail: 'An auditor can post adjusting entries without touching cash or bank accounts.',
  },
]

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
