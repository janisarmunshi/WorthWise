import { Download, History, Receipt, UserCheck, Vault } from 'lucide-react'
import type { ReactNode } from 'react'
import links from './content.json'
import type { CountrySet } from './countries'
import { familyFeatures } from './familyFeatures'

const H2 = ({ children }: { children: ReactNode }) => (
  <h2 className="landing-display max-w-2xl text-3xl text-[#2B1D16] md:text-[2.6rem] md:leading-tight">{children}</h2>
)

/** The free promise, straight after the opening: the best reason to try it, said early. */
export function FreeBand() {
  return (
    <section className="bg-[#F7F2EA]">
      <div className="mx-auto grid max-w-6xl gap-10 px-5 py-16 md:px-8 md:py-20 lg:grid-cols-[minmax(0,0.8fr)_minmax(0,1.6fr)] lg:gap-16">
        <H2>Free, and staying that way</H2>
        <div>
          <dl className="landing-ledger">
            {PROMISES.map((pr) => (
              <div key={pr.title} className="grid gap-1 py-5 sm:grid-cols-[13rem_minmax(0,1fr)] sm:gap-8">
                <dt className="font-semibold text-[#2B1D16]">{pr.title}</dt>
                <dd className="leading-relaxed">{pr.text}</dd>
              </div>
            ))}
          </dl>
          {links.contribute_url && (
            <div className="mt-6 flex flex-wrap items-center gap-4">
              <a href={links.contribute_url} {...(links.contribute_url.startsWith('mailto:') ? {} : { target: '_blank', rel: 'noreferrer' })}
                className="landing-focus inline-block rounded-[3px] border border-[#8A6A12] px-5 py-3 font-medium text-[#6B4F10] hover:bg-[#8A6A12]/10">
                Contribute to WorthWise
              </a>
              {links.contribute_url.startsWith('mailto:') && (
                <span className="text-sm text-[#5E4A3C]">or write to {links.contribute_url.slice(7).split('?')[0]}</span>
              )}
            </div>
          )}
        </div>
      </div>
    </section>
  )
}

/** Three things the product does that matter most to a family spread across countries. */
/** Six plain-English things a family gets, before the full ledger list. */
export function FamilyFeatures({ set }: { set: CountrySet }) {
  return (
    <section aria-labelledby="family-features" className="bg-[#F7F2EA]">
      <div className="mx-auto max-w-6xl px-5 py-16 md:px-8 md:py-20">
        <h2 id="family-features" className="landing-display max-w-2xl text-3xl text-[#2B1D16] md:text-4xl">What your family gets</h2>
        <ul className="mt-8 grid gap-x-12 md:grid-cols-2">
          {familyFeatures(set).map((f) => (
            <li key={f.title} className="landing-passbook-row py-5">
              <h3 className="landing-display text-xl text-[#2B1D16]">{f.title}</h3>
              <p className="mt-1.5 leading-relaxed text-[#5E4A3C]">{f.text}</p>
            </li>
          ))}
        </ul>
      </div>
    </section>
  )
}

export function ThreeCards({ set }: { set: CountrySet }) {
  return (
    <section>
      <div className="mx-auto max-w-6xl px-5 py-16 md:px-8 md:py-20">
        <H2>Made for a family with money in more than one country</H2>
        <ul className="mt-10 grid gap-6 md:grid-cols-3">
          {set.cards.map((card) => (
            <li key={card.title} className="landing-passbook rounded-[4px] bg-[#F7F2EA] p-6">
              <h3 className="landing-display text-2xl text-[#2B1D16]">{card.title}</h3>
              <p className="mt-3 leading-relaxed">{card.text}</p>
            </li>
          ))}
        </ul>
      </div>
    </section>
  )
}

const TRUST = [
  { icon: Receipt, label: 'Receipts attached' },
  { icon: Vault, label: 'Vault for documents' },
  { icon: History, label: 'Log of who changed what' },
  { icon: UserCheck, label: 'Nominee access' },
  { icon: Download, label: 'Export anytime' },
]

/** What keeps the record trustworthy, in one line. */
export function TrustRow() {
  return (
    <section className="border-y border-[#2B1D16]/15 bg-[#F7F2EA]">
      <ul className="mx-auto grid max-w-6xl grid-cols-2 gap-x-6 gap-y-5 px-5 py-8 sm:grid-cols-3 md:px-8 lg:grid-cols-5">
        {TRUST.map(({ icon: Icon, label }) => (
          <li key={label} className="flex items-center gap-3 text-[#2B1D16]">
            <Icon className="h-5 w-5 shrink-0 text-[#8A6A12]" aria-hidden="true" />
            <span className="font-medium">{label}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Nominee access, told as the reason families keep one record. */
export function NomineeBlock({ set }: { set: CountrySet }) {
  return (
    <section className="bg-[#2B1D16] text-[#EFE6D8]">
      <div className="mx-auto grid max-w-6xl gap-10 px-5 py-16 md:px-8 md:py-20 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)] lg:items-center">
        <div>
          <h2 className="landing-display max-w-xl text-3xl md:text-[2.6rem] md:leading-tight">If something happens to you, your family isn&apos;t left guessing</h2>
          <p className="mt-5 max-w-xl text-lg leading-relaxed text-[#CDBFAA]">
            Name {set.nominee} as your nominee. She can see everything and change nothing, and only after she asks and
            the waiting period you chose runs out. If you&apos;re fine, you refuse.
          </p>
          <a href="/nominee/" className="landing-focus-light mt-7 inline-block rounded-[3px] bg-[#C9A227] px-5 py-3 font-semibold text-[#2B1D16] hover:bg-[#d9b443]">
            How nominee access works
          </a>
        </div>
        <blockquote className="landing-passbook rounded-[4px] bg-[#EFE6D8] p-6 text-[#2B1D16]">
          <p className="landing-display text-2xl leading-snug">&ldquo;It&apos;s not a will. It hands over visibility, not ownership.&rdquo;</p>
          <span className="landing-stamp mt-5">Read only</span>
        </blockquote>
      </div>
    </section>
  )
}

/** Who sees what, with the country's sample family: the target of "See how sharing works". */
export function SharingBlock({ set }: { set: CountrySet }) {
  const b = set.business
  const rows = [
    { who: 'Mum', role: 'Viewer, House Fund only', sees: 'The House Fund', changes: 'Nothing' },
    { who: b.staff, role: `Member, ${b.shop} only`, sees: `${b.shop}, without your private part`, changes: 'Shop sales and spending' },
    { who: b.accountant, role: 'Accountant (auditor)', sees: 'Reports and full amounts', changes: 'Adjusting journals, never cash or bank' },
    { who: set.nominee, role: 'Nominee', sees: 'Everything, after the waiting period', changes: 'Nothing' },
  ]
  return (
    <section id="sharing" className="scroll-mt-4">
      <div className="mx-auto max-w-6xl px-5 py-16 md:px-8 md:py-20">
        <H2>Share what each person needs, and nothing more</H2>
        <p className="mt-4 max-w-2xl leading-relaxed">
          Each project (the house fund, the shop, the land) has its own list of people. You decide who can enter
          entries, who only looks, and who sees the private part of an amount.
        </p>
        <ul className="mt-8 sm:hidden">
          {rows.map((r) => (
            <li key={r.who} className="landing-passbook-row py-3">
              <p><span className="font-semibold">{r.who}</span><span className="text-sm text-[#5E4A3C]"> · {r.role}</span></p>
              <p className="mt-1"><span className="text-sm text-[#5E4A3C]">Sees: </span>{r.sees}</p>
              <p><span className="text-sm text-[#5E4A3C]">Can change: </span>{r.changes}</p>
            </li>
          ))}
        </ul>
        <div className="mt-8 hidden sm:block">
          <table className="w-full text-left">
            <thead>
              <tr className="border-b-2 border-[#2B1D16] text-sm text-[#5E4A3C]">
                <th className="py-2 pr-4 font-medium">Person</th>
                <th className="py-2 pr-4 font-medium">Sees</th>
                <th className="py-2 font-medium">Can change</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.who} className="landing-passbook-row align-top">
                  <td className="py-3 pr-4"><span className="font-semibold">{r.who}</span><span className="block text-sm text-[#5E4A3C]">{r.role}</span></td>
                  <td className="py-3 pr-4">{r.sees}</td>
                  <td className="py-3">{r.changes}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  )
}

const PROMISES = [
  { title: 'Free for ever', text: 'Every feature, for every account, with no paid tier waiting later. Invite as many family members or staff as you need.' },
  { title: 'Your data is never sold', text: 'No ads and no selling or sharing your records with third parties. Export everything whenever you want and take it with you.' },
  { title: 'Pay what you think it is worth', text: 'Once WorthWise has earned its place, contribute whatever you like, whenever you like. Every contribution goes into making it better.' },
]
