import { useEffect, useRef, useState, type KeyboardEvent } from 'react'

interface Guide {
  id: string
  title: string
  what: string
  steps: string[]
  tip: string
}

/** One feature at a time: what it does, how you use it, and one useful detail. */
export function FeatureGuide() {
  const [active, setActive] = useState(GUIDES[0].id)
  const tabs = useRef<(HTMLButtonElement | null)[]>([])
  const current = GUIDES.find((g) => g.id === active) ?? GUIDES[0]
  // on a phone the list scrolls sideways: keep the chosen feature in sight
  // a card's "How it works" opens its feature here
  useEffect(() => {
    const pick = (e: Event) => {
      const id = (e as CustomEvent<string>).detail
      if (GUIDES.some((g) => g.id === id)) setActive(id)
    }
    window.addEventListener('ww-guide', pick)
    return () => window.removeEventListener('ww-guide', pick)
  }, [])
  const shown = useRef(active)
  useEffect(() => {
    if (shown.current === active) return // not on page load, only when the choice changes
    shown.current = active
    const i = GUIDES.findIndex((g) => g.id === active)
    tabs.current[i]?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' })
  }, [active])

  // arrow keys move between features, as in any tab list
  const onKey = (e: KeyboardEvent, i: number) => {
    const step = e.key === 'ArrowDown' || e.key === 'ArrowRight' ? 1 : e.key === 'ArrowUp' || e.key === 'ArrowLeft' ? -1 : 0
    if (!step && e.key !== 'Home' && e.key !== 'End') return
    e.preventDefault()
    const next = e.key === 'Home' ? 0 : e.key === 'End' ? GUIDES.length - 1 : (i + step + GUIDES.length) % GUIDES.length
    setActive(GUIDES[next].id)
    tabs.current[next]?.focus()
  }

  return (
    <section id="how-it-works" className="mx-auto max-w-6xl px-5 py-20 md:px-8">
      <h2 className="landing-display max-w-2xl text-3xl font-bold text-[#0E3B39] md:text-4xl">How each feature works</h2>
      <p className="mt-3 max-w-2xl leading-relaxed text-[#5b6763]">Pick a feature to see what it does and how you would use it.</p>
      <div className="mt-10 grid gap-6 md:grid-cols-[minmax(0,17rem)_minmax(0,1fr)]">
        <div role="tablist" aria-label="Features" aria-orientation="vertical"
          className="flex gap-2 overflow-x-auto pb-2 md:flex-col md:overflow-visible md:pb-0">
          {GUIDES.map((g, i) => (
            <button
              key={g.id}
              ref={(el) => { tabs.current[i] = el }}
              role="tab"
              id={`tab-${g.id}`}
              aria-selected={active === g.id}
              aria-controls={`panel-${g.id}`}
              tabIndex={active === g.id ? 0 : -1}
              onClick={() => setActive(g.id)}
              onKeyDown={(e) => onKey(e, i)}
              className={`landing-focus shrink-0 rounded-lg px-3 py-2 text-left text-sm font-medium md:shrink ${active === g.id ? 'bg-[#0E3B39] text-white' : 'text-[#0E3B39] hover:bg-white'}`}
            >
              {g.title}
            </button>
          ))}
        </div>
        <div role="tabpanel" id={`panel-${current.id}`} aria-labelledby={`tab-${current.id}`}
          className="rounded-2xl bg-white p-6 md:p-8">
          <h3 className="landing-display text-2xl font-bold text-[#0E3B39]">{current.title}</h3>
          <p className="mt-3 max-w-prose text-lg leading-relaxed">{current.what}</p>
          <h4 className="mt-6 text-sm font-semibold text-[#0E3B39]">How you use it</h4>
          <ol className="mt-2 max-w-prose list-decimal space-y-2 pl-5 leading-relaxed">
            {current.steps.map((s) => <li key={s}>{s}</li>)}
          </ol>
          <p className="mt-6 max-w-prose border-l-2 border-[#B07D22] pl-4 text-sm leading-relaxed text-[#5b6763]">{current.tip}</p>
        </div>
      </div>
    </section>
  )
}

const GUIDES: Guide[] = [
  {
    id: 'currencies',
    title: 'Currencies and rates',
    what: 'Every account keeps its own currency. Reports and net worth convert everything into the currency you choose, using the exchange rates you record.',
    steps: [
      'Pick your main currency when you set up.',
      'Give each bank account, card or loan its own currency.',
      'Add the exchange rates you use; reports convert with the rate in force on each date.',
      'Switch the currency on any report to see the same books from another country.',
    ],
    tip: 'Entries keep the amount you actually paid, so changing a rate later never alters what happened.',
  },
  {
    id: 'projects',
    title: 'Projects',
    what: 'Split your books into projects: your home, a business, or the money you keep in another country. Look at one project or all of them together.',
    steps: [
      'Create a project and choose its currency.',
      'Pick the project when you enter a transaction; the last one you used is remembered.',
      'Use the project selector on reports to see one, several or all.',
    ],
    tip: 'People you invite can be given access to some projects and not others.',
  },
  {
    id: 'entries',
    title: 'Entering transactions',
    what: 'Record money coming in, going out and moving between your own accounts. Each entry balances, so your totals always add up.',
    steps: [
      'Choose the date, project and the accounts the money moves between.',
      'Use Transfer to move money between two of your own accounts.',
      'Attach a photo of the receipt if you have one.',
      'Made a mistake? Correct or void the entry; the history keeps both.',
    ],
    tip: 'Keyboard friendly: Enter moves to the next field and Ctrl+Enter saves.',
  },
  {
    id: 'recurring',
    title: 'Repeating entries',
    what: 'Salaries, rent, subscriptions and bills that come round every month are entered for you on the day they are due.',
    steps: [
      'Create a repeating entry with its amount, accounts and how often it happens.',
      'Choose whether it is posted straight away or saved as a draft for you to check.',
      'Skip one occurrence when it does not happen that month.',
    ],
    tip: 'Upcoming bills appear on one calendar, so you can see what is due next.',
  },
  {
    id: 'import',
    title: 'Statement import and reconciling',
    what: 'Bring in your bank statement file instead of typing every line, then tick your entries off against the statement.',
    steps: [
      'Download the statement from your bank as a CSV file.',
      'Import it, match the columns once, and review the lines before saving.',
      'Reconcile: compare your balance with the statement balance and tick off what matches.',
    ],
    tip: 'WorthWise never connects to your bank; statements come only from files you choose.',
  },
  {
    id: 'budgets',
    title: 'Budgets and goals',
    what: 'Set what you plan to spend, by category or with envelopes, and save towards goals you can watch grow.',
    steps: [
      'Create a budget for a month and a project, with a limit for each category.',
      'Or use envelopes: give every unit of money a job.',
      'Create a goal, link it to the account holding the savings, and set a target date.',
    ],
    tip: 'A goal tracks the real balance of its account, so there is nothing extra to update.',
  },
  {
    id: 'loans',
    title: 'Loans',
    what: 'Add a home, car or personal loan and WorthWise works out every instalment, splitting interest from what you still owe.',
    steps: [
      'Enter what is owed, the interest rate and how many months are left.',
      'Instalments are posted on their due dates from the account you pay from.',
      'Record an extra payment to shorten the loan or lower the monthly amount.',
    ],
    tip: 'The schedule shows the balance after each instalment, so you always know what is left.',
  },
  {
    id: 'reports',
    title: 'Reports and net worth',
    what: 'Income and expenses, balance sheet, cash flow and net worth, for any period, project and currency.',
    steps: [
      'Pick a period: this month, this financial year, or your own dates.',
      'Show projects side by side or combined, by month or by quarter.',
      'Click any figure to see the entries behind it.',
    ],
    tip: 'Your financial year can start in any month.',
  },
  {
    id: 'investments',
    title: 'Investments',
    what: 'Track shares, funds and other holdings: what you paid, what they are worth now and what you gained.',
    steps: [
      'Add a holding and record each purchase or sale.',
      'Update prices when you want to see the current value.',
      'See gains for the year and since you bought.',
    ],
    tip: 'Holdings can be in any currency and are counted in your net worth.',
  },
  {
    id: 'sharing',
    title: 'Sharing and roles',
    what: 'Invite family, staff or an accountant by email and decide what each person can do, project by project.',
    steps: [
      'Invite someone from Members and choose their role: editor, member, viewer or auditor.',
      'Set their access on each project: no access, view only, enter entries, or manage.',
      'Decide who sees full amounts; everyone else sees only what you allow.',
    ],
    tip: 'An auditor can post adjusting entries but can never touch cash or bank accounts.',
  },
  {
    id: 'nominee',
    title: 'Nominee access',
    what: 'Name a trusted person who can ask for read-only access to your books and vault if something happens to you. You stay in control of when that can happen.',
    steps: [
      'In Profile, add your nominee’s email and choose a waiting period: 1, 7, 14 or 30 days.',
      'They accept from the email (creating a free account if needed). Or keep it quiet: untick "Email them now" and they are told only after you have been away for the period you choose.',
      'If they ask for access you are emailed; unless you refuse, it opens after the waiting period.',
      'Optionally, access can also open after 30 to 180 days without you; a single visit cancels it.',
    ],
    tip: 'A nominee can read everything but change nothing, and every vault item they open is logged. It is not a will: it hands over visibility, not ownership, so keep your will and bank nominations up to date.',
  },
  {
    id: 'safety',
    title: 'Vaults, history and export',
    what: 'Keep account numbers and important details in a vault, see who changed what, and take all your data with you whenever you like.',
    steps: [
      'Store details in a vault; they stay hidden until someone allowed opens them.',
      'Open Activity to see every change and who made it.',
      'Export your data as a spreadsheet or a full file at any time.',
      'Share your own invite link from Profile and see how many people joined through it.',
    ],
    tip: 'Your records are kept apart from every other family in the database itself.',
  },
]
