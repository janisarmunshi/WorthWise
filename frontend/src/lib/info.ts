/** Every (i) panel's wording, in one place. Each entry says what a screen or field is, how to use it and gives an example;
    `guide` links the longer in-app guide. Copy rules: plain words, sentence case, and only what the app really does. */
import type { GuideId } from '@/components/landing/guides'

export interface InfoEntry {
  title: string
  what: string
  how: string[]
  example: string
  guide?: GuideId
}

const ENTRIES = {
  'budgets.screen': {
    title: 'Budget',
    what: 'Your plan for each month: what you expect to earn and spend in every category, next to what really happened.',
    how: [
      'Pick a project, or the whole organization, and a month.',
      'CountPanda fills in each category from your recurring entries, or from your average of the last three months.',
      'Change any figure to your own; the app keeps its original figure beside yours.',
      'Watch the Actual and Against plan columns as entries come in: what is left, over or still to come.',
    ],
    example: 'Rent is filled in as GHS 2,000 from a recurring entry. School fees rise, so you change them from GHS 1,500 to GHS 1,800 for this month only.',
    guide: 'budgets',
  },
  'budget.projected': {
    title: 'Projected',
    what: 'What you expect to earn or spend in this category this month.',
    how: [
      'The app fills it in; use the Change button beside it to set your own figure.',
      'When you have changed it, the figure the app first saved shows underneath as "originally".',
    ],
    example: 'Fuel shows GHS 900, originally GHS 750: you raised it after prices went up.',
  },
  'budget.actual': {
    title: 'Actual',
    what: 'What was really entered in this category during the month, converted into the project\'s currency.',
    how: ['It updates by itself as you record entries.', 'Hidden amounts are counted only for people allowed to see them.'],
    example: 'You planned GHS 1,200 for groceries; three shopping trips so far add up to GHS 830.',
  },
  'txn.advance': {
    title: 'In advance for',
    what: 'Money received or paid now that belongs to a later month, like next month\'s allowance paid early or next term\'s fees.',
    how: [
      'Enter the entry as it happened, on the day the money moved, then choose the month it belongs to.',
      'The money waits in "Received in advance" or "Paid in advance"; on the 1st of that month the app moves it to the income or spending account for you.',
      'Void, Correct or Reverse the entry you made and the app\'s entry changes with it. Money that belongs to two months goes in as two entries.',
    ],
    example: 'January\'s LLA of GHS 10,120 arrives on 18 December: enter it on 18 December, In advance for January. Your bank shows it in December; your Budget counts it in January.',
  },
  'budget.difference': {
    title: 'Against plan',
    what: 'Where each category stands against its projected figure, in words.',
    how: [
      'Spending: "left" is what you can still spend before reaching the plan; "over" is how much you have spent above it.',
      'Income: "to come" is what you still expect this month; "short" is what never arrived in a month that has ended; "extra" is more than planned.',
      'Rows that have gone over the plan are highlighted. The total row adds up the whole table the same way.',
    ],
    example: 'Electricity: projected GHS 400, actual GHS 460, shown as GHS 60 over. Salary: projected GHS 10,000, nothing yet, shown as GHS 10,000 to come.',
  },
  'budget.source': {
    title: 'Where a figure comes from',
    what: 'Yours means you set it. Recurring means it comes from a recurring entry. Average means the average of your last three complete months.',
    how: ['Use suggestion puts the app\'s figure back in place of yours.'],
    example: 'Salary shows Recurring because a monthly salary entry of GHS 8,000 is set up.',
  },
  'budget.limit': {
    title: 'Spending limit',
    what: 'An overall ceiling for the month\'s spending, beside the category plan.',
    how: [
      'Set it once for the month; the line shows the limit, what is planned, what is spent and what is left of the limit.',
      'Turn on carry forward to start next month with the same limit.',
    ],
    example: 'Limit GHS 7,000: planned GHS 6,400, spent GHS 3,100 by the middle of the month.',
  },
  'budget.thisMonthOnly': {
    title: 'This month only',
    what: 'Changes this month\'s figure without touching the months after it.',
    how: ['Leave it unticked to use your figure from this month onwards.'],
    example: 'A one-off GHS 600 car repair: tick This month only so next month goes back to the usual GHS 150.',
  },
  'budget.organization': {
    title: 'Whole organization',
    what: 'Every project\'s plan added up in your organization\'s currency, using the exchange rate at the start of the month.',
    how: [
      'Open a project row to see its categories.',
      'Change figures inside each project; the organization view is read only.',
      'A project with no exchange rate for the month is listed but left out of the total until you add one.',
    ],
    example: 'Accra house GHS 7,000 and London flat GBP 900 show together as one total in GHS.',
    guide: 'budgets',
  },
  'plan.screen': {
    title: 'Plan',
    what: 'Your cash over the coming months: what you have now, what is planned to come in and go out, and what should be left.',
    how: [
      'Each month shows money in, money out and loan repayments, planned and actual.',
      'Past months show what really happened; the current and future months follow your Budget figures.',
    ],
    example: 'You start December with GHS 12,000, plan GHS 8,000 in and GHS 6,500 out, so you expect to end with GHS 13,500.',
    guide: 'plan',
  },
  'plan.cashFlow': {
    title: 'Cash flow',
    what: 'Month by month, the money in your cash and bank accounts: what came in and went out, and what your Budget says will.',
    how: [
      'Pick a project, or the whole organization, and how many months ahead to look.',
      'Past months are actual; this month shows projected, actual and the difference; later months are projected.',
      'Change the figures on the Budget screen and the projection follows.',
    ],
    example: 'November ended with GHS 12,000. December plans GHS 8,000 in, GHS 6,500 out and a GHS 500 loan repayment, so December should end near GHS 13,000.',
    guide: 'plan',
  },
  'plan.startsWith': {
    title: 'Starts with',
    what: 'The cash and bank balance on the first day of the month.',
    how: ['For past months and this month it comes from your entries.', 'For later months it is the month before\'s projected end.'],
    example: 'December starts with GHS 12,000 because that is what your accounts held at the end of November.',
  },
  'plan.endsWith': {
    title: 'Ends with',
    what: 'What should be left at the end of the month: starts with, plus money in, minus money out and loan principal.',
    how: ['This month shows the projected end and what your accounts hold so far.', 'A negative figure means the plan runs out of cash that month.'],
    example: 'Starts with GHS 12,000 + GHS 8,000 in − GHS 6,500 out − GHS 500 principal = GHS 13,000.',
  },
  'plan.projectedVsActual': {
    title: 'Projected and actual',
    what: 'Projected comes from your Budget for the month; actual is what really moved through your cash and bank accounts.',
    how: [
      'Spending on a card counts in projected when you spend, and in actual when you pay the card.',
      'This month\'s projected end only counts the part of the plan that has not happened yet.',
    ],
    example: 'You planned GHS 6,500 of spending and GHS 3,000 has gone out so far, so GHS 3,500 more is expected this month.',
    guide: 'plan',
  },
  'plan.goals': {
    title: 'Goals',
    what: 'An amount to reach by a date. Link the account that holds the savings and its balance is your progress.',
    how: ['Add a goal with a target and, if you like, a date.', 'With a date, the app works out about how much to put aside each month.'],
    example: 'School fees fund: GHS 15,000 by August, linked to your savings account holding GHS 6,000. About GHS 1,125 a month to go.',
  },
  'dashboard.screen': {
    title: 'Dashboard',
    what: 'A one-page view of your books: net worth, this month\'s money in and out, your budget, goals and what is coming up.',
    how: [
      'Open it to see where things stand today.',
      'Use the links on each card to open the full screen behind it.',
      'Net worth adds up every project, so only people who can see them all get it.',
    ],
    example: 'At a glance: net worth GHS 640,000, December spending GHS 4,100 of GHS 7,000 planned, and the rent due on the 1st.',
    guide: 'currencies',
  },
  'todos.screen': {
    title: 'To-dos',
    what: 'Your own task lists, in folders, beside your books.',
    how: [
      'Add a to-do on the quick-add line.',
      'Group them into folders; share a folder with a project you can add to.',
    ],
    example: 'A folder called House with "Pay the plumber" and "Renew the land rate" in it.',
  },
  'transactions.screen': {
    title: 'Transactions',
    what: 'Every entry in your books: money in, money out and moves between your own accounts.',
    how: [
      'Choose Add to record an entry, pick the project and the accounts the money moves between.',
      'Search, filter and open any entry to see or correct it.',
    ],
    example: 'Paid the electricity bill: GHS 460 from your bank account to the Electricity category.',
    guide: 'entries',
  },
  'recurring.screen': {
    title: 'Recurring',
    what: 'Entries that repeat: salary, rent, school fees and subscriptions, with a calendar of what is due.',
    how: [
      'Set up an entry once with how often it repeats.',
      'Choose whether it posts by itself or waits as a draft for you to check.',
      'The Budget screen uses these to fill in each month.',
    ],
    example: 'Salary of GHS 8,000 on the 25th of every month, posted automatically.',
    guide: 'recurring',
  },
  'loans.screen': {
    title: 'Loans',
    what: 'Loans you are repaying, each with its schedule of installments.',
    how: [
      'Add a loan with its amount, rate and the installments left.',
      'Each installment posts on its date as principal plus interest.',
      'Skip an installment you handled outside CountPanda.',
    ],
    example: 'A car loan of GHS 60,000 over 36 months; this month\'s installment is GHS 2,150, of which GHS 1,700 is principal.',
    guide: 'loans',
  },
  'investments.screen': {
    title: 'Investments',
    what: 'Shares, funds, deposits, gold, property and more, valued from the prices you enter.',
    how: [
      'Record a purchase or sale; it posts to your books.',
      'Enter prices to update values.',
      'Fixed and recurring deposits show their maturity dates.',
    ],
    example: 'Treasury bills of GHS 20,000 at 25% maturing in 91 days.',
    guide: 'investments',
  },
  'zakat.screen': {
    title: 'Zakat',
    what: 'Your own Zakat records, by the Hijri calendar. Only you see them, and only while Zakat Manager is switched on in Profile.',
    how: [
      'Set your Zakat date: the Hijri day you first had nisab, or a fixed date you choose.',
      'Pick a calendar, and a local adjustment if the month starts a day or two later where you live.',
      'Switching it off in Profile hides this tab and keeps your records.',
    ],
    example: 'A Zakat date of 1 Ramadan, with the Umm al-Qura calendar and a one-day local adjustment.',
  },
  'accounts.screen': {
    title: 'Accounts',
    what: 'Your chart of accounts: bank accounts, cards, loans, and the income and spending categories.',
    how: [
      'Add an account with its currency and, if it already has money in it, its opening balance.',
      'Group accounts under headings.',
      'Mark cash and bank accounts so cash flow counts them.',
    ],
    example: 'A savings account in GHS at your bank, and a Groceries spending category.',
    guide: 'entries',
  },
  'reconcile.screen': {
    title: 'Reconcile',
    what: 'Check an account against its statement so you know your books match the bank.',
    how: [
      'Enter the statement date and closing balance.',
      'Tick each entry that appears on the statement until the difference is zero.',
      'Reconciled entries are locked.',
    ],
    example: 'The November statement ends at GHS 3,420.15; tick the entries until CountPanda shows the same.',
    guide: 'entries',
  },
  'rules.screen': {
    title: 'Rules',
    what: 'Instructions that tidy imported entries for you: when a line matches, the rule fills in the details.',
    how: [
      'Add conditions (all must match) and what to set.',
      'Stages run in order: pre, default, then post.',
    ],
    example: 'When the description contains "SHELL", set the account to Fuel.',
    guide: 'import',
  },
  'reports.screen': {
    title: 'Reports',
    what: 'Net worth, income and spending, balance sheet and more, in the currency you choose.',
    how: [
      'Pick a report, the dates and the projects.',
      'Switch the currency to see the same books from another country.',
      'Download any report.',
    ],
    example: 'Income and spending for 2026 in GHS, with the London salary converted at each month\'s rate.',
    guide: 'reports',
  },
  'import.screen': {
    title: 'Import',
    what: 'Bring in a bank statement file: CSV, OFX/QFX or QIF, or a credit card statement as PDF.',
    how: [
      'Choose the file, the account and the project.',
      'A PDF is read only for a credit card account. If it is locked, you are asked for its password; it opens that one file and is not kept unless you choose Save on this card.',
      'Lines in a PDF that could not be read are listed under the preview, so you can enter them yourself.',
      'Check the preview; lines already in your books are left out.',
      'Rules fill in categories where they match.',
    ],
    example: 'Import the December CSV from your bank; 42 new lines, 3 already entered.',
    guide: 'import',
  },
  'instruments.screen': {
    title: 'Instruments',
    what: 'Things you pay for or hold that are not bank accounts: services, subscriptions and the like, with their cost and dates.',
    how: [
      'Add one with its provider, cost, currency and start and end dates.',
      'Keep the details you need to find it again.',
    ],
    example: 'A web server from a hosting company at USD 24 a month since March.',
  },
  'vaults.screen': {
    title: 'Vaults',
    what: 'A safe place for sensitive details such as account numbers and passwords, kept encrypted.',
    how: [
      'Add an item to a vault.',
      'Confirm your password to see items; they stay open for 10 minutes.',
      'Every reveal is recorded in the activity log.',
    ],
    example: 'Your bank\'s online-banking user name and the safe-deposit box number.',
    guide: 'safety',
  },
  'projects.screen': {
    title: 'Projects',
    what: 'Separate books inside one organization: your home, a business, or the money you keep in another country.',
    how: [
      'Create a project and choose its currency.',
      'Give people access to some projects and not others.',
      'Set a lock date to stop changes to older entries.',
    ],
    example: 'Accra house in GHS and London flat in GBP, in the same organization.',
    guide: 'projects',
  },
  'activity.screen': {
    title: 'Activity',
    what: 'What changed in the books, by whom and when, and a download of all your data.',
    how: [
      'Filter by the kind of change.',
      'Download a backup of everything in your organization.',
    ],
    example: 'Ama changed the rent entry on 3 December at 14:05.',
    guide: 'safety',
  },
  'members.screen': {
    title: 'Members',
    what: 'The people in your organization and what each may do.',
    how: [
      'Invite someone and choose their role.',
      'Give them access to the projects they need.',
      'Choose whether they see full amounts.',
    ],
    example: 'Your brother can add entries to the Accra house project but sees nothing of the London flat.',
    guide: 'sharing',
  },
  'signups.screen': {
    title: 'Sign-ups',
    what: 'How many people have signed up to CountPanda, for the product team.',
    how: [
      'Counts come from CountPanda\'s own database and are never sent anywhere.',
    ],
    example: '12 new organizations this week.',
  },
  'profile.screen': {
    title: 'Profile',
    what: 'Who you are signed in as, and where to change your password.',
    how: [
      'Your password is changed in authYantra, the sign-in service, not here.',
    ],
    example: 'Signed in as ama@example.com; choose Change password to go to authYantra.',
  },
  'field.rate': {
    title: 'Exchange rate',
    what: 'How many units of the second currency one unit of the first is worth, from a date onwards.',
    how: [
      'Enter the rate you actually used or the day\'s market rate.',
      'A rate stays in force until a newer one is added.',
      'Changing a rate later never changes entries already made.',
    ],
    example: '1 GBP = 19.40 GHS from 1 December.',
    guide: 'currencies',
  },
  'field.project': {
    title: 'Project',
    what: 'Which project this entry belongs to; it decides the entry\'s currency and who can see it.',
    how: [
      'The last project you used is picked for you.',
      'Only people with access to the project see the entry.',
    ],
    example: 'School fees go to Accra house, not to the London flat.',
    guide: 'projects',
  },
  'field.secondary': {
    title: 'Secondary amount',
    what: 'The part of an amount shown only to people allowed full amounts. Everyone else sees the primary amount alone.',
    how: [
      'Enter the primary amount everyone may see, and the rest as secondary.',
      'The entry\'s total is primary plus secondary; both sides must balance.',
      'The project must allow secondary amounts.',
    ],
    example: 'A gift of GHS 5,000: primary GHS 2,000 that the family sees, secondary GHS 3,000 that only you and the auditor see.',
    guide: 'sharing',
  },
  'field.frequency': {
    title: 'How often it repeats',
    what: 'The gap between one entry and the next: every so many days, weeks, months or years.',
    how: [
      'Choose the number and the unit.',
      'The start date sets the day it falls on.',
    ],
    example: 'Every 3 months from 15 January: school fees on 15 January, 15 April, 15 July and 15 October.',
    guide: 'recurring',
  },
  'field.loanSchedule': {
    title: 'Loan schedule',
    what: 'Each installment with its due date, principal, interest and the balance left after it.',
    how: [
      'Installments post on their due dates.',
      'Skip one you paid outside CountPanda.',
    ],
    example: 'Installment 4 of 36: due 5 January, principal GHS 1,700, interest GHS 450, balance left GHS 53,200.',
    guide: 'loans',
  },
  'field.openingBalance': {
    title: 'Opening balance',
    what: 'What the account held on the day you start keeping it in CountPanda.',
    how: [
      'Enter it once, with the date it was true.',
      'For a card or loan, enter what you owe.',
    ],
    example: 'Your savings account held GHS 18,250 on 1 January, when you started.',
    guide: 'entries',
  },
  'field.statementBalance': {
    title: 'Closing balance',
    what: 'The balance printed at the end of the bank statement you are checking against.',
    how: [
      'Copy it exactly from the statement.',
      'For a credit card, enter what you owe as a positive number.',
    ],
    example: 'The statement for November ends with a balance of GHS 3,420.15.',
    guide: 'entries',
  },
} satisfies Record<string, InfoEntry>

export type InfoId = keyof typeof ENTRIES
export const INFO: Record<InfoId, InfoEntry> = ENTRIES
