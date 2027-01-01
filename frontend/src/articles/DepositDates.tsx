/* The example family, their deposits and all figures are made up. If you change a figure, change the totals too:
   articles.test.ts checks them, and that the list is in date order. */
export const DEPOSITS = [
  { what: 'FD, savings bank in Pune', put: 200000, matures: '2027-02-10', plan: 'Pay into the Pune savings account' },
  { what: 'NRE FD, bank in Mumbai', put: 500000, matures: '2027-04-02', plan: 'Renew for a year, if the rate is still fair' },
  { what: 'RD, ₹10,000 a month for 24 months', put: 240000, matures: '2027-07-01', plan: 'Pay out; it is the school fee for August' },
  { what: 'FD in Amma\'s name, Nashik', put: 300000, matures: '2027-09-18', plan: 'Amma decides; Sunil reminds her' },
] as const
export const PUT_IN = DEPOSITS.reduce((t, d) => t + d.put, 0)

const inr = (v: number) => `₹${v.toLocaleString('en-IN')}`
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const day = (iso: string) => { const [y, m, d] = iso.split('-').map(Number); return `${d} ${MONTHS[m - 1]} ${y}` }

export function DepositDates() {
  return (
    <>
      <p>
        To never miss an FD or RD maturity date, keep every deposit on one list sorted by maturity date, decide what
        should happen to each one before it matures, and set two reminders for each: a month before, to decide, and on
        the day, to check the money arrived. That is the whole method. The rest of this article is how to make it stick.
      </p>
      <p>
        It matters most when deposits are spread over several banks and cities, or when you live abroad and cannot drop
        into the branch.
      </p>

      <h2>Why maturity dates get missed</h2>
      <p>
        A fixed deposit is easy to open and easy to forget: nothing happens for a year, or five. Then one day it matures,
        and one of three things happens. The money is paid into an account, where it may sit earning very little. The
        deposit renews by itself, at whatever rate the bank offers that day, which may be lower than you could get
        elsewhere. Or, if the instruction was never clear, it waits at the bank until someone asks.
      </p>
      <p>
        None of these loses the money. What they lose is the decision: you meant to move it, use it, or put it somewhere
        better, and the date went past. Recurring deposits add one more risk: each month&apos;s instalment comes out of an
        account, and if that account runs short, the instalment can be missed.
      </p>

      <h2>One list, in date order</h2>
      <p>For each deposit, write five things on one line:</p>
      <ol>
        <li>The bank and branch, and the deposit number.</li>
        <li>How much went in. For an RD, the monthly amount and how many months.</li>
        <li>The maturity date.</li>
        <li>What the bank will do at maturity if you say nothing: pay out or renew. It is on the receipt or in the bank&apos;s app.</li>
        <li>What you want to happen.</li>
      </ol>
      <p>
        Then sort the list by maturity date, soonest first. A list sorted by bank tells you where your money is. A list
        sorted by date tells you what to do next, and that is the one you need.
      </p>

      <h2>An example</h2>
      <p>
        Here is an example. Sunil works in Abu Dhabi, Priya teaches in Bengaluru, and Sunil looks after one deposit for
        his mother. Their list:
      </p>
      <div className="table-scroll"><table>
        <caption>Sunil and Priya&apos;s deposits, soonest first</caption>
        <thead><tr><th scope="col">Deposit, and the plan</th><th scope="col">Put in</th><th scope="col">Matures</th></tr></thead>
        <tbody>
          {DEPOSITS.map((d) => <tr key={d.what}><td><strong>{d.what}</strong><br />{d.plan}</td><td>{inr(d.put)}</td><td>{day(d.matures)}</td></tr>)}
        </tbody>
        <tfoot><tr><td>Total put in</td><td>{inr(PUT_IN)}</td><td></td></tr></tfoot>
      </table></div>
      <p>
        Four deposits, four dates in one year. Without the list, the February one is already a risk: it is the smallest
        and the oldest, and neither of them remembered it until they wrote it down. With the list, Priya knows that in
        early January she needs to decide about February, and Sunil knows that August&apos;s school fee depends on the RD
        paying out on time.
      </p>

      <h2>Two reminders for every deposit</h2>
      <ul>
        <li>
          <strong>A month before: decide.</strong> Renew, pay out, or move? Compare the rate on offer then, and give the
          bank your instruction while there is time.
        </li>
        <li>
          <strong>On the day: check.</strong> Did the money arrive where you expected, or did the deposit renew? Note the
          real amount the bank paid, interest included, after any tax deducted at source.
        </li>
      </ul>
      <p>
        If you live abroad, add the time it takes to reach your bank: a branch visit that needs a family member, a form
        to sign and post, a call during Indian banking hours. A month is not too early.
      </p>

      <h2>Keep it current</h2>
      <p>
        Every time a deposit matures, update its line on the same day: cross it out, or write the new maturity date if it
        renewed. Every time you open one, add it before you file the receipt. A list that is right today is worth more
        than a perfect one from last year.
      </p>
      <p>
        Tell one person at home where the list is. A deposit is part of what your family should know about, and the
        maturity date is exactly when someone may need to act.
      </p>

      <h2>How to do this in CountPanda</h2>
      <p>
        A diary or a spreadsheet with dates works if you look at it. We make CountPanda, which is free, and there it works
        like this:
      </p>
      <ul>
        <li>
          Each FD or RD keeps its bank, deposit number, start date, rate, compounding and maturity date, and whether the
          interest stays in the deposit or is paid out monthly or quarterly.
        </li>
        <li>It shows what you put in and an estimate of what each deposit is worth today, marked as an estimate.</li>
        <li>RD instalments record themselves on their due date, from the account you choose.</li>
        <li>
          The morning email lists maturities 1, 3 or 7 days ahead, as you choose. A maturity or interest waiting for
          you stays on the list every morning until you confirm it. The dashboard shows everything coming up in the next 30 days.
        </li>
        <li>
          At maturity you confirm the amount the bank really paid, with a box for tax deducted, then record whether it
          was paid out or renewed. A deposit you already have can start from today&apos;s passbook balance.
        </li>
      </ul>
      <p>
        CountPanda does not connect to your bank, and it cannot renew or close a deposit for you. It reminds you and
        keeps the record; the instruction to the bank is still yours to give.
      </p>

      <h2>Start with the next one</h2>
      <p>
        Find the deposit that matures soonest, and put two dates in your calendar: a month before, and the day. Then add
        the others, one receipt at a time.
      </p>
      <p className="article-note">
        Sunil, Priya and their deposits are an example. This article is general information, not financial or tax advice.
      </p>
    </>
  )
}
