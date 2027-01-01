/* The example family and all their figures are made up. If you change a figure, change the totals too: articles.test.ts adds them up. */
export const HOME = [
  { what: 'Rent', plan: 1200, spent: 1200 },
  { what: 'Childcare', plan: 640, spent: 640 },
  { what: 'Food', plan: 480, spent: 535 },
  { what: 'Energy, water, internet', plan: 260, spent: 248 },
  { what: 'Transport', plan: 220, spent: 197 },
]
export const SHARES = [
  { who: 'Daniel', pay: 2700, share: 1680 },
  { who: 'Grace', pay: 1800, share: 1120 },
]

const n = (v: number) => v.toLocaleString('en-GB')
const sum = (v: number[]) => v.reduce((a, b) => a + b, 0)
const PLAN = sum(HOME.map((r) => r.plan))
const SPENT = sum(HOME.map((r) => r.spent))

export function FamilyBudget() {
  return (
    <>
      <p>
        You can run a family budget together without showing each other every account. Put the money that belongs to the
        home in one place, let everyone who runs the home see it, and leave personal money out of it. What you share is
        the household, not your whole bank statement.
      </p>
      <p>
        It works for a couple who keep separate accounts, for grown children helping their parents, and for brothers and
        sisters paying a bill together.
      </p>

      <h2>Decide what is shared before you share it</h2>
      <p>Most arguments start with a surprise, so sort your money into three groups together:</p>
      <ul>
        <li><strong>Ours.</strong> Rent, food, school, power, the family car. Everyone who runs the home sees every entry.</li>
        <li><strong>Mine and yours.</strong> Pocket money, gifts, a personal hobby. Nobody has to explain it.</li>
        <li>
          <strong>Private, but known about.</strong> Money you send to your parents, an old debt, savings of your own. The
          other person knows it exists and roughly how big it is, without seeing each entry.
        </li>
      </ul>
      <p>
        The third group matters most. Privacy is agreed between you. A debt that the family will have to pay one day is
        not a private matter, so say it out loud, even if you keep the details to yourself.
      </p>

      <h2>Agree what each person puts in</h2>
      <p>
        Half each is simple, and fair when you earn about the same. When you don&apos;t, many couples share the bills in
        proportion to pay. Here is an example. Daniel brings home £{n(SHARES[0].pay)} a month and Grace £{n(SHARES[1].pay)}.
        Of every £10 that comes in, he earns £6 and she earns £4. The home costs £{n(PLAN)} a month, so they divide it the same way:
      </p>
      <div className="table-scroll"><table>
        <caption>What each person puts in</caption>
        <thead><tr><th scope="col">Who</th><th scope="col">Pay</th><th scope="col">Into the home</th></tr></thead>
        <tbody>{SHARES.map((r) => <tr key={r.who}><td>{r.who}</td><td>£{n(r.pay)}</td><td>£{n(r.share)}</td></tr>)}</tbody>
        <tfoot><tr><td>Total</td><td>£{n(sum(SHARES.map((r) => r.pay)))}</td><td>£{n(sum(SHARES.map((r) => r.share)))}</td></tr></tfoot>
      </table></div>
      <p>
        What is left after that is personal. If you would rather not say what you earn, skip the pay column and agree the
        two amounts. The budget only needs to know what goes in.
      </p>

      <h2>Look at one page, once a month</h2>
      <p>Write a limit beside each shared cost, and at the end of the month write what was really spent:</p>
      <div className="table-scroll"><table>
        <caption>Daniel and Grace&apos;s home, one month</caption>
        <thead><tr><th scope="col">For</th><th scope="col">Limit</th><th scope="col">Spent</th></tr></thead>
        <tbody>{HOME.map((r) => <tr key={r.what}><td>{r.what}</td><td>£{n(r.plan)}</td><td>£{n(r.spent)}</td></tr>)}</tbody>
        <tfoot><tr><td>Total</td><td>£{n(PLAN)}</td><td>£{n(SPENT)}</td></tr></tfoot>
      </table></div>
      <p>
        They went £{n(SPENT - PLAN)} over. Food cost £55 more than planned, and energy and transport gave £35 back. That is a
        ten-minute talk about food, with nobody asking about the shoes Grace bought from her own money.
      </p>
      <p>Four questions are enough for the ten minutes:</p>
      <ol>
        <li>What cost more than we planned, and will it happen again?</li>
        <li>What is coming next month that is not in the list?</li>
        <li>Does either of us need to change what we put in?</li>
        <li>Is there anything the other person should know about?</li>
      </ol>

      <h2>When more of the family is involved</h2>
      <p>
        Give each shared purpose its own page. Your brother needs to see the money for your mother&apos;s hospital bills.
        He doesn&apos;t need to see your rent. One page for each purpose also makes it easy to stop: when the bills are paid, close the page.
      </p>
      <p>
        Decide who may write and who only reads. One or two people adding entries is usually plenty. Everyone else can
        look whenever they like, so nobody has to ask.
      </p>

      <h2>How to do this in CountPanda</h2>
      <p>
        A shared notebook or spreadsheet can do all of this, if you keep the personal things in a different file. We make
        CountPanda, which is free, and there it works like this:
      </p>
      <ul>
        <li>Make a project called Home, and put the shared bills in it. Keep your own money in a separate project.</li>
        <li>
          Invite each person by email and choose what they can do in each project: no access, view only, or enter
          entries. Someone invited only to Home cannot open your other projects or the entries in them.
        </li>
        <li>
          A bank account you use only in your own project does not appear in their list. If you pay a Home bill from an
          account, they see its name and the Home payments, but not your other payments or your full balance.
        </li>
        <li>Set the limits on the Home project, and everyone in it sees the same limits and the same spending.</li>
      </ul>
      <p>Three things to know before you invite anyone:</p>
      <ul>
        <li>
          The owner of the books, and anyone made an admin, sees every project. If you both want a private side, one of
          you keeps Home and invites the other, who keeps personal money in their own CountPanda. Everyone gets their
          own books when they sign up.
        </li>
        <li>
          The names of your spending and income categories, and of the people and shops you pay, are shown only to people
          who can open a project where they are used. Names nobody has used yet, and templates you make for every project,
          are seen by everyone you invite.
        </li>
        <li>CountPanda does not connect to your bank. You type the entries in, or import a statement file.</li>
      </ul>

      <h2>Start with one bill</h2>
      <p>
        You don&apos;t have to plan the whole house this weekend. Choose the shared cost you talk about most, often food,
        and keep only that one together for a month. If it makes the talk easier, add the next one.
      </p>
      <p className="article-note">
        Daniel, Grace and their figures are an example. This article is general information, not financial advice.
      </p>
    </>
  )
}
