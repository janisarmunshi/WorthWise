import type { CountrySet } from './countries'

const HOME_SYMBOL: Record<string, string> = { GHS: 'GH₵', NGN: '₦', INR: '₹' }

/** The six things a family needs to know, in their words; the full ledger list comes after, for businesses. */
export function familyFeatures(set: CountrySet): { title: string; text: string }[] {
  const symbol = HOME_SYMBOL[set.home] ?? set.home
  return [
    { title: `One total in ${symbol}`, text: `Savings in ${set.abroad}, land in ${set.homeland}, the house fund in dollars: added up in ${symbol}, or any currency you pick.` },
    { title: 'Share the house fund only', text: 'Mum sees the House Fund and nothing else. Each project has its own list of people.' },
    { title: 'A private part that stays private', text: 'Keep part of any amount private. It shows as 0 to everyone you have not allowed to see it.' },
    { title: 'Nominee access', text: 'Name someone who can see everything, read only, after a waiting period you choose. You can refuse.' },
    { title: 'Land papers and account numbers kept safe', text: 'Attach documents to the land or the house, and keep account numbers in a locked vault. Every vault reveal is logged.' },
    { title: 'Invite family on WhatsApp', text: 'Send the invite by email, then nudge them on WhatsApp with one tap.' },
  ]
}
