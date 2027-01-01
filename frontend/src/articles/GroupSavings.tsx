/* The example group and all figures are made up. If you change a figure, change the totals too: articles.test.ts checks them. */
export const MEMBERS = ['Abena', 'Kojo', 'Esi', 'Yaw', 'Efua', 'Kwesi'] as const
export const SHARE = 500 // cedis each member pays every month
export const POT = MEMBERS.length * SHARE // what one member receives in their month
export const MONTH = [
  { who: 'Abena', paid: 500, on: '1 Mar' },
  { who: 'Kojo', paid: 500, on: '1 Mar' },
  { who: 'Esi', paid: 500, on: '2 Mar' },
  { who: 'Yaw', paid: 300, on: '3 Mar' },
  { who: 'Efua', paid: 500, on: '3 Mar' },
  { who: 'Kwesi', paid: 500, on: '5 Mar' },
] as const
export const COLLECTED = MONTH.reduce((t, r) => t + r.paid, 0)

const n = (v: number) => v.toLocaleString('en-GB')

export function GroupSavings() {
  return (
    <>
      <p>
        A susu, ajo or esusu group stays together for as long as everyone trusts the record. The record that earns that
        trust is simple: every payment written down the day it happens, by one named person, where every member can see
        it, and never rubbed out, only corrected in the open.
      </p>
      <p>
        Most groups that break up do not break because someone stole. They break because two people remember the same
        month differently, and there is nothing to look at that settles it.
      </p>

      <h2>What the record must show</h2>
      <p>For a group where each member pays in and one member collects each round, four things are enough:</p>
      <ol>
        <li><strong>Who paid, how much, and on what day.</strong> One line for every payment, even a part payment.</li>
        <li><strong>Who collected, and when.</strong> One line for every payout.</li>
        <li><strong>Whose turn is next.</strong> The order of collection, agreed at the start and written down.</li>
        <li><strong>What is still owed.</strong> Anyone who paid less than their share, and how much is left.</li>
      </ol>
      <p>
        If the group keeps its money in a bank or mobile money account, the record should also match that balance at the
        end of each round. If the money is held in cash by the leader, the record is the only proof there is, which is
        why it matters even more.
      </p>

      <h2>Rules that keep it fair</h2>
      <ul>
        <li><strong>One or two people write, everyone can read.</strong> Fewer writers means fewer mistakes, and readers keep the writers honest.</li>
        <li><strong>Write it the same day.</strong> A payment written down a week later is a payment someone will argue about.</li>
        <li><strong>Never delete; correct.</strong> If an entry is wrong, mark it as corrected and write the right one, so everyone sees what changed and who changed it.</li>
        <li><strong>Keep the proof.</strong> A photo of the mobile money message or the bank slip, kept with the entry.</li>
        <li><strong>Read it out, or send it round.</strong> At every meeting, or once a month, everyone sees the same page.</li>
      </ul>

      <h2>An example</h2>
      <p>
        Here is an example. Six colleagues in Kumasi run a monthly susu. Each pays GH₵{SHARE} at the start of the month,
        and one of them collects GH₵{n(POT)}. This month it is Esi&apos;s turn. The treasurer, Kojo, writes each payment as it
        arrives:
      </p>
      <div className="table-scroll"><table>
        <caption>The group&apos;s March record</caption>
        <thead><tr><th scope="col">Member</th><th scope="col">Paid</th><th scope="col">On</th></tr></thead>
        <tbody>{MONTH.map((r) => <tr key={r.who}><td>{r.who}</td><td>GH₵{n(r.paid)}</td><td>{r.on}</td></tr>)}</tbody>
        <tfoot><tr><td>Collected</td><td>GH₵{n(COLLECTED)}</td><td></td></tr></tfoot>
      </table></div>
      <p>
        The pot should be GH₵{n(POT)}, and GH₵{n(COLLECTED)} came in. The record shows exactly why: Yaw paid GH₵300 of his
        GH₵{SHARE}, so he owes GH₵{n(SHARE - 300)}. Nobody has to remember it or accuse anyone. The group decides, as its rules
        say, whether Esi collects GH₵{n(COLLECTED)} now and the rest when Yaw pays, or waits for the full pot.
      </p>
      <p>
        Either way, there are two more lines to write: the payout to Esi, and Yaw&apos;s GH₵{n(SHARE - 300)} when it comes. At the
        end of the round, every member has paid GH₵{n(SHARE * MEMBERS.length)} in total and collected GH₵{n(POT)} once, and the record shows it.
      </p>

      <h2>When a member leaves or a round ends</h2>
      <p>
        Agree at the start what happens if someone leaves early, and write it down with the members&apos; names. A member who
        has already collected owes the group the rest of their payments. A member who has not collected is owed back what
        they put in. With a clear record, that is a sum, not an argument.
      </p>
      <p>
        When a round ends, close it: one line saying the round is finished and everyone is square, or listing what is still
        owed. Start the next round on a fresh page.
      </p>

      <h2>Keeping the record in CountPanda</h2>
      <p>
        CountPanda has no special susu or ajo feature, and it does not collect or hold anyone&apos;s money. What it does well
        is keep a shared record that everyone can see and nobody can quietly change. We make it, it is free, and a group can
        use it like this:
      </p>
      <ul>
        <li>Make a project for the group, with an account for wherever the money is kept: cash with the treasurer, a bank account or a mobile money wallet.</li>
        <li>Record each payment in as an entry with the member&apos;s name, and each payout the same way.</li>
        <li>
          Invite each member by email with view-only access to that project, and one or two treasurers who can enter. Each
          member needs their own free CountPanda sign-in. They see the group&apos;s project, not your other books.
        </li>
        <li>Attach a photo of the mobile money message or the bank slip to the entry.</li>
        <li>
          Entries are never silently deleted: a mistake is voided or corrected, and the activity log shows who entered,
          corrected or voided what, and when.
        </li>
      </ul>
      <p>
        It does not connect to mobile money or banks, so the treasurer types each payment in. Whose turn comes next stays in
        the group&apos;s own agreement; the record shows who has collected so far.
      </p>

      <h2>Start with this round</h2>
      <p>
        Pick the treasurer, write down the order of collection, and record every payment of this round on one page everyone
        can see. By the end of the round, the record will have settled at least one question before anyone had to ask it.
      </p>
      <p className="article-note">
        The group, its members and the figures are an example. This article is general information, not financial or legal advice.
      </p>
    </>
  )
}
