export type GuideId = 'currencies' | 'projects' | 'entries' | 'recurring' | 'import' | 'budgets' | 'plan' | 'loans' | 'reports' | 'investments' | 'sharing' | 'nominee' | 'safety'

export interface Guide {
  id: GuideId
  title: string
  what: string
  steps: string[]
  tip: string
}

export const GUIDES: Guide[] = [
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
      'Use Transfer to move money between two of your own accounts. If it arrives in another currency, type both amounts and any fee.',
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
      'Download the statement from your bank as a CSV, OFX or QIF file.',
      'Import it, match the columns once, and review the lines before saving.',
      'Reconcile: compare your balance with the statement balance and tick off what matches.',
    ],
    tip: 'CountPanda never connects to your bank; statements come only from files you choose.',
  },
  {
    id: 'budgets',
    title: 'Budgets and goals',
    what: 'Plan each month by category, for one project or the whole organization, and see what you planned beside what really happened. Save towards goals you can watch grow.',
    steps: [
      'Open Budget and pick a project and a month.',
      'The app fills in every category from your recurring entries, or from your average of the last three months.',
      'Change any figure: for this month only, or from this month on. The app\'s original figure stays beside yours.',
      'Add an overall spending limit if you want a ceiling for the month.',
      'Create a goal, link it to the account holding the savings, and set a target date.',
    ],
    tip: 'Each month\'s plan is saved when the month starts, so you can always look back at what you expected.',
  },
  {
    id: 'plan',
    title: 'Cash flow plan',
    what: 'See the cash you have now and what your plan says will be left at the end of each coming month, beside what really happened in the months gone by.',
    steps: [
      'Fill in your Budget for the month; the Plan screen uses those figures.',
      'Open Plan to see money in, money out and loan repayments for each month.',
      'Compare projected and actual for this month as your entries come in; months gone by show what really happened.',
    ],
    tip: 'Recurring entries and loan schedules are counted for you, so the plan stays close to what will really happen.',
  },
  {
    id: 'loans',
    title: 'Loans',
    what: 'Add a home, car or personal loan and CountPanda works out every instalment, splitting interest from what you still owe.',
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
