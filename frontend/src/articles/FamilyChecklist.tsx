/* The example family and all their figures are made up. If you change a figure, change the totals too: articles.test.ts adds them up. */
export const RAVI = [
  { what: 'Flat in Pune', kind: 'own', amount: 6000000, note: 'In both names; papers in the steel cupboard' },
  { what: 'Savings account, Pune', kind: 'own', amount: 300000, note: 'Joint with Meena' },
  { what: 'Fixed deposit, matures 15 March 2027', kind: 'own', amount: 500000, note: 'Meena is the bank nominee' },
  { what: 'Mutual funds, three folios', kind: 'own', amount: 800000, note: 'No nominee on one folio' },
  { what: 'Money lent to his cousin', kind: 'own', amount: 100000, note: 'Due back in June, no paper' },
  { what: 'Home loan', kind: 'owe', amount: 2000000, note: 'Monthly payment from the Pune account' },
] as const
export const COVER = 5000000 // life insurance: paid out only if he dies, so it is not part of what he owns today

const inr = (v: number) => `₹${v.toLocaleString('en-IN')}`
export const OWN = RAVI.filter((r) => r.kind === 'own').reduce((t, r) => t + r.amount, 0)
export const OWE = RAVI.filter((r) => r.kind === 'owe').reduce((t, r) => t + r.amount, 0)

export function FamilyChecklist() {
  return (
    <>
      <p>
        Your family should know four things about your money: what you have, where it is, what you owe, and who to call.
        Not the passwords, not every entry. A list of bank accounts and investments for your family, kept up to date
        and kept where they can find it, is the single most useful thing you can leave them.
      </p>
      <p>
        Below is a checklist to fill in, an example of a filled-in list, and the mistakes that leave families searching
        for months.
      </p>

      <h2>Why a list matters more than you think</h2>
      <p>
        When someone dies or falls seriously ill, the family rarely loses money because nobody was entitled to it. They
        lose it because nobody knew it existed. A fixed deposit at a bank branch in another city, a mutual fund folio
        opened ten years ago, money lent to a friend with nothing written down: if no one knows, no one asks.
      </p>
      <p>
        This is worst when the money is spread across countries. A salary in Dubai, a flat in Pune, savings in two banks
        and a policy taken out by a parent. The person who knows all of it is often the only one.
      </p>

      <h2>The checklist</h2>
      <p>Go through each group and write one line for everything you have. For each line, note where it is, roughly how much, and who to contact.</p>
      <ul>
        <li><strong>Bank accounts.</strong> Bank, branch or city, type of account, whether it is joint, and who is the nominee or joint holder.</li>
        <li><strong>Deposits.</strong> Fixed and recurring deposits, with their maturity dates. These are the easiest to forget.</li>
        <li><strong>Investments.</strong> Shares and demat accounts, mutual fund folios, provident fund and pension accounts, gold, bonds.</li>
        <li><strong>Insurance.</strong> Life and health policies: the insurer, the policy number, and who is named on it.</li>
        <li><strong>Property and land.</strong> What and where, whose name it is in, and where the papers are kept.</li>
        <li><strong>What you owe.</strong> Home loan, car loan, credit cards, money borrowed from family.</li>
        <li><strong>What you are owed.</strong> Money you lent, rent due to you, deposits you paid. Write down who, how much and when.</li>
        <li><strong>Regular payments.</strong> Loan instalments, school fees, insurance premiums, money you send to parents.</li>
        <li><strong>People.</strong> Your accountant, lawyer, bank relationship manager, employer&apos;s HR, and anyone who helps with the property.</li>
        <li><strong>Documents.</strong> Where the originals are: a will if you have one, property papers, policy documents.</li>
      </ul>
      <p>
        Do not write passwords, PINs or full card numbers on the list. Write where they are kept and who can reach them.
        A list that anyone can read should not open anything by itself.
      </p>

      <h2>An example</h2>
      <p>
        Here is an example. Ravi works in Dubai, and his wife Meena lives in Pune with their daughter. This is the list he
        wrote in one evening:
      </p>
      <div className="table-scroll"><table>
        <caption>Ravi&apos;s list</caption>
        <thead><tr><th scope="col">What</th><th scope="col">Roughly</th><th scope="col" className="text-cell">Note</th></tr></thead>
        <tbody>
          {RAVI.map((r) => <tr key={r.what}><td>{r.what}</td><td>{r.kind === 'owe' ? `owes ${inr(r.amount)}` : inr(r.amount)}</td><td className="text-cell">{r.note}</td></tr>)}
          <tr><td>Life insurance</td><td>cover {inr(COVER)}</td><td className="text-cell">Policy papers with the flat papers</td></tr>
        </tbody>
      </table></div>
      <p>
        Without the insurance cover, which pays only if he dies, Ravi owns about {inr(OWN)} and owes {inr(OWE)}. Writing
        it down showed him three things he had not noticed. One mutual fund folio has no nominee. The loan to his cousin
        exists only in two people&apos;s memories. And Meena did not know the fixed deposit existed, although she is its nominee.
      </p>
      <p>
        That last one is common. Being named as a nominee does not mean anyone tells you the account exists. Usually you
        find out only if the person who opened it told you, or left a list.
      </p>

      <h2>Mistakes that cost families months</h2>
      <ul>
        <li><strong>One copy, hidden.</strong> A list nobody can find is no list. Tell at least one person where it is.</li>
        <li><strong>Written once.</strong> Accounts change. Look at it every year, or whenever you open or close something.</li>
        <li><strong>Only in your head, or only on your phone.</strong> The phone is locked, and so are you.</li>
        <li>
          <strong>Nominees and joint holders never checked.</strong> Each bank, insurer and fund keeps its own record of
          who it should deal with. Look at each one, and make sure it is current.
        </li>
        <li><strong>Treating the list as a will.</strong> It shows what exists. Who inherits it is a separate question, decided by a will and the law where you live.</li>
      </ul>

      <h2>How to do this in CountPanda</h2>
      <p>
        A notebook or a spreadsheet works, if someone knows where it is. We make CountPanda, which is free, and the list
        can live there instead:
      </p>
      <ul>
        <li>Every account is in your books with its balance, in its own currency, whether it is a bank in Pune or in Dubai.</li>
        <li>Deposits remember their maturity dates, loans their instalments, and money lent who owes it and when.</li>
        <li>The vault keeps sensitive details, such as account and policy numbers, apart from the books.</li>
        <li>
          You can name a nominee. Until anything happens they see nothing. If they ask for access, you are emailed and
          can refuse. If you don&apos;t refuse within a waiting period you choose, 1, 7, 14 or 30 days, they can see your
          books, read only. They cannot change anything, and every vault item they open is written to the activity log.
        </li>
        <li>You can also let the request start by itself if you stop signing in for a time you choose. Signing in cancels it.</li>
      </ul>
      <p>
        A CountPanda nominee is not a bank nomination and not a will. It hands over sight of your books, not the money
        in them. Keep the nominees at your banks, insurers and funds up to date as well.
      </p>

      <h2>Start with ten minutes</h2>
      <p>
        You don&apos;t need every number tonight. Write the names of every bank, deposit, policy and loan you can remember,
        one line each. Tell one person where the list is. The amounts can come next week.
      </p>
      <p className="article-note">
        Ravi, Meena and their figures are an example. This article is general information, not financial or legal advice.
      </p>
    </>
  )
}
