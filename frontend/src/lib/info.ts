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
  'budget.screen': {
    title: 'Budget',
    what: 'Your plan for each month: what you expect to earn and spend in every category, next to what really happened.',
    how: [
      'Pick a project, or the whole organization, and a month.',
      'CountPanda fills in each category from your recurring entries, or from your average of the last three months.',
      'Change any figure to your own; the app keeps its original figure beside yours.',
      'Watch the Actual and Difference columns as entries come in.',
    ],
    example: 'Rent is filled in as GHS 2,000 from a recurring entry. School fees rise, so you change them from GHS 1,500 to GHS 1,800 for this month only.',
    guide: 'budgets',
  },
  'budget.projected': {
    title: 'Projected',
    what: 'What you expect to earn or spend in this category this month.',
    how: [
      'The app fills it in; click it to change it.',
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
  'budget.difference': {
    title: 'Difference',
    what: 'How far the month is from the plan. For spending it is projected minus actual; for income it is actual minus projected.',
    how: ['A positive figure is good news: less spent, or more earned, than planned.', 'Rows that have gone over the plan are highlighted.'],
    example: 'Electricity: projected GHS 400, actual GHS 460, difference −GHS 60.',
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
      'Set it once for the month; the bar shows the limit, what is planned and what is spent.',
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
} satisfies Record<string, InfoEntry>

export type InfoId = keyof typeof ENTRIES
export const INFO: Record<InfoId, InfoEntry> = ENTRIES
