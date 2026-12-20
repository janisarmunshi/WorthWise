import { startLogin } from '@/lib/auth'
import type { CountrySet } from './countries'

/** Nominee access, in the owner's own words, then how it works step by step. Every line matches the app:
 * waiting periods of 1, 7, 14 or 30 days, refusing at any time, read-only access, and a log of vault reveals. */
export function NomineePage({ set }: { set: CountrySet }) {
  const lines = [
    `If I die tomorrow, my family doesn't know where my money is. In ${set.homeland} or in ${set.abroad}.`,
    'My nominee can see everything, change nothing, and every vault entry she opens is logged.',
    "I set 14 days. If she requests access and I don't refuse, it opens. If I'm fine, I cancel it.",
    "It's not a will. It hands over visibility, not ownership.",
  ]
  return (
    <>
      <section className="bg-[#2B1D16] text-[#EFE6D8]">
        <div className="mx-auto grid max-w-6xl gap-12 px-5 py-14 md:px-8 md:py-20 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] lg:items-center lg:gap-16">
          <div>
            <h1 className="landing-display max-w-xl text-[2.6rem] leading-[1.06] sm:text-5xl lg:text-[3.4rem]">Your family will know where the money is</h1>
            <p className="mt-6 max-w-lg text-lg leading-relaxed text-[#CDBFAA]">
              Name a nominee for your books. If something happens to you, they can see every account, read only, after a
              waiting period you choose. Until then they see nothing.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <button onClick={() => void startLogin({ signup: true })}
                className="landing-focus-light rounded-[3px] bg-[#C9A227] px-5 py-3 font-semibold text-[#2B1D16] hover:bg-[#d9b443]">
                Create free account
              </button>
              <a href="#how-nominee-works" className="landing-focus-light rounded-[3px] border border-[#EFE6D8]/50 px-5 py-3 font-medium hover:border-[#EFE6D8]">
                How it works
              </a>
            </div>
          </div>
          <figure className="landing-passbook rounded-[4px] bg-[#EFE6D8] px-6 py-6 text-[#2B1D16] sm:px-8">
            <figcaption className="text-sm text-[#5E4A3C]">{set.you}, on naming {set.nominee}</figcaption>
            <ul className="mt-2">
              {lines.map((l) => (
                <li key={l} className="landing-passbook-row landing-display py-3 text-xl leading-snug">{l}</li>
              ))}
            </ul>
            <span className="landing-stamp mt-5">Nominee: {set.nominee}</span>
          </figure>
        </div>
      </section>

      <section id="how-nominee-works" className="scroll-mt-4">
        <div className="mx-auto max-w-6xl px-5 py-16 md:px-8 md:py-20">
          <h2 className="landing-display max-w-2xl text-3xl text-[#2B1D16] md:text-[2.6rem] md:leading-tight">How nominee access works</h2>
          <ol className="landing-steps mt-10 grid gap-8 md:grid-cols-5 md:gap-6">
            {STEPS.map((s, i) => (
              <li key={s.title} className="landing-step relative pl-14 md:pl-0 md:pt-16">
                <span className="landing-display absolute left-0 top-0 flex h-10 w-10 items-center justify-center rounded-full border-2 border-[#8A6A12] bg-[#EFE6D8] text-lg text-[#2B1D16]" aria-hidden="true">{i + 1}</span>
                <h3 className="text-lg font-semibold text-[#2B1D16]">{s.title}</h3>
                <p className="mt-2 leading-relaxed">{s.text}</p>
              </li>
            ))}
          </ol>
          <ul className="mt-14 grid gap-x-10 border-b border-[#2B1D16]/15 sm:grid-cols-2">
            {FACTS.map((f) => (
              <li key={f.title} className="border-t border-[#2B1D16]/15 py-5">
                <h3 className="text-lg font-semibold text-[#2B1D16]">{f.title}</h3>
                <p className="mt-1.5 max-w-prose leading-relaxed">{f.text}</p>
              </li>
            ))}
          </ul>
        </div>
      </section>
    </>
  )
}

const STEPS = [
  { title: 'You name them', text: 'Add your nominee by email, for every project or only some, and choose a waiting period of 1, 7, 14 or 30 days.' },
  { title: 'They accept', text: 'They get an email with a link and accept. Until anything happens, they see nothing of your books.' },
  { title: 'They ask', text: 'If they need to, they request access. You are emailed at once.' },
  { title: 'You can refuse', text: 'If you are fine, you refuse, and nothing opens. You can also remove them at any time.' },
  { title: 'It opens, read only', text: 'If you have not refused when the waiting period ends, they can see your books. They cannot change anything.' },
]

const FACTS = [
  { title: 'Read only, always', text: 'A nominee can look at accounts, entries and reports. They cannot enter, change or delete anything.' },
  { title: 'Every vault reveal is logged', text: 'Opening a saved secret in the vault, such as an account number, is written to the activity log.' },
  { title: 'Optional: if you stop signing in', text: 'You can also let the request start by itself after you have been away for a time you choose. Signing in cancels it.' },
  { title: 'Not a will', text: 'It hands over visibility, not ownership. Your family can see what exists and where; the money itself passes as the law says.' },
]
