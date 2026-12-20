/** The public pages' sample families, one per country, and which one a visitor sees.
 * Everything here is fictional example content for the landing pages only; the app never reads it.
 * The country is worked out from the visitor's own browser (time zone and languages): nothing is looked up. */

export type Country = 'gh' | 'ng' | 'in'
/** Whose a line is: mine (shared with nobody by default), private (only me), house (shared with Mum), family. */
export type Scope = 'mine' | 'private' | 'house' | 'family'
export interface PassbookRow { who: string; label: string; currency: string; amount: number; scope: Scope }
export interface CountrySet {
  country: Country
  name: string
  path: '/ghana' | '/nigeria' | '/india'
  /** Home currency code: the family total shows in it. */
  home: string
  /** The currencies named in the headline, e.g. 'GH₵, £ and $'. */
  symbols: string
  /** The sample family's surname, for the book's title. */
  family: string
  you: string
  sibling: string
  nominee: string
  /** Where the money is: home country, and where the earner lives abroad. */
  homeland: string
  abroad: string
  rows: PassbookRow[]
  headline: string
  sub: string
  cards: { title: string; text: string }[]
  business: { owner: string; staff: string; accountant: string; shop: string; warehouse: string }
}

/** Rough sample rates: units of each currency per one US dollar. */
export const PER_BASE: Record<string, number> = {
  USD: 1, GHS: 15.4, GBP: 0.79, NGN: 1550, INR: 84, AED: 3.6725, EUR: 0.92, XOF: 600,
}

const SUB_TAIL = 'Share the house fund with family, keep your private money private. No bank login.'
const LAND_CARD = {
  title: 'Loans, land and property counted',
  text: 'Loans with every instalment worked out, and land and the family house counted in what you own.',
}

export const COUNTRY_SETS: Record<Country, CountrySet> = {
  gh: {
    country: 'gh', name: 'Ghana', path: '/ghana', home: 'GHS', symbols: 'GH₵, £ and $',
    family: 'Mensah', you: 'Ama', sibling: 'Kwame', nominee: 'Abena', homeland: 'Ghana', abroad: 'London',
    rows: [
      { who: 'Ama', label: 'Salary, London', currency: 'GBP', amount: 18400, scope: 'mine' },
      { who: 'Ama', label: 'My private savings', currency: 'GBP', amount: 6000, scope: 'private' },
      { who: 'Kwame', label: 'Savings, Accra', currency: 'GHS', amount: 92000, scope: 'family' },
      { who: 'Mum', label: 'House Fund', currency: 'USD', amount: 12000, scope: 'house' },
      { who: 'Family', label: 'Land, back home', currency: 'GHS', amount: 180000, scope: 'family' },
    ],
    headline: 'Family money in GH₵, £ and $. One clear total.',
    sub: `Savings in Accra, salary in London, land back home. ${SUB_TAIL}`,
    cards: [
      { title: 'Every currency, one total', text: 'GH₵, £, $, €, CFA. Net worth in the currency you think in.' },
      { title: 'A project for each country', text: 'House in Ghana. Life in London. Kept apart, or seen together.' },
      LAND_CARD,
    ],
    business: { owner: 'Ama', staff: 'Kwame', accountant: 'Efua', shop: 'Shop, Accra', warehouse: 'Warehouse, Kumasi' },
  },
  ng: {
    country: 'ng', name: 'Nigeria', path: '/nigeria', home: 'NGN', symbols: '₦, £ and $',
    family: 'Okafor', you: 'Adaeze', sibling: 'Chidi', nominee: 'Ngozi', homeland: 'Nigeria', abroad: 'London',
    rows: [
      { who: 'Adaeze', label: 'Salary, London', currency: 'GBP', amount: 15000, scope: 'mine' },
      { who: 'Adaeze', label: 'My private savings', currency: 'GBP', amount: 5000, scope: 'private' },
      { who: 'Chidi', label: 'Savings, Lagos', currency: 'NGN', amount: 14500000, scope: 'family' },
      { who: 'Mum', label: 'House Fund', currency: 'USD', amount: 9000, scope: 'house' },
      { who: 'Family', label: 'Land, back home', currency: 'NGN', amount: 25000000, scope: 'family' },
    ],
    headline: 'Family money in ₦, £ and $. One clear total.',
    sub: `Savings in Lagos, salary in London, land back home. ${SUB_TAIL}`,
    cards: [
      { title: 'Every currency, one total', text: '₦, £, $, € and CFA. Net worth in the currency you think in.' },
      { title: 'A project for each country', text: 'House in Nigeria. Life in London. Kept apart, or seen together.' },
      LAND_CARD,
    ],
    business: { owner: 'Adaeze', staff: 'Chidi', accountant: 'Ifeoma', shop: 'Shop, Lagos', warehouse: 'Warehouse, Onitsha' },
  },
  in: {
    country: 'in', name: 'India', path: '/india', home: 'INR', symbols: '₹, AED and $',
    family: 'Khan', you: 'Ayesha', sibling: 'Rahul', nominee: 'Sara', homeland: 'India', abroad: 'Dubai',
    rows: [
      { who: 'Ayesha', label: 'Salary, Dubai', currency: 'AED', amount: 42000, scope: 'mine' },
      { who: 'Ayesha', label: 'My private savings', currency: 'AED', amount: 15000, scope: 'private' },
      { who: 'Rahul', label: 'Savings, Pune', currency: 'INR', amount: 1850000, scope: 'family' },
      { who: 'Mum', label: 'House Fund', currency: 'USD', amount: 10000, scope: 'house' },
      { who: 'Family', label: 'Flat, Pune', currency: 'INR', amount: 6200000, scope: 'family' },
    ],
    headline: 'Family money in ₹, AED and $. One clear total.',
    sub: `Savings in Pune, salary in Dubai, a flat back home. ${SUB_TAIL}`,
    cards: [
      { title: 'Every currency, one total', text: '₹, AED, $, £ and €. Net worth in the currency you think in.' },
      { title: 'A project for each country', text: 'Flat in India. Life in Dubai. Kept apart, or seen together.' },
      LAND_CARD,
    ],
    business: { owner: 'Ayesha', staff: 'Rahul', accountant: 'Meera', shop: 'Shop, Pune', warehouse: 'Warehouse, Nashik' },
  },
}

const STORAGE_KEY = 'ww-country'
const isCountry = (v: unknown): v is Country => v === 'gh' || v === 'ng' || v === 'in'

/** Nigeria or India when the time zone or a language says so; Ghana otherwise (the default audience). */
export function detectCountry(timeZone: string | undefined, languages: readonly string[]): Country {
  const tags = languages.map((l) => l.toUpperCase())
  if (timeZone === 'Africa/Lagos' || tags.some((l) => l.endsWith('-NG'))) return 'ng'
  if (timeZone === 'Asia/Kolkata' || timeZone === 'Asia/Calcutta' || timeZone === 'Asia/Dubai' || tags.some((l) => l.endsWith('-IN'))) return 'in'
  return 'gh'
}

function browserTimeZone(): string | undefined {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone } catch { return undefined }
}
function browserLanguages(): readonly string[] {
  return typeof navigator === 'undefined' ? [] : navigator.languages ?? [navigator.language]
}
function browserStorage(): Pick<Storage, 'getItem' | 'setItem'> | undefined {
  try { return typeof localStorage === 'undefined' ? undefined : localStorage } catch { return undefined }
}

/** The visitor's own choice from the switcher if there is a valid one, otherwise what their browser suggests. */
export function chosenCountry(
  storage: Pick<Storage, 'getItem'> | undefined = browserStorage(),
  tz: string | undefined = browserTimeZone(),
  langs: readonly string[] = browserLanguages(),
): Country {
  try {
    const saved = storage?.getItem(STORAGE_KEY)
    if (isCountry(saved)) return saved
  } catch { /* storage blocked: fall back to the browser */ }
  return detectCountry(tz, langs)
}

export function rememberCountry(c: Country, storage: Pick<Storage, 'setItem'> | undefined = browserStorage()): void {
  try { storage?.setItem(STORAGE_KEY, c) } catch { /* storage blocked or full: the choice lasts for this visit only */ }
}
