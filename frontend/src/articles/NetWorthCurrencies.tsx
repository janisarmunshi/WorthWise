/* The example family, their balances and the exchange rates are all made up (round figures, not today's rates).
   If you change a figure, change the totals too: articles.test.ts works them out again. */
export const RATES = { USD: 1.25, GHS: 20, NGN: 2000 } // per £1, month one
export const RATES_LATER = { USD: 1.25, GHS: 24, NGN: 2000 } // a month later: only the cedi has moved
export const ACCOUNTS = [
  { what: 'Savings in London', cur: 'GBP', amount: 6000 },
  { what: 'Dollar account', cur: 'USD', amount: 2500 },
  { what: 'House account in Accra', cur: 'GHS', amount: 60000 },
  { what: 'Shop account in Lagos', cur: 'NGN', amount: 4000000 },
] as const
export const SAVED_LATER = 400 // pounds added to the London savings during the month

type Cur = (typeof ACCOUNTS)[number]['cur']
const SIGN: Record<Cur, string> = { GBP: '£', USD: '$', GHS: 'GH₵', NGN: '₦' }
export const inPounds = (cur: Cur, amount: number, rates: Record<string, number> = RATES) =>
  cur === 'GBP' ? amount : amount / rates[cur]

const n = (v: number) => v.toLocaleString('en-GB', { maximumFractionDigits: 0 })
const money = (cur: Cur, v: number) => `${SIGN[cur]}${n(v)}`
export const TOTAL = ACCOUNTS.reduce((t, a) => t + inPounds(a.cur, a.amount), 0)
export const TOTAL_LATER = ACCOUNTS.reduce((t, a) => t + inPounds(a.cur, a.amount + (a.cur === 'GBP' ? SAVED_LATER : 0), RATES_LATER), 0)
const HOUSE = ACCOUNTS[2]
export const RATE_COST = inPounds('GHS', HOUSE.amount) - inPounds('GHS', HOUSE.amount, RATES_LATER)
// sending money home: £500 leaves London and GH₵9,500 arrives, when the day's rate says it was worth GH₵10,000
export const SENT = { pounds: 500, cedis: 9500 }
export const TRANSFER_COST = SENT.pounds - SENT.cedis / RATES.GHS

export function NetWorthCurrencies() {
  return (
    <>
      <p>
        To add up money held in pounds, dollars, cedis and naira, keep every account in its own currency, choose one
        currency to count in, and convert every balance at the same day&apos;s rate. Write down the rate you used. The
        total is then one honest figure you can compare from month to month.
      </p>
      <p>
        The one rule that matters: do not convert at the rate you got when you sent the money. That was the price on
        one day. Your net worth today is what everything is worth at today&apos;s rate.
      </p>

      <h2>Keep each account in its own currency</h2>
      <p>
        It is tempting to write everything in pounds, or everything in cedis, as you go. Don&apos;t. A bank account in
        Accra holds cedis, and its balance should be written in cedis, the same figure the bank shows. If you convert it
        when you write it down, you can never check it against the statement again, and every later change in the rate
        is hidden inside your own figures.
      </p>
      <p>
        So the list has two columns that never mix: the balance in the account&apos;s own currency, and the same balance
        counted in the currency you chose. Only the second column is added up.
      </p>

      <h2>A worked example</h2>
      <p>
        Here is an example family. Kofi works in London, his sister in the United States keeps a dollar account for
        him, the family is building a house near Accra, and his wife Ngozi runs a small shop in Lagos. They count in
        pounds. The rates are made up and round, not today&apos;s: £1 buys ${RATES.USD}, GH₵{RATES.GHS} or ₦{n(RATES.NGN)}.
      </p>
      <div className="table-scroll"><table>
        <caption>Kofi and Ngozi&apos;s money, month one</caption>
        <thead><tr><th scope="col">Account</th><th scope="col">Balance</th><th scope="col">In pounds</th></tr></thead>
        <tbody>
          {ACCOUNTS.map((a) => <tr key={a.what}><td>{a.what}</td><td>{money(a.cur, a.amount)}</td><td>£{n(inPounds(a.cur, a.amount))}</td></tr>)}
        </tbody>
        <tfoot><tr><td>Net worth</td><td></td><td>£{n(TOTAL)}</td></tr></tfoot>
      </table></div>
      <p>
        Four currencies, one figure: £{n(TOTAL)}. Ngozi can do the same sum in naira and Kofi&apos;s mother in cedis.
        They will get different-looking numbers that mean the same thing, as long as they use the same day&apos;s rates.
      </p>

      <h2>Why the total moves when you did nothing</h2>
      <p>
        A month later Kofi has saved another £{SAVED_LATER}. Nothing else has changed: the same cedis are in the house
        account and the same naira in the shop. But the cedi has weakened, and £1 now buys GH₵{RATES_LATER.GHS}.
      </p>
      <div className="table-scroll"><table>
        <caption>The same family, a month later</caption>
        <thead><tr><th scope="col">Account</th><th scope="col">Balance</th><th scope="col">In pounds</th></tr></thead>
        <tbody>
          {ACCOUNTS.map((a) => {
            const amount = a.amount + (a.cur === 'GBP' ? SAVED_LATER : 0)
            return <tr key={a.what}><td>{a.what}</td><td>{money(a.cur, amount)}</td><td>£{n(inPounds(a.cur, amount, RATES_LATER))}</td></tr>
          })}
        </tbody>
        <tfoot><tr><td>Net worth</td><td></td><td>£{n(TOTAL_LATER)}</td></tr></tfoot>
      </table></div>
      <p>
        Their net worth went down by £{n(TOTAL - TOTAL_LATER)}, although they saved £{SAVED_LATER}. The house account
        lost £{n(RATE_COST)} of its value in pounds without a single cedi being spent. That is worth knowing, and it is
        why one total is not enough on its own. Split every change into two parts:
      </p>
      <ul>
        <li><strong>What you did:</strong> money saved, spent, sent or earned. Here, +£{SAVED_LATER}.</li>
        <li><strong>What the rates did:</strong> the same money counted at a new rate. Here, −£{n(RATE_COST)}.</li>
      </ul>
      <p>
        The first part is the one you control. The second tells you how exposed you are: a family with most of its money
        in one currency feels every move in that currency. Nobody can tell you which way a rate will go, and this article
        does not try.
      </p>

      <h2>Moving money between currencies</h2>
      <p>
        When money changes currency, write down both amounts: what left and what arrived. Say Kofi sends
        £{SENT.pounds} home and GH₵{n(SENT.cedis)} arrives. At the day&apos;s rate, £{SENT.pounds} was worth
        GH₵{n(SENT.pounds * RATES.GHS)}, so the transfer cost him £{n(TRANSFER_COST)} on top of any fee he saw. If you
        write down only the pounds, that cost disappears, and the house account will never match the bank.
      </p>

      <h2>How to do this in CountPanda</h2>
      <p>
        A spreadsheet with a rates column does all of this, if you update the rates every time. We make CountPanda, a
        free multi-currency net worth tracker for families, and there it works like this:
      </p>
      <ul>
        <li>Each account keeps its own currency, and each project (London, the house, the shop) can have its own.</li>
        <li>
          Reports can show one total in your currency, one total in another currency, each project in its own currency,
          or every amount as it was entered. Ngozi can look at the same books in naira.
        </li>
        <li>
          Exchange rates come from a free daily feed. You can enter your own rate, for example the one your money
          transfer service gave you, and your rate is used instead from that day on.
        </li>
        <li>
          The Currency gains report shows, for each balance in another currency, how much it has gained or lost because
          of the rate since the money went in.
        </li>
        <li>
          A currency transfer records what left one account and what arrived in the other, and any fee you paid, so
          both accounts still match their banks.
        </li>
      </ul>
      <p>
        CountPanda does not connect to banks or mobile money, and it does not move money. You type entries in, or import
        a statement file.
      </p>

      <h2>Start with one figure</h2>
      <p>
        List every account you have, in its own currency, on one page. Pick the currency you think in, find one
        day&apos;s rates, and add it up. Do it again in a month with that month&apos;s rates, and you will see your
        first honest change.
      </p>
      <p className="article-note">
        Kofi, Ngozi, their balances and the exchange rates are an example. This article is general information, not
        financial advice.
      </p>
    </>
  )
}
