import { useRef, useState, type KeyboardEvent } from 'react'
import { startLogin } from '@/lib/auth'
import { Icon } from './icons'

type Tone = 'teal' | 'brass' | 'slate'

interface Card { title: string; text: string; icon: string; tone: Tone; guide: string }
interface Pick { id: string; label: string; icon: string; cards: Card[] }

const TONES: Record<Tone, string> = {
  teal: 'bg-gradient-to-br from-[#0E3B39] to-[#1d5a55]',
  brass: 'bg-gradient-to-br from-[#7a5414] to-[#b07d22]',
  slate: 'bg-gradient-to-br from-[#22344f] to-[#3d5a84]',
}

/** "I want to…": a bar that sits on the edge of the hero; picking a need shows what WorthWise does for it. */
export function QuickPick() {
  const [active, setActive] = useState(PICKS[0].id)
  const tabs = useRef<(HTMLButtonElement | null)[]>([])
  const pick = PICKS.find((p) => p.id === active) ?? PICKS[0]

  const onKey = (e: KeyboardEvent, i: number) => {
    const step = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0
    if (!step) return
    e.preventDefault()
    const n = (i + step + PICKS.length) % PICKS.length
    setActive(PICKS[n].id)
    tabs.current[n]?.focus()
  }

  return (
    <section className="relative z-10 mx-auto -mt-16 max-w-6xl px-5 md:px-8" aria-label="What do you want to do?">
      <div className="rounded-2xl bg-white p-2 shadow-[0_20px_50px_-25px_rgba(14,59,57,0.5)]">
        <p className="px-3 pt-2 text-sm font-medium text-[#5b6763]">I want to…</p>
        <div role="tablist" aria-label="I want to" className="mt-1 grid grid-cols-3 gap-1 md:grid-cols-6">
          {PICKS.map((p, i) => (
            <button key={p.id} ref={(el) => { tabs.current[i] = el }} role="tab" id={`pick-${p.id}`}
              aria-selected={active === p.id} aria-controls={`pick-panel-${p.id}`} tabIndex={active === p.id ? 0 : -1}
              onClick={() => setActive(p.id)} onKeyDown={(e) => onKey(e, i)}
              className={`landing-focus flex flex-col items-center gap-1.5 rounded-xl px-2 py-3 text-center text-xs font-medium transition-colors sm:text-sm ${active === p.id ? 'bg-[#0E3B39] text-white' : 'text-[#0E3B39] hover:bg-[#EEF4F0]'}`}>
              <Icon name={p.icon} className="h-6 w-6" />
              {p.label}
            </button>
          ))}
        </div>
      </div>

      <div role="tabpanel" id={`pick-panel-${pick.id}`} aria-labelledby={`pick-${pick.id}`}
        className="mt-6 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
        {pick.cards.map((c) => (
          <article key={c.title} className={`relative flex min-h-[13rem] flex-col overflow-hidden rounded-2xl p-6 text-white ${TONES[c.tone]}`}>
            <Icon name={c.icon} className="absolute right-5 top-5 h-12 w-12 text-white/35" />
            <h3 className="max-w-[80%] text-lg font-semibold">{c.title}</h3>
            <p className="mt-2 max-w-[85%] text-sm leading-relaxed text-white/85">{c.text}</p>
            <div className="mt-auto flex flex-wrap items-center gap-4 pt-5">
              <button onClick={() => void startLogin({ signup: true })}
                className="landing-focus-light rounded-full border border-white/70 px-4 py-1.5 text-sm font-semibold hover:bg-white hover:text-[#0E3B39]">
                Start free
              </button>
              <a href={`#how-it-works`} data-guide={c.guide} onClick={() => window.dispatchEvent(new CustomEvent('ww-guide', { detail: c.guide }))}
                className="landing-focus-light rounded text-sm underline underline-offset-4 hover:text-[#E8C47C]">
                How it works
              </a>
            </div>
          </article>
        ))}
      </div>
    </section>
  )
}

const PICKS: Pick[] = [
  {
    id: 'abroad', label: 'Track money abroad', icon: 'globe', cards: [
      { title: 'Every currency, one total', text: 'Accounts in any currency, with net worth in the one you choose.', icon: 'coins', tone: 'teal', guide: 'currencies' },
      { title: 'A project for each country', text: 'Home, abroad and property kept apart, or seen together.', icon: 'globe', tone: 'slate', guide: 'projects' },
      { title: 'Loans and property counted', text: 'Every instalment worked out; the flat counted in what you own.', icon: 'chart', tone: 'brass', guide: 'loans' },
    ],
  },
  {
    id: 'business', label: 'Run a family business', icon: 'briefcase', cards: [
      { title: 'Access per project', text: 'The shop manager enters sales for the shop and never sees the warehouse.', icon: 'briefcase', tone: 'teal', guide: 'sharing' },
      { title: 'An accountant who cannot touch cash', text: 'Auditors post adjusting entries; cash and bank lines are refused.', icon: 'shield', tone: 'brass', guide: 'sharing' },
      { title: 'Statements in, reconciled', text: 'Import bank statement files and tick entries off against the balance.', icon: 'doc', tone: 'slate', guide: 'import' },
    ],
  },
  {
    id: 'family', label: 'Share with family', icon: 'people', cards: [
      { title: 'Invite with access chosen first', text: 'Pick each person’s role and projects before they even sign up.', icon: 'people', tone: 'teal', guide: 'sharing' },
      { title: 'Full amounts stay private', text: 'Decide who sees the real figures; everyone else sees only what you allow.', icon: 'shield', tone: 'slate', guide: 'sharing' },
      { title: 'Your own invite link', text: 'Tell friends about WorthWise; see how many joined through you.', icon: 'heart', tone: 'brass', guide: 'sharing' },
    ],
  },
  {
    id: 'plan', label: 'Plan ahead', icon: 'target', cards: [
      { title: 'Budgets that keep up', text: 'By category or with envelopes, for every project and month.', icon: 'chart', tone: 'teal', guide: 'budgets' },
      { title: 'Goals tied to real money', text: 'A goal follows the balance of the account that holds the savings.', icon: 'target', tone: 'brass', guide: 'budgets' },
      { title: 'Bills and salaries on time', text: 'Repeating entries and a calendar of what is due next.', icon: 'repeat', tone: 'slate', guide: 'recurring' },
    ],
  },
  {
    id: 'unexpected', label: 'Plan for the unexpected', icon: 'key', cards: [
      { title: 'Name a nominee', text: 'A trusted person who can ask for read-only access to your books and vault if something happens to you.', icon: 'key', tone: 'teal', guide: 'nominee' },
      { title: 'You stay in control', text: 'You are told when they ask, and access opens only after the waiting period you choose, unless you refuse.', icon: 'shield', tone: 'brass', guide: 'nominee' },
      { title: 'Opens if you are away', text: 'Optionally, access opens after months without you; one visit from you cancels it.', icon: 'repeat', tone: 'slate', guide: 'nominee' },
    ],
  },
  {
    id: 'private', label: 'Keep it private', icon: 'shield', cards: [
      { title: 'Never sold, no ads', text: 'Your records are not sold or shared with anyone. Export everything any time.', icon: 'shield', tone: 'teal', guide: 'safety' },
      { title: 'A vault for the details', text: 'Account numbers and documents, opened only by the people you allow, with a log.', icon: 'key', tone: 'slate', guide: 'safety' },
      { title: 'Or run it on your own server', text: 'Set up with you for a small one-time fee; upgrades installed at no extra cost.', icon: 'server', tone: 'brass', guide: 'safety' },
    ],
  },
]
