/* The example family and all their figures are made up. If you change a figure, change the totals too: articles.test.ts adds them up. */
export const SENT = [
  { on: '3 March', pounds: 2000, cedis: 39000 },
  { on: '17 March', pounds: 1500, cedis: 29400 },
  { on: '31 March', pounds: 1000, cedis: 19400 },
]
export const SPENT = [
  { what: 'Cement and blocks', cedis: 34200 },
  { what: 'Iron rods, sand and stone', cedis: 21500 },
  { what: 'Mason and labourers', cedis: 18600 },
  { what: 'Transport', cedis: 3700 },
]
export const LEFT = 9800

const n = (v: number) => v.toLocaleString('en-GB')
const sum = (v: number[]) => v.reduce((a, b) => a + b, 0)

export function SendingMoneyHome() {
  return (
    <>
      <p>
        To keep track of money you send home for a building, write down three figures every time: what you sent, what
        arrived in cedis, and what it was spent on. Then check that what is left matches what your person on site is
        holding. Do it every week and a problem shows up while it is still small.
      </p>
      <p>
        That is the whole method. The rest of this article shows how to run it from London, Hamburg or New Jersey without
        turning every phone call into an argument.
      </p>

      <h2>Why the money gets hard to follow</h2>
      <p>
        Ghanaians abroad sent home{' '}
        <a href="https://www.graphic.com.gh/news/general-news/diaspora-remittances-hit-7-8bn-bog-urges-shift-into-investment.html">about $7.8 billion in 2025</a>,
        by the Bank of Ghana&apos;s count. Much of the difficulty for one family is ordinary. You think in pounds and the
        builder is paid in cedis. The rate changes between transfers. Receipts sit in a WhatsApp chat between birthday
        photos. And the same person who buys the cement may also be collecting money for school fees.
      </p>
      <p>
        So after a year you know roughly what you sent, but not what the house has cost. Often nobody has done anything
        wrong. There is just no record that both of you can look at.
      </p>

      <h2>Before the first bag of cement</h2>
      <p>Two papers matter more than any spreadsheet, so give each its own line in your plan.</p>
      <ul>
        <li>
          <strong>The land.</strong> The Lands Commission{' '}
          <a href="https://www.graphic.com.gh/news/general-news/lands-commission-may-block-registration-of-land-sales-by-unregistered-customary-owners.html">urges buyers to search its records</a>{' '}
          before paying the full price, to see whether the land is registered to someone else or to the state. Use a lawyer you chose yourself.
        </li>
        <li>
          <strong>The building permit.</strong> It comes from the assembly for the area. Accra&apos;s{' '}
          <a href="https://ama.gov.gh/doc/permitting-guidelines.pdf">guide to permits (PDF)</a> shows what one assembly asks
          for. Ask to see a photo of the permit itself, not only a receipt for the fee.
        </li>
      </ul>

      <h2>Keep the house money apart</h2>
      <p>
        If the building money and the family&apos;s living money share one mobile money wallet, the record will be very hard to add up.
        Ask the person at home to keep a separate account or wallet for the house. Send school fees, hospital bills and
        gifts another way, even when it means paying a second transfer fee.
      </p>

      <h2>Write down three figures, every time</h2>
      <p>
        Here is an example. Ama works in London. Her brother Kwame looks after the building in Accra. In March she sent
        money three times:
      </p>
      <div className="table-scroll"><table>
        <caption>What Ama sent, and what arrived</caption>
        <thead><tr><th scope="col">Date</th><th scope="col">Sent</th><th scope="col">Arrived</th></tr></thead>
        <tbody>
          {SENT.map((r) => <tr key={r.on}><td>{r.on}</td><td>£{n(r.pounds)}</td><td>GH₵{n(r.cedis)}</td></tr>)}
        </tbody>
        <tfoot><tr><td>Total</td><td>£{n(sum(SENT.map((r) => r.pounds)))}</td><td>GH₵{n(sum(SENT.map((r) => r.cedis)))}</td></tr></tfoot>
      </table></div>
      <p>
        Write the cedis that really arrived, not what a currency website says they should have been. The difference is
        the rate and the fees, and it is nobody&apos;s fault at the building site.
      </p>
      <p>Kwame sent a photo of each receipt, and the month looked like this:</p>
      <div className="table-scroll"><table>
        <caption>What Kwame spent</caption>
        <thead><tr><th scope="col">For</th><th scope="col">Amount</th></tr></thead>
        <tbody>{SPENT.map((r) => <tr key={r.what}><td>{r.what}</td><td>GH₵{n(r.cedis)}</td></tr>)}</tbody>
        <tfoot>
          <tr><td>Total spent</td><td>GH₵{n(sum(SPENT.map((r) => r.cedis)))}</td></tr>
          <tr><td>Should be left</td><td>GH₵{n(LEFT)}</td></tr>
        </tfoot>
      </table></div>
      <p>
        Now there is one easy question: &ldquo;Is there GH₵{n(LEFT)} in the house account?&rdquo; If yes, March is finished. If
        not, you are looking for one missing receipt from this month, not arguing about two years.
      </p>

      <h2>Pay by stage, not by phone call</h2>
      <p>
        Agree the stages with the builder before work starts: foundation, walls up to lintel, roofing, windows and doors,
        then plumbing, wiring and finishing. Put a price beside each one. Send the money for the next stage when you have
        seen the last one finished, on a video call where the camera walks around the whole building.
      </p>
      <p>
        Prices will move. When they do, change the plan and write down why. A stage that costs more than planned is
        normal. A stage that costs more and has no explanation is worth a call.
      </p>

      <h2>One message a week</h2>
      <p>Agree on a short message, sent on the same day each week. Copy this one:</p>
      <blockquote>
        <p>Money left from last week: GH₵…<br />Received this week: GH₵…<br />Spent this week: GH₵… (receipts below)<br />Money left now: GH₵…<br />Finished this week:<br />Needed next week:</p>
      </blockquote>
      <p>
        Say why you are asking. A clear record protects the person at home as much as you. When an uncle asks where the
        money went, Kwame has an answer too.
      </p>

      <h2>Where to keep the record</h2>
      <p>
        A notebook works if one person keeps it and photographs the page every week. A shared spreadsheet works if you are
        both comfortable with one. What matters is that both of you see the same figures.
      </p>
      <p>We make CountPanda, which is free, and this is how it handles a building:</p>
      <ul>
        <li>Make the house its own project, and invite the person at home to that project only. Your salary and savings stay out of their sight.</li>
        <li>Give each stage its own expense category, so a report shows what each one has cost so far.</li>
        <li>Record each transfer once: what left your account in pounds, the fee, and what arrived in cedis. If you send into the house project, the person at home sees the cedis that arrived, not the pounds you sent or your bank balance. Your total shows in the currency you think in.</li>
        <li>Attach the photo of the receipt to the entry, so it is not lost in a chat.</li>
      </ul>
      <p>
        CountPanda keeps records only. It does not send money, and it does not connect to your bank or mobile money, so
        someone has to type the entries in.
      </p>

      <h2>If you are already halfway</h2>
      <p>
        Don&apos;t try to rebuild three years of receipts. Agree one figure with the person at home: what is in the house
        account today. Start the three figures from there. For the past, your transfer app or bank can usually list what
        you sent, and that total is enough to know what the house has cost you up to now.
      </p>
      <p className="article-note">
        Ama, Kwame and their figures are an example. This article is general information, not legal or financial advice.
      </p>
    </>
  )
}
