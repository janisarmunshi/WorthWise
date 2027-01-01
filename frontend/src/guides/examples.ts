/* The example figures on the guide pages, worked out here once so the English and Hindi pages show the same
   numbers and guides.test.ts can check them. Every person and amount is made up. */

const paise = (v: number) => Math.round(v * 100) / 100

/** A ₹30 lakh home loan at 8.5% a year for 20 years, worked the way the app works it: a monthly rate,
 * each instalment's interest on what is still owed, amounts rounded to paise. */
const P = 3000000, RATE = 0.085, MONTHS = 240, r = RATE / 12
const emi = paise((P * r * (1 + r) ** MONTHS) / ((1 + r) ** MONTHS - 1))
export const LOAN = {
  principal: P, rate: RATE, months: MONTHS, emi,
  firstInterest: paise(P * r),
  firstPrincipal: paise(emi - paise(P * r)),
  prepayment: 200000,
}

/** Pays instalments of `instalment` on `owed` until nothing is left; the last one is smaller. */
function run(owed: number, instalment: number) {
  let months = 0, interest = 0
  while (owed > 0.005 && months < 1000) {
    const it = paise(owed * r)
    const principal = Math.min(paise(instalment - it), owed)
    owed = paise(owed - principal)
    interest += it
    months += 1
  }
  return { months, interest }
}

export function loanAfterYear() {
  let owed = P, interest = 0
  for (let i = 0; i < 12; i++) {
    const it = paise(owed * r)
    owed = paise(owed - paise(emi - it))
    interest += it
  }
  return { owed, interest, principal: P - owed }
}

/** ₹2 lakh paid early after the twelfth EMI: keep the EMI and finish sooner, or keep the end date and pay less. */
export function loanPrepaid() {
  const { owed } = loanAfterYear()
  const before = run(owed, emi)
  const after = run(owed - LOAN.prepayment, emi)
  const left = MONTHS - 12
  const rest = owed - LOAN.prepayment
  const newEmi = paise((rest * r * (1 + r) ** left) / ((1 + r) ** left - 1))
  return { monthsBefore: before.months, monthsAfter: after.months, monthsSooner: before.months - after.months, interestSaved: before.interest - after.interest, newEmi }
}

/** Money lent: Suresh lends his friend Amit ₹40,000; Amit pays back part of it twice. */
export const LENT = {
  amount: 40000,
  paid: [{ on: '2027-02-10', amount: 10000 }, { on: '2027-03-12', amount: 5000 }],
}
export const lentOwed = () => LENT.amount - LENT.paid.reduce((t, p) => t + p.amount, 0)

/** An NRI family, each account in its own currency, added up in rupees at example rates. */
export const NRI = {
  rates: { AED: 23, USD: 84 } as Record<string, number>,
  accounts: [
    { what: 'Salary account, Dubai', currency: 'AED', amount: 35000 },
    { what: 'Savings in dollars', currency: 'USD', amount: 8000 },
    { what: "Parents' household account, Lucknow", currency: 'INR', amount: 60000 },
    { what: 'NRE fixed deposit', currency: 'INR', amount: 500000 },
    { what: 'Home loan, flat in Pune (owed)', currency: 'INR', amount: -1800000 },
  ],
}
export const nriRupees = (a: { currency: string; amount: number }) => a.amount * (a.currency === 'INR' ? 1 : NRI.rates[a.currency])
export const nriTotal = () => NRI.accounts.reduce((t, a) => t + nriRupees(a), 0)

/** ₹ with Indian grouping, no paise: 2940293 → ₹29,40,293. */
export const inr = (v: number) => `${v < 0 ? '−' : ''}₹${Math.round(Math.abs(v)).toLocaleString('en-IN')}`
