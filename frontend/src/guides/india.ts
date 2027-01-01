/* The English guide pages for India (/india/...). Every claim matches the app today; the figures come from
   examples.ts so the Hindi twins show the same numbers. */
import { LENT, LOAN, NRI, inr, lentOwed, loanAfterYear, loanPrepaid, nriRupees, nriTotal } from './examples'
import type { GuideContent } from './types'

const year = loanAfterYear()
const pre = loanPrepaid()
const lakh = (v: number) => `₹${(v / 100000).toLocaleString('en-IN', { maximumFractionDigits: 1 })} lakh`

export const NRI_PAGE: GuideContent = {
  path: '/india/nri-family-finance',
  lang: 'en-IN',
  title: 'NRI family finance: INR, AED and USD in one total | CountPanda',
  description: 'For NRIs with a salary abroad and savings, loans and family expenses in India: keep each account in its own currency and see one total. Free.',
  heading: 'NRI family finance: money in India and abroad, one clear total',
  intro: 'Salary in dirhams, savings in dollars, an EMI and your parents\u2019 expenses in rupees. Keep each account in its own currency and read one family total in the currency you think in.',
  picture: 'india-nri-family-finance',
  source: 'page-nri',
  book: {
    caption: 'Arjun and Meera, at example rates',
    rows: NRI.accounts.map((a) => [a.what, inr(nriRupees(a))] as [string, string]),
    total: ['One total', inr(nriTotal())],
    stamp: `AED 1 = ₹${NRI.rates.AED}, $1 = ₹${NRI.rates.USD}`,
  },
  sections: [
    {
      heading: 'Why NRI money is hard to keep track of',
      white: true,
      items: [
        { title: 'Two countries, three currencies', text: 'The salary lands in Dubai, the EMI leaves a bank in Pune, and the savings you keep in dollars move with the rate every day.' },
        { title: 'Your family runs part of it', text: 'Parents or a sibling spend from an account in India. You want to see what happened without asking for screenshots.' },
        { title: 'Deposits mature while you are away', text: 'NRE and NRO FDs renew or pay out on dates that are easy to miss when you cannot visit the branch.' },
        { title: 'Would anyone know the whole picture?', text: 'If something happened to you, your family in India may not know every account you hold abroad.' },
      ],
    },
    {
      heading: 'How CountPanda handles it',
      items: [
        { title: 'Each account in its own currency', text: 'AED, USD, INR, GBP and more. Nothing is converted on entry, so balances match your bank statements.' },
        { title: 'One total, at a rate you can check', text: 'Rates arrive once a day on their own, and you can enter your own rate for any date. The total shows in the currency you choose.' },
        { title: 'A project for each country', text: 'Keep life in Dubai and the flat in Pune as separate projects. Look at each one alone, or add them together.' },
        { title: 'Family in India sees their part', text: 'Invite your parents or a sibling to the household project only. Private amounts, such as your own savings, stay private.' },
        { title: 'Deposits and loans with their dates', text: 'FDs and RDs with maturity dates, the home loan with each EMI split into interest and principal, and a morning email of what is due.' },
        { title: 'A nominee who can find everything', text: 'Name a nominee. If something happens to you, they can read every account, change nothing, after a waiting period you choose.' },
      ],
      cols: 3,
    },
    {
      heading: 'The example, worked out',
      white: true,
      paragraphs: [
        `At the example rates (AED 1 = ₹${NRI.rates.AED}, $1 = ₹${NRI.rates.USD}): AED 35,000 is ₹8,05,000, $8,000 is ₹6,72,000, and the rupee accounts hold ₹60,000 and ₹5,00,000. The home loan still owes ₹18,00,000. Together that is ${inr(nriTotal())}.`,
        'When the dirham or the dollar moves, the rupee total moves with it, even though nobody spent anything. CountPanda\u2019s reports show that part as an exchange difference, so you can tell a real saving from a better rate.',
      ],
      note: 'The rates and amounts are only an example. Use the rate you can really get when you send money home.',
    },
    {
      heading: 'Getting started takes four steps',
      steps: [
        { title: 'Create a free account', text: 'Your email and a password you choose. No bank login, no card.' },
        { title: 'Add your accounts', text: 'One per bank account, card, deposit and loan, each in its own currency, with today\u2019s balance.' },
        { title: 'Pick the currency you think in', text: 'Rupees, dirhams or dollars. Reports and the family total use it.' },
        { title: 'Invite family, name a nominee', text: 'Give each person the access they need, and choose who should be able to see everything if you can\u2019t.' },
      ],
      links: [
        { href: '/articles/one-net-worth-four-currencies/', label: 'One net worth, four currencies' },
        { href: '/articles/fd-and-rd-maturity-dates/', label: 'Track FD and RD maturity dates' },
        { href: '/india/', label: 'CountPanda for Indian families' },
      ],
    },
  ],
  faqHeading: 'Questions NRIs ask',
  faq: [
    { q: 'Can I keep NRE and NRO accounts apart?', a: 'Yes. Each is its own account with its own name and currency. CountPanda keeps the record; it does not give tax advice or file anything for you.' },
    { q: 'Which exchange rate does it use?', a: 'A rate fetched once a day, or one you enter for a date, for example the rate your bank or exchange house really gave you. Each account keeps its own currency either way.' },
    { q: 'Does it move money or send remittances?', a: 'No. CountPanda never moves money and never asks for a bank login. You record what you sent and what arrived.' },
    { q: 'Can my parents in India use it too?', a: 'Yes. Invite them to the household project with the access you choose. They see what you share and nothing else.' },
    { q: 'What if something happens to me while I am abroad?', a: 'Your nominee asks for access, you are emailed and can refuse, and after the waiting period they can read everything, read only. It is not a will.' },
    { q: 'Is it really free?', a: 'Yes. Every feature, for every account, with no paid tier planned and no ads.' },
  ],
  closing: 'Two countries, one family total.',
}

export const LOAN_PAGE: GuideContent = {
  path: '/india/loan-emi-tracker',
  lang: 'en-IN',
  title: 'Loan EMI tracker: interest, principal, prepayment | CountPanda',
  description: 'See how much of your home, car or personal loan is left: each EMI split into interest and principal, and what a prepayment changes. Free, no bank login.',
  heading: 'See how much of your loan is left, EMI by EMI',
  intro: 'Add a loan once. CountPanda lays out every EMI, splits each one into interest and principal, and shows what a prepayment would change: a shorter loan or a smaller EMI.',
  picture: 'india-loan-emi-tracker',
  source: 'page-loans',
  twin: '/hi/loan-emi-ka-hisab',
  book: {
    caption: `Home loan, ${lakh(LOAN.principal)} at 8.5% for 20 years`,
    rows: [
      ['EMI', inr(LOAN.emi)],
      ['First EMI: interest', inr(LOAN.firstInterest)],
      ['First EMI: principal', inr(LOAN.firstPrincipal)],
      ['Owed after 12 EMIs', inr(year.owed)],
    ],
    total: [`Prepay ${lakh(LOAN.prepayment)}`, `${pre.monthsSooner} months sooner`],
    stamp: 'An example loan',
  },
  sections: [
    {
      heading: 'Why the balance falls so slowly at first',
      white: true,
      paragraphs: [
        `Each EMI first pays the month\u2019s interest on what you still owe, and only the rest reduces the loan. On a ${lakh(LOAN.principal)} loan at 8.5%, the first EMI of ${inr(LOAN.emi)} is ${inr(LOAN.firstInterest)} interest and only ${inr(LOAN.firstPrincipal)} principal.`,
        `After a full year of EMIs you have paid about ${inr(year.interest)} in interest, and the loan has come down by only ${inr(year.principal)}, to ${inr(year.owed)}. The split shifts towards principal every month, which is why seeing it laid out helps.`,
      ],
    },
    {
      heading: 'What a prepayment changes',
      items: [
        { title: 'Keep the EMI, finish sooner', text: `Prepay ${lakh(LOAN.prepayment)} after the twelfth EMI and keep paying ${inr(LOAN.emi)}: the loan ends ${pre.monthsSooner} months sooner and about ${lakh(Math.round(pre.interestSaved / 10000) * 10000)} less interest is paid.` },
        { title: 'Keep the end date, pay less', text: `Or keep the same end date: the EMI drops to ${inr(pre.newEmi)} for the rest of the loan.` },
      ],
      note: 'An example only, worked the way the app works it. Your bank\u2019s own figures may differ by a few rupees, and some loans have prepayment charges: check with your lender.',
    },
    {
      heading: 'How it works in CountPanda',
      white: true,
      items: [
        { title: 'The schedule, from the day you add it', text: 'Amount, rate, tenure and the first EMI date. Every instalment appears with its due date, interest, principal and what is left after it.' },
        { title: 'EMIs posted on the day', text: 'Each EMI is recorded on its due date from the account you pay it from, so the bank balance and the loan balance both stay right.' },
        { title: 'Prepay in one step', text: 'Enter the amount and the date, and choose a shorter loan or a smaller EMI. The rest of the schedule is redrawn.' },
        { title: 'In the morning email', text: 'Upcoming EMIs appear with bills and subscriptions in the daily email of what is due.' },
      ],
      links: [{ href: '/india/', label: 'CountPanda for Indian families' }, { href: '/features/', label: 'All features' }],
    },
  ],
  faqHeading: 'Questions about loans',
  faq: [
    { q: 'Does it connect to my bank or lender?', a: 'No. You add the loan\u2019s details once; CountPanda never asks for a bank login. Compare with your lender\u2019s statement now and then.' },
    { q: 'Which loans can I track?', a: 'Home, car, personal, education or a loan from family: anything with an amount, a rate and monthly instalments.' },
    { q: 'What about loans with a changing rate?', a: 'Today a loan keeps the rate it was added with; changing the rate on an existing loan is not built yet. If your lender changes it, you can add the loan again from what you still owe.' },
    { q: 'Shorter loan or smaller EMI: which is better?', a: 'A shorter loan usually saves more interest; a smaller EMI leaves more each month. CountPanda shows both; the choice, and any advice, is yours or your adviser\u2019s.' },
    { q: 'Can my spouse see the loan too?', a: 'Yes, if you invite them to the project it belongs to. Roles decide who only looks and who can record payments.' },
    { q: 'Is it free?', a: 'Yes. Every feature, no paid tier planned, no ads.' },
  ],
  closing: 'Know what is left on every loan.',
}

export const LENT_PAGE: GuideContent = {
  path: '/india/money-lent-tracker',
  lang: 'en-IN',
  title: 'Money lent tracker for friends and family | CountPanda',
  description: 'Record money lent to friends and relatives with dates and proof, see what is still owed, and send polite email reminders. Free, for families, not for shops.',
  heading: 'Keep track of money lent to friends and family',
  intro: 'Who you lent to, how much, when, and what has come back. Keep the proof with it, see what is still owed, and let CountPanda send polite email reminders in stages.',
  picture: 'india-money-lent-tracker',
  source: 'page-lent',
  twin: '/hi/udhar-ka-hisab',
  book: {
    caption: 'Suresh lent his friend Amit money in January',
    rows: [
      ['Lent', inr(LENT.amount)],
      ['Paid back, 10 Feb', inr(LENT.paid[0].amount)],
      ['Paid back, 12 Mar', inr(LENT.paid[1].amount)],
    ],
    total: ['Still owed', inr(lentOwed())],
    stamp: 'An example',
  },
  sections: [
    {
      heading: 'Five things to write down',
      white: true,
      items: [
        { title: 'Who and how much', text: 'The person, the amount, and the currency if it isn\u2019t rupees.' },
        { title: 'When, and by when', text: 'The date you lent it and the date you agreed it would come back.' },
        { title: 'Proof', text: 'A screenshot of the UPI or bank transfer, a message where they agreed: attach it to the entry.' },
        { title: 'Every part payment', text: 'Each time something comes back, record it, so the amount owed is never a guess.' },
        { title: 'How to reach them', text: 'An email address if you want reminders to go out for you.' },
      ],
    },
    {
      heading: 'Reminders that keep the friendship',
      items: [
        { title: 'A heads-up before the due date', text: 'A friendly note a few days before, so it doesn\u2019t come as a surprise.' },
        { title: 'Friendly, then firmer, then final', text: 'If the date passes, reminders go out in stages. You choose how far they go and can change the wording.' },
        { title: 'Their own page', text: 'The email links to a page that shows them only their name, your name, what is owed and when it was due. Nothing else from your books.' },
        { title: 'They can ask you to stop', text: 'If they ask, you are warned before the next reminder, and you decide whether to send it.' },
      ],
      note: 'Reminders go by email. WhatsApp reminders are not available yet.',
    },
    {
      heading: 'The example, worked out',
      white: true,
      paragraphs: [
        `Suresh lends Amit ${inr(LENT.amount)} in January, to be paid back by the end of April. Amit pays ${inr(LENT.paid[0].amount)} on 10 February and ${inr(LENT.paid[1].amount)} on 12 March. What is still owed is ${inr(LENT.amount)} − ${inr(LENT.paid[0].amount)} − ${inr(LENT.paid[1].amount)} = ${inr(lentOwed())}, and that is what Amit\u2019s page and every reminder show.`,
      ],
      links: [{ href: '/india/', label: 'CountPanda for Indian families' }, { href: '/features/', label: 'All features' }],
    },
  ],
  faqHeading: 'Questions about money lent',
  faq: [
    { q: 'Is this a shop credit book?', a: 'No. It is for money lent to people you know: friends, relatives, a colleague. It sits with the rest of your family\u2019s money.' },
    { q: 'Does the borrower need an account?', a: 'No. They only get the reminder email and their own page; they never see the rest of your books.' },
    { q: 'Can I record money I borrowed too?', a: 'Yes. Record it as a loan you owe; the app shows what you still have to pay back.' },
    { q: 'Are reminders sent on WhatsApp or SMS?', a: 'Not yet. Reminders go by email. WhatsApp reminders are planned, not built.' },
    { q: 'What if the money never comes back?', a: 'You can write it off in the books, so your totals stay honest. CountPanda is a record, not legal advice or a recovery service.' },
    { q: 'Is it free?', a: 'Yes. Every feature, no paid tier planned, no ads.' },
  ],
  closing: 'Lend with a record, not a guess.',
}

export const INDIA_GUIDES: GuideContent[] = [NRI_PAGE, LOAN_PAGE, LENT_PAGE]
