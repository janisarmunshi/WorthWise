export interface FaqItem {
  q: string
  a: string
}

/** Visible questions and answers, one heading each, so people and search engines read the same text. */
export function Faq({ heading, items }: { heading: string; items: FaqItem[] }) {
  return (
    <section id="faq" aria-labelledby="faq-heading" className="scroll-mt-4 bg-[#FFFFFF]">
      <div className="mx-auto max-w-6xl px-5 py-16 md:px-8 md:py-20">
        <h2 id="faq-heading" className="landing-display max-w-2xl text-3xl text-[#1A1A1A] md:text-[2.6rem] md:leading-tight">{heading}</h2>
        <ul className="mt-10 grid gap-x-10 border-b border-[#1A1A1A]/15 md:grid-cols-2">
          {items.map((it) => (
            <li key={it.q} className="border-t border-[#1A1A1A]/15 py-5">
              <h3 className="text-lg font-semibold text-[#1A1A1A]">{it.q}</h3>
              <p className="mt-2 max-w-prose leading-relaxed">{it.a}</p>
            </li>
          ))}
        </ul>
      </div>
    </section>
  )
}
