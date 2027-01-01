import type { FaqItem } from './Faq'

/** The India page, in words an Indian household uses: salary, EMI, udhar, FD. Every claim matches the app today. */
export const INDIA = {
  heading: 'Manage family expenses, budgets and money in one place',
  intro: 'Keep track of household expenses, family accounts, loans, assets and money across currencies. CountPanda is free and made for families.',
  book: {
    caption: 'The Sharma family, this month',
    rows: [
      ['Salary, Rohan', '₹1,20,000'],
      ['Rent and school fees', '₹38,000'],
      ['Home loan EMI', '₹24,500'],
      ['Groceries and bills', '₹21,000'],
      ['Lent to Amit, due on the 15th', '₹20,000'],
    ] as [string, string][],
    total: ['Left for the month', '₹16,500'] as [string, string],
  },
  problemsHeading: 'Made for how a family actually runs its money',
  problems: [
    { title: 'Salary gone by the 20th?', text: 'Write down every spend, cash or UPI, in a few seconds. At the end of the month you see where it went, by category and by person.' },
    { title: 'How much of the loan is left?', text: 'Add the loan once. Each EMI shows its interest and principal, and a prepayment shows what it changes.' },
    { title: 'Who owes you, and since when?', text: 'Record money lent with the date, the amount and proof. Send an email reminder; the borrower gets a page of their own that shows what is owed.' },
    { title: 'Would your family know where the money is?', text: 'Name a nominee. If something happens to you, they can read everything and change nothing, after a waiting period you choose.' },
  ],
  groupsHeading: 'What your family gets',
  groups: [
    { title: 'Budget and spending', text: 'A monthly plan with figures the app fills in and you can change, spending limits that carry forward, reports by category, person and month, and savings goals.' },
    { title: 'Accounts and currencies', text: 'Every bank account, card and cash box in its own currency: ₹, AED, $, £ and more. One family total in the currency you think in.' },
    { title: 'Assets and loans', text: 'FDs and RDs with maturity dates, gold, property and vehicles with documents attached, and loans with interest and principal split and prepayments.' },
    { title: 'Bills and subscriptions', text: 'A calendar of what is due, a subscriptions list, card due dates, and a morning email of what needs paying.' },
    { title: 'Privacy and nominee', text: 'Invite family with roles, keep private amounts private, an encrypted vault for account numbers, and a nominee who can read but never change.' },
    { title: 'Family business', text: 'Each shop or branch as its own project, with an accountant who sees reports but cannot touch cash.' },
  ],
  nri: {
    title: 'Earning abroad, saving in India?',
    text: 'Keep the Dubai salary in AED, the Pune savings and flat in ₹, and read one total at the rate you choose. Rates arrive daily, and you can enter your own for any date. NRIs use the same free account.',
    links: [
      ['/articles/one-net-worth-four-currencies/', 'One net worth, four currencies'],
      ['/articles/fd-and-rd-maturity-dates/', 'Track FD and RD maturity dates'],
    ] as [string, string][],
  },
  plannedHeading: 'Planned, not built yet',
  plannedIntro: 'So that nothing here promises more than the app does today, these are the features still to come:',
  faqHeading: 'Questions families ask',
  faq: [
    { q: 'Is CountPanda really free?', a: 'Yes. Every feature, for every account, with no paid tier planned and no ads. If it earns its place, you can contribute what you think it is worth.' },
    { q: 'Does it connect to my bank or UPI?', a: 'No. CountPanda never asks for a bank login, a card or your UPI. You enter entries yourself, or import a statement file (CSV, OFX, QIF, or a text-based card PDF) and it removes duplicates.' },
    { q: 'How can I track expenses across several bank accounts?', a: 'Add each account once with its opening balance. Record spending against the account it came from, or import each bank\u2019s statement. Reports add them up, and transfers between your own accounts are not counted as spending.' },
    { q: 'Can I track money in INR, AED and USD?', a: 'Yes. Each account keeps its own currency. The family total is shown in the currency you choose, at a rate the app fetches daily or one you enter for that date.' },
    { q: 'Can I record money lent to someone?', a: 'Yes. Record who, how much, when and any proof. Send email reminders in stages, from a friendly heads-up to a final notice; the borrower gets a page that shows what is owed. WhatsApp reminders are not available yet.' },
    { q: 'Can family members have different access?', a: 'Yes. Roles decide who enters entries, who only looks and who sees full amounts. Each project, such as a shop or a country, has its own access list, and private amounts stay with the people you choose.' },
    { q: 'Who can see my data?', a: 'You and the people you invite, within the access you give them. To fix a problem, the CountPanda administrator can open an organisation\u2019s books read-only; each opening is logged, and they cannot change or export anything. Data goes to authorities only when the law requires it. Nothing is sold or shared for marketing. The privacy notice has the full list.' },
  ] as FaqItem[],
}
