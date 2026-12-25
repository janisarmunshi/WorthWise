import type { CountrySet } from './countries'

/** An example business's people and what each may do in each project, with the country's sample family. */
export function AccessCard({ set }: { set: CountrySet }) {
  const b = set.business
  const people = [
    { name: b.owner, role: 'Owner', shop: 'All access', warehouse: 'All access' },
    { name: b.staff, role: 'Member', shop: 'Enter sales and spending', warehouse: 'No access' },
    { name: `${b.accountant}, accountant`, role: 'Auditor', shop: 'Adjusting journals', warehouse: 'Adjusting journals' },
  ]
  return (
    <figure className="rounded-2xl bg-[#FFFFFF] p-6 shadow-[0_24px_60px_-30px_rgba(43,29,22,0.45)] md:p-8" aria-label="Example: who can do what in each project of a family business">
      <figcaption className="text-sm text-[#4A5550]">An example family business, two projects</figcaption>
      <div className="mt-4 overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-[#D5E5DB] text-left text-[#4A5550]">
              <th className="py-2 pr-3 font-medium">Person</th>
              <th className="py-2 pr-3 font-medium">{b.shop}</th>
              <th className="py-2 font-medium">{b.warehouse}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#D5E5DB]">
            {people.map((p) => (
              <tr key={p.name}>
                <td className="py-3 pr-3"><div className="font-medium text-[#1A1A1A]">{p.name}</div><div className="text-xs text-[#4A5550]">{p.role}</div></td>
                <td className="py-3 pr-3">{p.shop}</td>
                <td className="py-3">{p.warehouse}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-6 rounded-xl bg-[#1A1A1A] p-5 text-[#F4FBF6]">
        <p className="text-sm text-[#F4FBF6]/80">Full amounts</p>
        <p className="landing-display mt-1 text-2xl text-[#FFB627]">Owner and accountant only</p>
        <p className="mt-1 text-xs text-[#F4FBF6]/60">Everyone else sees only what you allow. Sample people and projects.</p>
      </div>
    </figure>
  )
}
