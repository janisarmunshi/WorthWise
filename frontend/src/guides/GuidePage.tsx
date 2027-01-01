import { Faq } from '@/components/landing/Faq'
import { Book, Closing, Hero, List, Section, Shell, Steps, type GuideUi } from './kit'
import type { GuideContent } from './types'

/** A guide page drawn from its data: the opening with an example, its sections, the questions, the closing. */
export function GuidePage({ page, ui }: { page: GuideContent; ui: GuideUi }) {
  return (
    <Shell ui={ui}>
      <Hero heading={page.heading} intro={page.intro}><Book {...page.book} /></Hero>
      {page.sections.map((s) => (
        <Section key={s.heading} heading={s.heading} white={s.white}>
          {s.paragraphs?.map((t) => <p key={t} className="mt-6 max-w-prose text-lg leading-relaxed">{t}</p>)}
          {s.steps && <Steps steps={s.steps} />}
          {s.items && <List items={s.items} cols={s.cols} />}
          {s.note && <p className="mt-4 max-w-prose leading-relaxed text-[#4A5550]">{s.note}</p>}
          {s.links && (
            <p className="mt-8 flex flex-wrap gap-x-6 gap-y-2">
              {s.links.map((l) => <a key={l.href} href={l.href} lang={l.lang} className="landing-focus rounded text-lg font-semibold underline">{l.label}</a>)}
            </p>
          )}
        </Section>
      ))}
      <Faq heading={page.faqHeading} items={page.faq} />
      <Closing line={page.closing} />
    </Shell>
  )
}
