/** The pieces every guide page is drawn with, in English or Hindi. The words that change with the language
 * (buttons, note, footer) come from a GuideUi, handed down by Shell so the pieces don't each need it. */
import { createContext, useContext, type ReactNode } from 'react'
import { Logo } from '@/components/brand/Logo'
import { Breadcrumb } from '@/articles/ArticlePages'
import { LegalLinks } from '@/legal/LegalLinks'
import type { GuideItem } from './types'

export interface GuideLink {
  href: string
  label: string
  lang?: string
  hrefLang?: string
}

export interface GuideUi {
  home: { href: string; label: string }
  navLabel: string
  /** The same page in the other language. */
  other?: GuideLink
  signin: GuideLink
  signup: GuideLink & { short: string }
  faqButton: string
  /** Under the hero's buttons. */
  note?: string
  /** Visible trail: every step but the last is a link; the last is this page. */
  crumbs?: [string, string][]
  footer: GuideLink[][]
  footerNote?: string
}

const UiContext = createContext<GuideUi | null>(null)
const useUi = (): GuideUi => {
  const ui = useContext(UiContext)
  if (!ui) throw new Error('guide pieces must be inside Shell')
  return ui
}

const FooterLink = ({ l }: { l: GuideLink }) => (
  <a href={l.href} lang={l.lang} hrefLang={l.hrefLang} className="landing-focus-light rounded text-[#F4FBF6] hover:underline">{l.label}</a>
)

export function Shell({ ui, children }: { ui: GuideUi; children: ReactNode }) {
  return (
    <UiContext.Provider value={ui}>
      <div className="landing flex min-h-screen flex-col bg-[#F4FBF6] text-[#1A1A1A]">
        <header className="border-b-2 border-[#1A1A1A] bg-white text-[#1A1A1A]">
          <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-5 py-4 md:px-8">
            <a href={ui.home.href} className="landing-focus rounded" aria-label={ui.home.label}><Logo size="sm" className="max-[399px]:[&>span:last-child]:sr-only" /></a>
            <nav className="flex items-center gap-2 text-sm" aria-label={ui.navLabel}>
              {ui.other && (
                <a href={ui.other.href} hrefLang={ui.other.hrefLang} lang={ui.other.lang} className="landing-focus rounded-full px-2 py-2 text-[#1A1A1A]/75 hover:text-[#1A1A1A]">{ui.other.label}</a>
              )}
              <a href={ui.signin.href} className="landing-focus whitespace-nowrap rounded-full px-2 py-2 font-medium hover:underline">{ui.signin.label}</a>
              <a href={ui.signup.href} className="landing-focus whitespace-nowrap rounded-full bg-[#0E8250] px-3 py-2 font-semibold text-white hover:bg-[#0B6E43]">{ui.signup.short}</a>
            </nav>
          </div>
        </header>
        <main className="flex-1">{children}</main>
        <footer className="bg-[#1A1A1A] text-sm text-[#F4FBF6]/70">
          <div className="mx-auto max-w-6xl space-y-2 px-5 py-8 md:px-8">
            {ui.footer.map((group, i) => (
              <p key={i} className="flex flex-wrap gap-x-4 gap-y-1">{group.map((l) => <FooterLink key={l.href} l={l} />)}</p>
            ))}
            {ui.footerNote && <p>{ui.footerNote}</p>}
            <div lang="en"><LegalLinks /></div>
          </div>
        </footer>
      </div>
    </UiContext.Provider>
  )
}

export const H2 = ({ children }: { children: ReactNode }) => (
  <h2 className="landing-display max-w-2xl text-3xl text-[#1A1A1A] md:text-[2.6rem] md:leading-tight">{children}</h2>
)

export const Button = ({ href, children, light }: { href: string; children: ReactNode; light?: boolean }) => (
  <a href={href} className={`landing-focus inline-block rounded-full px-6 py-3 font-semibold ${light ? 'bg-[#FFB627] text-[#1A1A1A] hover:bg-[#FFC54D]' : 'bg-[#0E8250] text-white hover:bg-[#0B6E43]'}`}>{children}</a>
)

export function Hero({ heading, intro, children }: { heading: string; intro: string; children?: ReactNode }) {
  const ui = useUi()
  return (
    <section>
      <div className="mx-auto grid max-w-6xl gap-10 px-5 py-14 md:px-8 md:py-20 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)] lg:items-center lg:gap-16">
        <div>
          {ui.crumbs && <Breadcrumb trail={ui.crumbs} />}
          <h1 className="landing-display max-w-xl text-[2.4rem] leading-[1.15] sm:text-5xl">{heading}</h1>
          <p className="mt-6 max-w-lg text-lg leading-relaxed text-[#4A5550]">{intro}</p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Button href={ui.signup.href}>{ui.signup.label}</Button>
            <a href="#faq" className="landing-focus rounded-full border-2 border-[#1A1A1A] bg-white px-6 py-3 font-semibold hover:bg-[#1A1A1A]/5">{ui.faqButton}</a>
          </div>
          {ui.note && <p className="mt-5 max-w-lg text-sm text-[#4A5550]">{ui.note}</p>}
        </div>
        {children}
      </div>
    </section>
  )
}

export const Book = ({ caption, rows, total, stamp }: { caption: string; rows: [string, string][]; total: [string, string]; stamp: string }) => (
  <figure className="landing-book px-6 py-6 text-[#1A1A1A] sm:px-8">
    <figcaption className="text-sm text-[#4A5550]">{caption}</figcaption>
    <ul className="mt-2">
      {rows.map(([label, amount]) => (
        <li key={label} className="landing-book-row flex justify-between gap-4 py-3 text-lg"><span>{label}</span><b className="tabular-nums font-semibold">{amount}</b></li>
      ))}
    </ul>
    <p className="landing-display mt-4 flex justify-between gap-4 border-t-2 border-[#1A1A1A] pt-4 text-xl"><span>{total[0]}</span><span className="tabular-nums">{total[1]}</span></p>
    <span className="landing-stamp mt-5">{stamp}</span>
  </figure>
)

export const List = ({ items, cols = 2 }: { items: GuideItem[]; cols?: 2 | 3 }) => (
  <ul className={`mt-10 grid gap-x-10 border-b border-[#1A1A1A]/15 sm:grid-cols-2 ${cols === 3 ? 'lg:grid-cols-3' : ''}`}>
    {items.map((it) => (
      <li key={it.title} className="border-t border-[#1A1A1A]/15 py-5">
        <h3 className="text-lg font-semibold text-[#1A1A1A]">{it.title}</h3>
        <p className="mt-1.5 max-w-prose leading-relaxed">{it.text}</p>
      </li>
    ))}
  </ul>
)

export const Steps = ({ steps }: { steps: GuideItem[] }) => (
  <ol className={`landing-steps mt-10 grid gap-8 md:gap-6 ${steps.length >= 5 ? 'md:grid-cols-5' : steps.length === 4 ? 'md:grid-cols-4' : 'md:grid-cols-3'}`}>
    {steps.map((s, i) => (
      <li key={s.title} className="landing-step relative pl-14 md:pl-0 md:pt-16">
        <span className="landing-display absolute left-0 top-0 flex h-10 w-10 items-center justify-center rounded-full border-2 border-[#1A1A1A] bg-[#FFB627] text-lg text-[#1A1A1A]" aria-hidden="true">{i + 1}</span>
        <h3 className="text-lg font-semibold text-[#1A1A1A]">{s.title}</h3>
        <p className="mt-2 leading-relaxed">{s.text}</p>
      </li>
    ))}
  </ol>
)

export const Section = ({ heading, children, white }: { heading: string; children: ReactNode; white?: boolean }) => (
  <section className={white ? 'bg-[#FFFFFF]' : ''}>
    <div className="mx-auto max-w-6xl px-5 py-16 md:px-8 md:py-20"><H2>{heading}</H2>{children}</div>
  </section>
)

export function Closing({ line }: { line: string }) {
  const ui = useUi()
  return (
    <section className="bg-[#1A1A1A] text-[#F4FBF6]">
      <div className="mx-auto grid max-w-6xl gap-8 border-t-2 border-[#FFB627] px-5 py-16 md:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)] md:items-end md:px-8">
        <p className="landing-display text-3xl md:text-4xl">{line}</p>
        <div className="flex flex-wrap gap-3 md:justify-end">
          <Button href={ui.signup.href} light>{ui.signup.label}</Button>
          <a href={ui.signin.href} className="landing-focus-light rounded-full border-2 border-[#F4FBF6]/60 px-6 py-3 font-semibold text-[#F4FBF6] hover:bg-[#F4FBF6]/10">{ui.signin.label}</a>
        </div>
      </div>
    </section>
  )
}
