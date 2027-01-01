import type { Country } from './countries'

/** The public pages: the general one at /, one per country (the same page with its country fixed),
 * and the family-business, nominee and self-hosting pages, each with its own message. */
export type Audience = 'home' | 'ghana' | 'nigeria' | 'india' | 'family-business' | 'nominee' | 'self-hosting' | 'features'

export interface AudiencePage {
  path: string
  /** Shown in the header and footer links between the pages. */
  label: string
  title: string
  description: string
  /** Pages with their own opening (Hero): the passbook pages and the nominee page draw their own. */
  headline?: string
  intro?: string
  visual?: 'access' | 'server'
  /** The main button: create an account, or (self-hosting) write to us. */
  primary: 'signup' | 'selfhost'
  highlightsTitle?: string
  highlights?: { title: string; text: string }[]
  steps?: { title: string; text: string }[]
}

// search results cut a description off at about 160 characters
const COUNTRY_DESCRIPTION = (where: string, what: string, currencies: string) =>
  `Track ${what} and net worth in ${currencies}. Share the house fund, keep private money private. Free, for families in ${where}.`

export const AUDIENCES: Record<Audience, AudiencePage> = {
  home: {
    path: '/',
    label: 'CountPanda',
    title: 'CountPanda: free multi-currency family budget and net worth tracker',
    description: 'Savings at home, a salary abroad, land back home: one clear total. Share with family, keep private money private, name a nominee. Free for ever.',
    primary: 'signup',
  },
  ghana: {
    path: '/ghana',
    label: 'Ghana',
    title: 'Family budget and net worth app for Ghana: GH₵, £, $ | CountPanda',
    description: COUNTRY_DESCRIPTION('Ghana and abroad', 'family spending, budgets', 'GH₵, £ and $'),
    primary: 'signup',
  },
  nigeria: {
    path: '/nigeria',
    label: 'Nigeria',
    title: 'Family budget and net worth app for Nigeria: ₦, £, $ | CountPanda',
    description: COUNTRY_DESCRIPTION('Nigeria and abroad', 'family spending, budgets', '₦, £ and $'),
    primary: 'signup',
  },
  india: {
    path: '/india',
    label: 'India',
    title: 'Free family budget and expense tracker, India | CountPanda',
    description: "Keep your family's spending, EMIs, FDs and savings in one place. Share with family, keep private money private. Free, no ads, no bank login.",
    primary: 'signup',
  },
  nominee: {
    path: '/nominee',
    label: 'Nominee access',
    title: 'Let your family know where the money is: nominees | CountPanda',
    description: 'Name a nominee who can see your books, read only, if something happens to you. You choose the waiting period and can refuse. It is not a will.',
    primary: 'signup',
  },
  'family-business': {
    path: '/family-business',
    label: 'Family business',
    title: 'Free family business bookkeeping, with access per person | CountPanda',
    description: 'Keep each business or branch as a project. Invite partners, staff and your accountant, and decide who enters and who sees full amounts. Free for ever.',
    headline: 'Proper books for a family business, shared with the right people.',
    intro: 'Keep each business, branch or property as its own project. Invite partners, staff and your accountant, and decide who enters entries, who only looks, and who sees full amounts.',
    visual: 'access',
    primary: 'signup',
    highlightsTitle: 'What a family business gets',
    highlights: [
      { title: 'Roles that fit how you work', text: 'Owner, admin, editor, member, viewer and auditor, or roles you define yourself.' },
      { title: 'Access per project', text: 'The shop manager enters sales for the shop and cannot see the warehouse.' },
      { title: 'An accountant who cannot touch cash', text: 'Your accountant sees the reports and posts adjusting journals; anything on a cash or bank account is refused.' },
      { title: 'Reports per project or combined', text: 'Income and expenses, balance sheet and cash flow, by month or quarter.' },
      { title: 'Statements in, reconciled', text: 'Import bank statement files and tick entries off against the bank balance.' },
      { title: 'A record of every change', text: 'Activity shows who entered, corrected or voided what, and when.' },
    ],
  },
  features: {
    path: '/features',
    label: 'All features',
    title: 'All CountPanda features, built and planned | CountPanda',
    description: 'Every CountPanda feature on one page: budgets, accounts in any currency, loans, deposits, money lent, statement import, sharing and nominee access.',
    primary: 'signup',
  },
  'self-hosting': {
    path: '/self-hosting',
    label: 'On your own server',
    title: 'Self-hosted family and business accounting | CountPanda',
    description: 'For data that must stay in-house: CountPanda set up on your own server for a small one-time fee, with every later upgrade installed at no extra cost.',
    headline: 'CountPanda on your own server, kept up to date for you.',
    intro: 'Run CountPanda yourself: your records stay on your server, not ours. We set it up with you for a small one-time fee, and install every later upgrade at no extra cost.',
    visual: 'server',
    primary: 'selfhost',
    highlightsTitle: 'Why run it yourself',
    highlights: [
      { title: 'Your data stays with you', text: 'The database lives on your machine or in your own cloud account.' },
      { title: 'Nothing held back', text: 'Every feature of the hosted version, with no paid tier.' },
      { title: 'Upgrades without the work', text: 'New versions are installed for you as they come, at no extra cost.' },
      { title: 'Try it before you decide', text: 'Use the free hosted version with your team first, and move when you are ready.' },
    ],
    steps: [
      { title: 'Write to us', text: 'Tell us about your team and where you want it to run.' },
      { title: 'We set it up together', text: 'We agree the server and install CountPanda and its sign-in with you, for a small one-time fee.' },
      { title: 'Upgrades arrive for you', text: 'Each new version is installed for you, at no extra cost.' },
    ],
  },
}

/** The address the server gives a public page: each is a folder with its own ready-made file, so it ends in a slash. */
export const publicHref = (path: string): string => (path === '/' ? '/' : `${path}/`)

/** The old audience pages and where they live now. */
const MOVED: Record<string, Audience> = { '/families': 'ghana', '/business': 'family-business' }

/** Which public page a path shows. Old addresses redirect, and keep their own sign-up source so earlier
 * links still count; anything unknown is the general page. */
export function resolvePublicPath(pathname: string): { audience: Audience; redirectTo?: string; source: string } {
  const path = pathname.replace(/\/+$/, '') || '/'
  const moved = MOVED[path]
  if (moved) return { audience: moved, redirectTo: publicHref(AUDIENCES[moved].path), source: `page${path.replace('/', '-')}` }
  const found = (Object.keys(AUDIENCES) as Audience[]).find((a) => AUDIENCES[a].path === path)
  if (!found || found === 'home') return { audience: 'home', source: 'home' }
  return { audience: found, source: `page-${found}` }
}

const COUNTRY_PAGES: Partial<Record<Audience, Country>> = { ghana: 'gh', nigeria: 'ng', india: 'in' }

/** The country a page fixes, or null where the visitor's own choice applies. */
export function countryFor(audience: Audience): Country | null {
  return COUNTRY_PAGES[audience] ?? null
}
