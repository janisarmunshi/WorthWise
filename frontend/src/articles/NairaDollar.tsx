/* The example family, their balances and the rates are made up (round figures, not today's rates).
   If you change a figure, change the totals too: articles.test.ts works them out again. */
export const RATE = 1500 // naira per dollar, month one
export const RATE_LATER = 1800 // a month later
export const HOLDINGS = [
  { what: 'Salary account', cur: 'NGN', amount: 3000000 },
  { what: 'Cooperative savings', cur: 'NGN', amount: 1500000 },
  { what: 'Domiciliary account', cur: 'USD', amount: 4000 },
] as const

type Cur = (typeof HOLDINGS)[number]['cur']
const inNaira = (cur: Cur, v: number, rate: number) => (cur === 'NGN' ? v : v * rate)
const inDollars = (cur: Cur, v: number, rate: number) => (cur === 'USD' ? v : v / rate)
const total = (f: (cur: Cur, v: number, rate: number) => number, rate: number) => HOLDINGS.reduce((t, h) => t + f(h.cur, h.amount, rate), 0)
export const NAIRA = total(inNaira, RATE)
export const NAIRA_LATER = total(inNaira, RATE_LATER)
export const DOLLARS = total(inDollars, RATE)
export const DOLLARS_LATER = total(inDollars, RATE_LATER)

const n = (v: number) => v.toLocaleString('en-GB', { maximumFractionDigits: 0 })
const money = (cur: Cur, v: number) => (cur === 'NGN' ? `₦${n(v)}` : `$${n(v)}`)

export function NairaDollar() {
  return (
    <>
      <p>
        To see one honest total across naira and dollar accounts, keep each account in its own currency, choose the
        currency you will count in, and convert at one rate you could really get on the day, written down beside the
        total. Then look at the total in both currencies. If one goes up while the other goes down, the exchange rate
        moved, not your savings.
      </p>
      <p>
        That last check matters more with naira than with most currencies, because the rate can move a long way in a
        month. A total in one currency alone can tell you that you got richer when you did not.
      </p>

      <h2>Keep the dollars in dollars</h2>
      <p>
        A domiciliary account holds dollars, so write its balance in dollars, the same figure the bank shows. If you turn
        it into naira when you write it down, you lose the link to the statement, and every later change in the rate is
        mixed into your own figures. Do the same with naira accounts: naira in, naira out.
      </p>
      <p>
        Converting is something you do to the list, not to the accounts. The accounts stay as they are. The total is
        worked out from them, at today&apos;s rate.
      </p>

      <h2>Choose your rate, and say which</h2>
      <p>
        Naira has often had more than one rate at the same time: the one published, the one your bank gives, and the one
        a money changer offers. For a total that is honest about what you have, use the rate you could really get if you
        changed money today. Write it down with the date: &ldquo;₦{n(RATE)} to the dollar, 1 March&rdquo;. Use that same
        rate for every account on the list.
      </p>
      <p>
        Next month, use next month&apos;s rate, from the same kind of source. Comparing a bank rate one month with a
        street rate the next makes your total jump for no reason.
      </p>

      <h2>A worked example</h2>
      <p>
        Here is an example. Tunde and Ada live in Lagos. They have a salary account and cooperative savings in naira, and
        a domiciliary account in dollars. The rates are made up and round. In month one they can get ₦{n(RATE)} for $1.
      </p>
      <div className="table-scroll"><table>
        <caption>Tunde and Ada, month one, at ₦{n(RATE)} to $1</caption>
        <thead><tr><th scope="col">Account, and its balance</th><th scope="col">In naira</th><th scope="col">In dollars</th></tr></thead>
        <tbody>
          {HOLDINGS.map((h) => <tr key={h.what}><td><strong>{h.what}</strong><br />{money(h.cur, h.amount)}</td><td>₦{n(inNaira(h.cur, h.amount, RATE))}</td><td>${n(inDollars(h.cur, h.amount, RATE))}</td></tr>)}
        </tbody>
        <tfoot><tr><td>Total</td><td>₦{n(NAIRA)}</td><td>${n(DOLLARS)}</td></tr></tfoot>
      </table></div>
      <p>
        A month later they have not saved or spent anything, so every balance is the same. But the naira has weakened:
        $1 now costs ₦{n(RATE_LATER)}.
      </p>
      <div className="table-scroll"><table>
        <caption>The same balances a month later, at ₦{n(RATE_LATER)} to $1</caption>
        <thead><tr><th scope="col">Account, and its balance</th><th scope="col">In naira</th><th scope="col">In dollars</th></tr></thead>
        <tbody>
          {HOLDINGS.map((h) => <tr key={h.what}><td><strong>{h.what}</strong><br />{money(h.cur, h.amount)}</td><td>₦{n(inNaira(h.cur, h.amount, RATE_LATER))}</td><td>${n(inDollars(h.cur, h.amount, RATE_LATER))}</td></tr>)}
        </tbody>
        <tfoot><tr><td>Total</td><td>₦{n(NAIRA_LATER)}</td><td>${n(DOLLARS_LATER)}</td></tr></tfoot>
      </table></div>
      <p>
        Counted in naira, they are ₦{n(NAIRA_LATER - NAIRA)} richer. Counted in dollars, they are ${n(DOLLARS - DOLLARS_LATER)} poorer.
        Both are true, and neither is about their savings: the dollars are worth more naira, and the naira are worth fewer dollars.
      </p>
      <p>
        Which total should they watch? The one in the currency they will spend in. School fees and rent in Lagos are paid
        in naira, so the naira total tells them what they can pay for at home. A plan to study or travel abroad is paid in
        dollars, so the dollar total tells them how close they are. Many families look at both, and that is the point:
        when the two disagree, the rate moved.
      </p>

      <h2>When you change money</h2>
      <p>
        When dollars become naira, or naira become dollars, write down both amounts: what left one account and what
        arrived in the other. The difference between what you got and what the day&apos;s rate says shows the real cost
        of changing, including any spread hidden in the rate. If you write down only one side, one of your accounts will
        never match its statement again.
      </p>

      <h2>How to do this in CountPanda</h2>
      <p>
        A notebook with a rate column does all of this if you keep it up. We make CountPanda, which is free, and there it
        works like this:
      </p>
      <ul>
        <li>Each account keeps its own currency: naira accounts in naira, the domiciliary account in dollars.</li>
        <li>Reports can show one total in naira, one total in dollars, or each amount as it was entered.</li>
        <li>
          Exchange rates come from a free daily feed. It is one public source, and it may not be the rate you can get.
          You can enter your own rate, and it is used instead from that day on.
        </li>
        <li>A currency transfer records what left one account and what arrived in the other, and any fee you paid.</li>
        <li>The Currency gains report shows how much each dollar balance has gained or lost in naira because of the rate alone.</li>
      </ul>
      <p>
        CountPanda does not connect to banks or mobile money, and it does not change money for you. You type entries in,
        or import a statement file. For more than two currencies, see{' '}
        <a href="/articles/one-net-worth-four-currencies/">One net worth, four currencies</a>.
      </p>

      <h2>Start with this month</h2>
      <p>
        Write down every account in its own currency, note today&apos;s rate and where it came from, and work out the
        total both ways. Next month, do the same with that month&apos;s rate, and compare the two pairs of totals.
      </p>
      <p className="article-note">
        Tunde, Ada, their balances and the rates are an example. This article is general information, not financial advice.
      </p>
    </>
  )
}
