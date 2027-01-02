import type { GuideId } from './guides'

export type Status = 'built' | 'progress' | 'planned'
export type Area = 'ledger' | 'currencies' | 'sharing' | 'banks' | 'recurring' | 'investments' | 'budgets' | 'reports' | 'protection' | 'security' | 'experience'
export type DemoId = 'loan' | 'nominee' | 'budget' | 'investment' | 'import' | 'vault' | 'drill' | 'reminder'

export interface Feature {
  id: string
  area: Area
  title: string
  line: string
  status: Status
  guide?: GuideId
  demo?: DemoId
}

export const AREAS: { id: Area; title: string }[] = [
  { id: 'ledger', title: 'Ledger and entries' },
  { id: 'currencies', title: 'Currencies' },
  { id: 'sharing', title: 'Projects and sharing' },
  { id: 'banks', title: 'Banks and import' },
  { id: 'recurring', title: 'Recurring, bills and loans' },
  { id: 'investments', title: 'Investments and assets' },
  { id: 'budgets', title: 'Budgets, goals and forecasting' },
  { id: 'reports', title: 'Reports' },
  { id: 'protection', title: 'Family protection' },
  { id: 'security', title: 'Security and privacy' },
  { id: 'experience', title: 'App experience' },
]

export const STATUS_LABEL: Record<Status, string> = { built: 'Built', progress: 'In progress', planned: 'Planned' }

type Extra = { guide?: GuideId; demo?: DemoId }
// statuses: B built, P planned; an item in progress uses 'progress'
const B = 'built', P = 'planned'
const f = (id: string, area: Area, status: Status, title: string, line: string, extra: Extra = {}): Feature =>
  ({ id, area, status, title, line, ...extra })

export const FEATURES: Feature[] = [
  f('account-codes', 'ledger', B, 'Account codes and headings', 'Number your accounts and group them under headings.'),
  f('void-correct', 'ledger', B, 'Void, correct or reverse an entry, with an audit trail', 'Fix a mistake and the history keeps what was there before.', { guide: 'entries' }),
  f('account-ledger', 'ledger', B, 'Account ledger with a running balance', 'Open any account to see every entry and the balance after each one.'),
  f('search-entries', 'ledger', B, 'Search and filter entries', 'Find an entry by what it says, when it happened or how much it was.'),
  f('entry-details', 'ledger', B, 'Payee, reference, notes and receipts on entries', 'Add who you paid, a note and a photo of the receipt.', { guide: 'entries' }),
  f('entry-shortcuts', 'ledger', B, 'Duplicate an entry, saved templates, entry by keyboard', 'Copy an entry, save one as a template, and enter things without the mouse.', { guide: 'entries' }),
  f('opening-balances', 'ledger', B, 'Opening balances as dated entries', 'Start from what you had on a given day.'),
  f('lock-books', 'ledger', B, 'Lock the books up to a date', 'Close a period so old entries cannot be changed by accident.'),
  f('transfers', 'ledger', B, 'Transfers between your own accounts', 'Move money from one of your accounts to another, even between currencies: type what left and what arrived.', { guide: 'entries' }),
  f('primary-secondary', 'ledger', B, 'Primary and secondary amounts side by side', 'Split an amount into a part everyone sees and a private part.'),

  f('multi-currency', 'currencies', B, 'Any currency per account, dated rates, reports in any currency', 'Each account keeps its own currency, and reports convert to the one you choose.', { guide: 'currencies' }),
  f('unrealised-fx', 'currencies', B, 'Unrealised gain or loss on foreign balances', 'See what your money in other currencies has gained or lost on paper.', { guide: 'currencies' }),
  f('daily-rates', 'currencies', B, 'Exchange rates fetched daily', 'Rates arrive on their own once a day; you can still enter your own for any date.'),

  f('projects', 'sharing', B, 'Projects, alone or combined', 'Keep home, business and more apart, and look at them one at a time or together.', { guide: 'projects' }),
  f('roles', 'sharing', B, 'Roles per project, invites with access chosen first', 'Choose what a person can do before you invite them.', { guide: 'sharing' }),
  f('custom-roles', 'sharing', B, 'Custom roles; an accountant who can\u2019t touch cash', 'Make your own roles, such as an accountant who cannot move cash.', { guide: 'sharing' }),
  f('invite-link', 'sharing', B, 'Your own invite link', 'Share a link of your own and see how many people joined through it.', { guide: 'safety' }),
  f('whatsapp-invite', 'sharing', B, 'Share invites on WhatsApp', 'After an email invite, nudge the person on WhatsApp in one tap.'),

  f('accounts', 'banks', B, 'Bank, card and wallet accounts with their details', 'Keep bank, card and wallet accounts with their details alongside.'),
  f('statement-import', 'banks', B, 'Statement import: CSV, OFX, QIF, with duplicates caught', 'Bring in a statement file and lines you already have are flagged.', { guide: 'import', demo: 'import' }),
  f('import-rules', 'banks', B, 'Rules that sort imported lines', 'Set a rule once and similar lines are sorted for you.', { guide: 'import' }),
  f('reconcile', 'banks', B, 'Reconcile against a statement', 'Tick off your entries against the statement and see what is left.', { guide: 'import' }),
  f('card-due', 'banks', B, 'Card due dates and minimum due', 'The morning email and the dashboard show when a card bill is due and the least you must pay.'),
  f('indian-banks', 'banks', P, 'Ready-made formats for Indian banks', 'Statements from Indian banks would import without matching columns.'),

  f('repeating', 'recurring', B, 'Repeating entries, posted or drafted, skip one', 'Entries that come round each month are made for you, and you can skip one.', { guide: 'recurring' }),
  f('subscriptions', 'recurring', B, 'Subscriptions', 'Keep track of what you pay for on a schedule.', { guide: 'recurring' }),
  f('bills-calendar', 'recurring', B, 'Bills calendar', 'See on one calendar what is due next.', { guide: 'recurring' }),
  f('loans', 'recurring', B, 'Loans with schedule, EMI split, prepayment', 'Every instalment worked out, with extra payments counted.', { guide: 'loans', demo: 'loan' }),
  f('daily-due-email', 'recurring', B, 'Daily email of what is due', 'A short email each day of what needs paying.'),
  f('money-lent', 'recurring', B, 'Money lent, with proof', 'Record money you lent to someone and keep the proof.'),
  f('borrower-email', 'recurring', B, 'Email reminders to a borrower', 'A polite email goes to the person who owes you.', { demo: 'reminder' }),
  f('borrower-page', 'recurring', B, 'A page for the borrower', 'The borrower gets their own page showing what they owe.'),
  f('whatsapp', 'recurring', P, 'WhatsApp reminders to a borrower', 'Reminders to a borrower would also go by WhatsApp.'),

  f('holdings', 'investments', B, 'Shares, funds, FDs, gold, property, vehicles; buy, sell, dividend, bonus, split', 'Track what you own, from shares to property, and each thing that happens to it.', { guide: 'investments' }),
  f('gains-xirr', 'investments', B, 'Cost, gains, XIRR, allocation', 'See what you paid, what you gained, your yearly return and how it is spread.', { guide: 'investments', demo: 'investment' }),
  f('benchmark', 'investments', B, 'Benchmark comparison', 'Compare your results with a market index.', { guide: 'investments' }),
  f('capital-gains', 'investments', B, 'Short and long term capital gains', 'Gains are split into short term and long term.', { guide: 'investments' }),
  f('prices', 'investments', B, 'Prices fetched or entered', 'Prices can be fetched or typed in.', { guide: 'investments' }),
  f('asset-docs', 'investments', B, 'Documents on each asset', 'Keep papers with the thing they belong to.'),
  f('depreciation', 'investments', P, 'Depreciation and value history', 'Watch an asset lose or gain value over time.'),
  f('family-holdings', 'investments', P, 'Holdings per family member', 'See what each person in the family owns.'),

  f('budgets', 'budgets', B, 'Monthly budget plan', 'The app suggests each month\'s income and spending from your recurring entries and recent months; you adjust it and compare with what happened.', { guide: 'budgets', demo: 'budget' }),
  f('goals', 'budgets', B, 'Goals tied to an account', 'Watch a goal grow with the balance of the account that holds it.', { guide: 'budgets' }),
  f('forecast', 'budgets', B, 'Projected and actual cash flow', 'See what your cash and bank accounts should hold at the end of each month, next to what really happened.', { guide: 'plan' }),
  f('budget-alerts', 'budgets', P, 'Over-budget alerts', 'Hear about it when a budget is used up.'),

  f('core-reports', 'reports', B, 'Trial balance, balance sheet, income and expenses, cash flow', 'The standard reports, for any period.', { guide: 'reports' }),
  f('compare-drill', 'reports', B, 'Comparison periods, and click any figure for its entries', 'Compare periods and click a figure to see the entries behind it.', { guide: 'reports', demo: 'drill' }),
  f('charts', 'reports', B, 'Charts and a money-flow diagram', 'Charts, and a diagram of where money came from and went.', { guide: 'reports' }),
  f('export', 'reports', B, 'CSV and Excel export', 'Take your figures out as CSV or Excel.', { guide: 'reports' }),
  f('print-pdf', 'reports', B, 'Print or save as PDF from your browser', 'Print a report or save it as a PDF.', { guide: 'reports' }),

  f('nominees', 'protection', B, 'Nominees per project, with a waiting period', 'Name someone you trust for each project, with a waiting period you choose.', { guide: 'nominee', demo: 'nominee' }),
  f('handover', 'protection', B, 'Optional handover after inactivity', 'If you choose, access can open after you have been away a long time.', { guide: 'nominee' }),
  f('refuse-request', 'protection', B, 'Nominee requests that you can refuse', 'You are told when someone asks, and you can say no.', { guide: 'nominee' }),
  f('handover-emails', 'protection', B, 'Handover emails and a log', 'Emails go out at each step, and a log keeps the record.', { guide: 'nominee' }),
  f('vault', 'protection', B, 'Encrypted vault, every reveal logged', 'Keep important details locked, and see every time one is opened.', { guide: 'safety', demo: 'vault' }),
  f('read-only', 'protection', B, 'Nominees see, never change', 'A nominee can read your books but cannot change anything.', { guide: 'nominee' }),

  f('private-amounts', 'security', B, 'Private amounts hidden from totals and encrypted', 'Private amounts stay out of other people\u2019s totals and are stored encrypted.', { guide: 'sharing' }),
  f('project-access', 'security', B, 'Access per project for accounts, budgets and vaults', 'Decide who can reach accounts, budgets and vaults in each project.', { guide: 'sharing' }),
  f('activity-log', 'security', B, 'Activity log', 'See every change and who made it.', { guide: 'safety' }),
  f('backup', 'security', B, 'Export, backup and restore', 'Take all your data with you, and put it back when you need to.', { guide: 'safety' }),
  f('delete-account', 'security', B, 'Delete your account', 'Remove your account and your data whenever you choose.'),
  f('authyantra', 'security', B, 'Sign-in through authYantra with two-step sign-in', 'Sign in with a second step to keep others out.'),
  f('apple-signin', 'security', P, 'Sign in with Apple', 'You would be able to sign in with your Apple account.'),
  f('mobile-code', 'security', P, 'Sign in with a mobile code', 'You would be able to sign in with a code sent to your phone.'),

  f('dashboard', 'experience', B, 'Dashboard', 'Your money at a glance when you open the app.'),
  f('first-setup', 'experience', B, 'Guided first setup', 'A short guided setup gets you started.'),
  f('mobile-web', 'experience', B, 'Works on your phone', 'Use it in your phone\u2019s browser.'),
  f('install', 'experience', B, 'Install on your phone', 'Add CountPanda to your home screen like an app.'),
  f('dark-mode', 'experience', B, 'Dark mode', 'A darker look for the evening.'),
  f('global-search', 'experience', P, 'Search across the whole app', 'One search box for everything in the app.'),
  f('screen-help', 'experience', P, 'Help on every screen', 'Help would be there on whichever screen you are on.'),
  f('notifications', 'experience', B, 'A notifications centre', 'A bell with your alerts and notices from CountPanda in one place.'),
  f('zakat', 'experience', B, 'Zakat Manager', 'Optional and free: your Zakat settings, Hijri anniversary and private Zakat details on your assets. More parts are coming.'),
  f('formats', 'experience', P, 'Date and number formats of your choice', 'Dates and numbers shown the way you like them.'),
]

export function filterFeatures(list: Feature[], status: Status | 'all'): Feature[] {
  return status === 'all' ? list : list.filter((x) => x.status === status)
}

export function countByStatus(list: Feature[]): Record<Status | 'all', number> {
  const c: Record<Status | 'all', number> = { all: list.length, built: 0, progress: 0, planned: 0 }
  for (const x of list) c[x.status]++
  return c
}
