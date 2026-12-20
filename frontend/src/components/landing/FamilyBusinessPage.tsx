import type { CountrySet } from './countries'

/** The family-business promise in the owner's words, with the country's sample people and places. */
export function BusinessQuote({ set }: { set: CountrySet }) {
  const b = set.business
  return (
    <section className="bg-[#F7F2EA]">
      <div className="mx-auto max-w-6xl px-5 py-16 md:px-8 md:py-20">
        <blockquote className="landing-passbook max-w-3xl rounded-[4px] bg-[#EFE6D8] p-6 text-[#2B1D16] sm:p-8">
          <p className="landing-display text-2xl leading-snug md:text-3xl">
            &ldquo;My staff can enter shop sales. They cannot see warehouse stock or my full amounts. My accountant
            posts journals and can never touch cash.&rdquo;
          </p>
          <footer className="mt-4 text-sm text-[#5E4A3C]">
            {b.owner}, with {b.staff} on the {b.shop} and {b.accountant} as accountant. {b.staff} cannot see the {b.warehouse}.
          </footer>
        </blockquote>
      </div>
    </section>
  )
}
