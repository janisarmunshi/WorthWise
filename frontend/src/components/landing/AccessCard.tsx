/** An example business's people and what each may do in each project. */
export function AccessCard() {
  return (
    <figure className="rounded-2xl bg-white p-6 shadow-[0_24px_60px_-30px_rgba(14,59,57,0.45)] md:p-8" aria-label="Example: who can do what in each project of a family business">
      <figcaption className="text-sm text-[#5b6763]">An example family business, two projects</figcaption>
      <div className="mt-4 overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-[#e3ece7] text-left text-[#5b6763]">
              <th className="py-2 pr-3 font-medium">Person</th>
              <th className="py-2 pr-3 font-medium">Shop</th>
              <th className="py-2 font-medium">Warehouse</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#e3ece7]">
            {PEOPLE.map((p) => (
              <tr key={p.name}>
                <td className="py-3 pr-3"><div className="font-medium text-[#0E3B39]">{p.name}</div><div className="text-xs text-[#5b6763]">{p.role}</div></td>
                <td className="py-3 pr-3">{p.shop}</td>
                <td className="py-3">{p.warehouse}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-6 rounded-xl bg-[#0E3B39] p-5 text-white">
        <p className="text-sm text-white/80">Full amounts</p>
        <p className="landing-display mt-1 text-2xl font-bold text-[#E8C47C]">Owner and accountant only</p>
        <p className="mt-1 text-xs text-white/60">Everyone else sees only what you allow. Sample people and projects.</p>
      </div>
    </figure>
  )
}

const PEOPLE = [
  { name: 'Ayesha', role: 'Owner', shop: 'All access', warehouse: 'All access' },
  { name: 'Rahul', role: 'Editor', shop: 'Enter entries', warehouse: 'View only' },
  { name: 'Meera', role: 'Member', shop: 'Enter entries', warehouse: 'No access' },
  { name: 'Mrs Desai, accountant', role: 'Auditor', shop: 'Journal entries', warehouse: 'Journal entries' },
]
