/** The public pages: the general one at / and one per audience, each with its own message. */
export type Audience = 'home' | 'families' | 'business' | 'self-hosting'

export interface AudiencePage {
  path: string
  /** Shown in footer links between the pages. */
  label: string
  title: string
  description: string
  headline: string
  intro: string
  visual: 'currency' | 'access' | 'server'
  /** The main button: create an account, or (self-hosting) write to us. */
  primary: 'signup' | 'selfhost'
  highlightsTitle?: string
  highlights?: { title: string; text: string }[]
  steps?: { title: string; text: string }[]
}

export const AUDIENCES: Record<Audience, AudiencePage> = {
  home: {
    path: '/',
    label: 'WorthWise',
    title: 'WorthWise: household and family-business books in every currency',
    description: 'Track accounts in different countries and currencies, share them with family or staff with the right access, and see it all add up in the currency you choose. Free for ever.',
    headline: 'All your money, in every currency, adding up.',
    intro: 'WorthWise keeps the books for your household or family business: accounts in different countries, shared with the people who need them, and reports that add it all up in the currency you think in.',
    visual: 'currency',
    primary: 'signup',
  },
  families: {
    path: '/families',
    label: 'For families',
    title: 'WorthWise for families with money in more than one country',
    description: 'Savings at home, a salary abroad, a flat or a loan somewhere else: see it all in one currency and share it with family safely. Free for ever.',
    headline: 'Your family’s money, wherever it is, in one picture.',
    intro: 'Savings at home, a salary abroad, a flat or a loan somewhere else. WorthWise shows it all in the currency you think in, and lets the people you trust help keep it up to date.',
    visual: 'currency',
    primary: 'signup',
    highlightsTitle: 'Made for families spread across countries',
    highlights: [
      { title: 'Every currency adds up', text: 'Each account keeps its own currency; your net worth shows in whichever one you pick.' },
      { title: 'A project for each country', text: 'Keep the money at home, abroad and in property apart, or see it all together.' },
      { title: 'Share with the family', text: 'A brother abroad can enter his own spending; parents can look without changing anything.' },
      { title: 'Loans and property included', text: 'Home loans with every instalment worked out, and the flat counted in what you own.' },
      { title: 'Bills and salaries on time', text: 'Repeating entries and a bills calendar for every country you pay in.' },
      { title: 'Important details kept safe', text: 'Account numbers and documents in a vault only the right people can open.' },
    ],
  },
  business: {
    path: '/business',
    label: 'For family businesses',
    title: 'WorthWise for family businesses: shared books with the right access',
    description: 'Keep each business, branch or property as a project. Invite partners, staff and your accountant and decide who enters, who views and who sees full amounts. Free for ever.',
    headline: 'Proper books for a family business, shared with the right people.',
    intro: 'Keep each business, branch or property as its own project. Invite partners, staff and your accountant, and decide who enters entries, who only looks, and who sees full amounts.',
    visual: 'access',
    primary: 'signup',
    highlightsTitle: 'What a family business gets',
    highlights: [
      { title: 'Roles that fit how you work', text: 'Owner, admin, editor, member, viewer and auditor, or roles you define yourself.' },
      { title: 'Access per project', text: 'The shop manager enters sales for the shop and cannot see the warehouse.' },
      { title: 'An accountant who cannot touch cash', text: 'Auditors post adjusting entries; anything on a cash or bank account is refused.' },
      { title: 'Reports per project or combined', text: 'Income and expenses, balance sheet and cash flow, by month or quarter.' },
      { title: 'Statements in, reconciled', text: 'Import bank statement files and tick entries off against the bank balance.' },
      { title: 'A record of every change', text: 'Activity shows who entered, corrected or voided what, and when.' },
    ],
  },
  'self-hosting': {
    path: '/self-hosting',
    label: 'On your own server',
    title: 'Run WorthWise on your own server, with upgrades included',
    description: 'For firms and families whose data must stay in-house: WorthWise set up on your server for a small one-time fee, with every later upgrade installed at no extra cost.',
    headline: 'WorthWise on your own server, kept up to date for you.',
    intro: 'For firms and families whose records must stay in-house. We set WorthWise up on your server with you for a small one-time fee, and install every later upgrade at no extra cost.',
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
      { title: 'We set it up together', text: 'We agree the server and install WorthWise and its sign-in with you, for a small one-time fee.' },
      { title: 'Upgrades arrive for you', text: 'Each new version is installed for you, at no extra cost.' },
    ],
  },
}

/** Which public page a path shows; anything unknown is the general page. */
export function audienceFromPath(pathname: string): Audience {
  const path = pathname.replace(/\/+$/, '') || '/'
  const found = (Object.keys(AUDIENCES) as Audience[]).find((a) => AUDIENCES[a].path === path)
  return found ?? 'home'
}
