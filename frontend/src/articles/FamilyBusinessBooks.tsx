/* The example family business and all figures are made up. If you change a figure, change the totals too: articles.test.ts adds them up. */
export const SHOP = { sales: 60000, goods: 38000, costs: 4000 } // one month, in cedis
export const WAREHOUSE = { rent: 3000, guard: 1200, transport: 1800 }
export const TAKEN_HOME = 8000

const n = (v: number) => v.toLocaleString('en-GB')
const sum = (o: Record<string, number>) => Object.values(o).reduce((a, b) => a + b, 0)
export const SHOP_PROFIT = SHOP.sales - SHOP.goods - SHOP.costs
export const WAREHOUSE_COST = sum(WAREHOUSE)
export const BUSINESS_PROFIT = SHOP_PROFIT - WAREHOUSE_COST
export const LEFT_IN_BUSINESS = BUSINESS_PROFIT - TAKEN_HOME

export function FamilyBusinessBooks() {
  return (
    <>
      <p>
        A family business needs separate books for each part of the business and for the family itself. Keep the shop,
        the warehouse and the household apart. Record money that moves between them as money moving, not as spending.
        Let each person see only the part they run. Then you can tell whether the business makes money, and the family
        can see what it really takes home.
      </p>
      <p>
        It sounds like extra work. It is less work than the argument that comes when nobody can say whether the shop is
        doing well or just paying the family&apos;s bills.
      </p>

      <h2>Why one pot hides the truth</h2>
      <p>
        When the shop&apos;s takings, the warehouse rent, the school fees and the market shopping all come out of one drawer
        or one account, every question gets the same answer: &ldquo;there is money&rdquo; or &ldquo;there is no money&rdquo;.
        You cannot see that the warehouse costs more than it saves, or that the shop made a good profit and the family
        spent all of it, or that one branch carries the other.
      </p>
      <p>
        Separate books do not need separate bank accounts, although they help. They need each payment written down
        against the part of the business it belongs to.
      </p>

      <h2>Three rules</h2>
      <ol>
        <li>
          <strong>One book for each part.</strong> The shop, the warehouse, a second branch, a rented property, and the
          household: each gets its own record of what comes in and what goes out.
        </li>
        <li>
          <strong>Money moving is not spending.</strong> When the family takes money from the shop for the house, the shop
          has not spent it on anything. Write it in the shop&apos;s book as money taken by the owner, and in the household
          book as money received from the shop. The same goes for one branch lending to another.
        </li>
        <li>
          <strong>Each person sees what they run.</strong> The shop manager enters the shop&apos;s sales and does not need
          the household book. The accountant needs the business reports, not the family&apos;s.
        </li>
      </ol>

      <h2>An example</h2>
      <p>
        Here is an example. The Owusu family runs a building-materials shop in Kumasi, with a small warehouse behind the
        market. This is one month, in round figures:
      </p>
      <div className="table-scroll"><table>
        <caption>Owusu Building Supplies, one month</caption>
        <thead><tr><th scope="col">Line</th><th scope="col">Amount</th></tr></thead>
        <tbody>
          <tr><td>Shop sales</td><td>GH₵{n(SHOP.sales)}</td></tr>
          <tr><td>Goods bought for resale</td><td>−GH₵{n(SHOP.goods)}</td></tr>
          <tr><td>Shop costs (staff, power, phone)</td><td>−GH₵{n(SHOP.costs)}</td></tr>
          <tr><td>Warehouse rent</td><td>−GH₵{n(WAREHOUSE.rent)}</td></tr>
          <tr><td>Warehouse guard</td><td>−GH₵{n(WAREHOUSE.guard)}</td></tr>
          <tr><td>Transport, warehouse to shop</td><td>−GH₵{n(WAREHOUSE.transport)}</td></tr>
        </tbody>
        <tfoot><tr><td>Business profit</td><td>GH₵{n(BUSINESS_PROFIT)}</td></tr></tfoot>
      </table></div>
      <p>
        On its own the shop made GH₵{n(SHOP_PROFIT)}. The warehouse cost GH₵{n(WAREHOUSE_COST)}, so the business as a whole made
        GH₵{n(BUSINESS_PROFIT)}. That is a question worth asking: would a delivery arrangement with the supplier cost less than
        GH₵{n(WAREHOUSE_COST)} a month? Without separate books, the warehouse is invisible inside &ldquo;shop expenses&rdquo;.
      </p>
      <p>
        The family took GH₵{n(TAKEN_HOME)} home this month. In one pot, that would look like GH₵{n(TAKEN_HOME)} of shop costs, and
        the shop would seem to make only GH₵{n(LEFT_IN_BUSINESS)}. Kept apart, it is clear: the business made GH₵{n(BUSINESS_PROFIT)},
        the family took GH₵{n(TAKEN_HOME)} of it, and GH₵{n(LEFT_IN_BUSINESS)} stayed in the business for next month&apos;s stock.
      </p>

      <h2>Who sees what</h2>
      <p>Think about each person, not each title:</p>
      <ul>
        <li><strong>The owners</strong> see everything, including the household.</li>
        <li><strong>A shop manager</strong> enters sales and shop costs, and sees the shop&apos;s book only.</li>
        <li><strong>A grown child</strong> learning the business might view the reports without entering anything.</li>
        <li><strong>The accountant</strong> sees the business reports and adjusts them, without handling the cash.</li>
      </ul>
      <p>
        Writing this down once saves hard conversations later, especially when a second generation joins, or a
        brother-in-law starts helping at the counter.
      </p>

      <h2>How to do this in CountPanda</h2>
      <p>
        A ruled book for each part of the business, kept in the right drawer, does the job. We make CountPanda, which is
        free, and there it works like this:
      </p>
      <ul>
        <li>Each part of the business, and the household, is a project of its own, with its own reports, or all of them side by side.</li>
        <li>
          You invite people by email and choose their role (owner, admin, editor, member, viewer, auditor, or roles you
          define), and for each project whether they have no access, view only, or can enter.
        </li>
        <li>An accountant can see the reports and post adjusting journals; anything on a cash or bank account is refused.</li>
        <li>You can import bank statement files and tick entries off against the bank balance.</li>
        <li>The activity log shows who entered, corrected or voided what, and when.</li>
      </ul>
      <p>
        CountPanda is bookkeeping, not a shop system. It does not make invoices, track stock or run payroll, and it does not
        file taxes. It does not connect to banks or mobile money: you type entries in, or import a statement file.
      </p>

      <h2>Start with the family&apos;s share</h2>
      <p>
        The quickest win is rule two. For one month, write down every time money goes from the business to the family, as
        money taken, not as a cost. At the end of the month you will know what the business made and what the family took,
        and those are two different numbers.
      </p>
      <p className="article-note">
        The Owusu family and their figures are an example. This article is general information, not financial, tax or legal advice.
      </p>
    </>
  )
}
