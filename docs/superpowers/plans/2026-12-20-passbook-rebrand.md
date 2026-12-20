# Passbook Rebrand and Ghana-first Landing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give WorthWise one Heirloom-passbook brand across the site and the app, rebuild the public pages Ghana-first around family continuity, and add WhatsApp sharing and an install prompt.

**Architecture:**
- **App colours.** The app already reads its palette from CSS variables (`frontend/src/theme.css` → `tailwind.config.js`), so the brand is a variable swap, plus a heading font and a new logo.
- **Public pages.** These are driven by two pure modules: `countries.ts`, which holds the country sets and detection, and `passbook.ts`, which works out what each viewer sees. The React components render them.
- **Sharing and install.** Both are small pure helpers with thin UI on top. There are no backend changes.

**Tech Stack:** React 18 + TypeScript + Tailwind, vitest (jsdom, pure-function tests; no testing-library in the repo), Vite.

**Spec:** `docs/superpowers/specs/2026-12-20-passbook-rebrand-design.md`. The mockup it names is `docs/superpowers/specs/assets/2026-12-20-passbook-identity-directions.html`, option C.

## Global Constraints

- Colours: cocoa `#2B1D16`, paper `#EFE6D8`, gold `#C9A227`, stamp red `#B3261E`. Type: Libre Caslon (Display and Text).
- Text shades reach WCAG AA 4.5:1 on the page, card and input backgrounds, in light and dark themes.
- Every claim on a page must match working code. Planned items stay marked "Planned".
- No tracking and no new network calls on the landing page except Google Fonts. No IP lookup.
- `prefers-reduced-motion` is respected. Keyboard focus is visible on cocoa and on paper.
- Country sample data stays inside `frontend/src/components/landing/` (the `test_independence.py` exemption).
- No WhatsApp text ever contains a token or invite secret. The only links allowed are the site origin and the user's own referral link.
- If a service worker is ever added, it must never cache `/api` responses.
- Work on branch `passbook-rebrand`. Never merge to main or push. The full backend suite runs once, at the end.
- Frontend checks, from `frontend/`: `npx vitest run`, `npx tsc -b --noEmit`, `npm run build`.

## Review Focus

1. **A nominee email link** (`/nominee?token=…`) must still accept the nomination. It must never show the marketing page. Pinned in Task 6.
2. **Old bookmarks** `/families` and `/business` must land on the new pages and still credit the sign-up. Pinned in Task 5.
3. **Bad stored country:** a corrupted or unknown `ww-country` in localStorage falls back to detection and never crashes. Pinned in Task 3.
4. **Dark app theme:** under it, the public pages stay in fixed passbook colours, and the app's own dark text stays readable. Pinned in Task 1 (contrast test) and Task 5 (CSS guard kept).
5. **An email with `+` or `&`** in the WhatsApp text must survive URL encoding intact. Pinned in Task 7.

---

### Task 1: Brand tokens and heading type

**Files:**
- Modify: `frontend/src/theme.css` (`:root` and `.dark` variable values; heading font rule)
- Modify: `frontend/index.html` (font link: add Libre Caslon Display 400 and Libre Caslon Text 400/700, keep IBM Plex Sans)
- Test: `frontend/src/__tests__/themeContrast.test.ts`

**Interfaces:**
- Produces:
  - the CSS variables `--c-{slate,emerald,amber,rose,red,sky,indigo}-{50..900}` with new values;
  - `--font-heading`;
  - test helpers `readVars(css: string, selector: ':root' | '.dark'): Record<string, [number, number, number]>` and `contrast(a, b): number`, both exported from the test file's sibling `frontend/src/__tests__/contrast.ts`.

- [ ] **Step 1: Write the failing test.** It reads `theme.css` from disk, parses both blocks, and asserts:
  - light: `slate-500..900`, `emerald-700`, `rose-700`, `red-700` and `amber-800` against `slate-50`, white and `slate-100` → each ≥ 4.5;
  - dark: the same shade names against `--c-page`, `--c-card` and `slate-100` (whatever variables `.dark` defines for the page and card, read them) → each ≥ 4.5;
  - `slate-900` light is within ΔRGB 12 of cocoa `43 29 22`; `slate-50` light is within 12 of paper-derived `247 242 234` or lighter;
  - `emerald-700` light equals cocoa or a cocoa-gold ink (hue between 15° and 45°), so it is no longer green.
- [ ] **Step 2:** Run `npx vitest run src/__tests__/themeContrast.test.ts`. Expected: FAIL on the hue and cocoa assertions (the current palette is slate and green).
- [ ] **Step 3: Change the values in `theme.css`.**
  - `slate`: warm paper-to-cocoa ramp.
  - `emerald`: the brand ramp. 600/700 = cocoa ink for primary buttons; 400/500 = gold-brown for icons; 50–200 = gold-tinted paper.
  - `rose` and `red`: toward stamp red `#B3261E`.
  - `amber` and `sky`: warmed to sit with paper.
  - `.dark`: cocoa page, deeper cocoa card, paper text.
  - Add `--font-heading: 'Libre Caslon Text', Georgia, serif;` and the rule `h1, h2, h3 { font-family: var(--font-heading); }`.
  - Keep the header comment block, updated to name the palette.
- [ ] **Step 4:** Run the test. Expected: PASS. Then run `npx vitest run`. Expected: all pass.
- [ ] **Step 5:** Commit: `feat(brand): passbook colour tokens and Caslon headings`.

Ruling (plan): app headings use **Libre Caslon Text 700**, not Display. Display has one weight and hairlines that break at the app's 18–24px heading sizes. Display is used for the landing's large headings (Task 5). Cost if wrong: one font-family swap.

### Task 2: Logo, wordmark and icon set

**Files:**
- Create: `frontend/src/components/brand/Logo.tsx`
- Replace: `frontend/public/favicon.svg`; regenerate `favicon.ico`, `favicon-16x16.png`, `favicon-32x32.png`, `apple-touch-icon.png`, `icon-192.png`, `icon-512.png` and `icon-maskable-512.png`
- Create: `frontend/scripts/make_icons.mjs` (renders the SVG to the PNG/ICO set; use `@resvg/resvg-js` through `npx`/a devDependency, and `png-to-ico`)
- Modify: `frontend/public/site.webmanifest` (`theme_color` and `background_color` `#2B1D16`); `frontend/index.html` (`theme-color` `#2B1D16`)
- Modify: `frontend/src/App.tsx:230`, `frontend/src/components/Login.tsx:20`, `frontend/src/components/BorrowerPage.tsx:41` (use `<Logo />`)
- Test: `frontend/src/__tests__/brandAssets.test.ts`

**Interfaces:**
- Produces: `Logo({ size?: 'sm' | 'md' | 'lg', tone?: 'ink' | 'paper', showName?: boolean }): JSX.Element`. It renders the roundel mark (an inline SVG, the same drawing as `favicon.svg`) and the Caslon wordmark "WorthWise".

- [ ] **Step 1: Write the failing test.**
  - `site.webmanifest` `theme_color === '#2B1D16'`.
  - `index.html` contains `content="#2B1D16"`.
  - `favicon.svg` contains `#2B1D16` and `#C9A227`, and no `#0E3B39`.
  - Every PNG listed in the manifest exists and is non-empty.
- [ ] **Step 2:** Run the test. Expected: FAIL (old teal).
- [ ] **Step 3: Draw `favicon.svg`.**
  - A cocoa roundel with a gold double ring, like a passbook stamp, and a Caslon-style serif "W" in paper.
  - The maskable variant is full-bleed cocoa with the mark inside the 80% safe zone.
  - The apple-touch icon is square and full-bleed.
  - Write `Logo.tsx` and run `node scripts/make_icons.mjs`.
- [ ] **Step 4:** Run the test, then `npx vitest run`. Expected: PASS.
- [ ] **Step 5:** Commit: `feat(brand): passbook mark, wordmark and icon set`.

### Task 3: Country sets and detection

**Files:**
- Create: `frontend/src/components/landing/countries.ts`
- Test: `frontend/src/components/landing/__tests__/countries.test.ts`

**Interfaces:**
- Produces:
  ```ts
  export type Country = 'gh' | 'ng' | 'in'
  export type Scope = 'mine' | 'private' | 'house' | 'family'
  export interface PassbookRow { who: string; label: string; currency: string; amount: number; scope: Scope }
  export interface CountrySet {
    country: Country; name: string; path: '/ghana' | '/nigeria' | '/india'
    home: string            // home currency code
    symbols: string         // headline symbols, e.g. 'GH₵, £ and $'
    you: string; sibling: string; nominee: string   // first names
    rows: PassbookRow[]
    headline: string; sub: string
    cards: { title: string; text: string }[]        // exactly 3
    business: { owner: string; staff: string; accountant: string; shop: string; warehouse: string }
  }
  export const PER_BASE: Record<string, number>
  export const COUNTRY_SETS: Record<Country, CountrySet>
  export function detectCountry(timeZone: string | undefined, languages: readonly string[]): Country
  export function chosenCountry(storage?: Pick<Storage, 'getItem'>, tz?: string, langs?: readonly string[]): Country
  export function rememberCountry(c: Country, storage?: Pick<Storage, 'setItem'>): void   // key 'ww-country'
  ```

Exact content (fictional sample books):

- **`PER_BASE`:** `USD 1, GHS 15.4, GBP 0.79, NGN 1550, INR 84, AED 3.6725, EUR 0.92, XOF 600`.

**Ghana** (`gh`, home `GHS`, symbols `GH₵, £ and $`)
- People: you `Ama`, sibling `Kwame`, nominee `Abena`.
- Rows:
  - Ama | "Salary, London" | GBP 18400 | mine
  - Ama | "My private savings" | GBP 6000 | private
  - Kwame | "Savings, Accra" | GHS 92000 | family
  - Mum | "House Fund" | USD 12000 | house
  - Family | "Land, back home" | GHS 180000 | family
- headline: "Family money in GH₵, £ and $. One clear total."
- sub: "Savings in Accra, salary in London, land back home. Share the house fund with family, keep your private money private. No bank login."
- Cards:
  - "Every currency, one total": "GH₵, £, $, €, CFA. Net worth in the currency you think in."
  - "A project for each country": "House in Ghana. Life in London. Kept apart, or seen together."
  - "Loans, land and property counted": "Loans with every instalment worked out, and land and the family house counted in what you own."
- Business: owner Ama, staff Kwame, accountant Efua, shop "Shop, Accra", warehouse "Warehouse, Kumasi".

**Nigeria** (`ng`, home `NGN`, symbols `₦, £ and $`)
- People: Adaeze, sibling Chidi, nominee Ngozi.
- Rows:
  - Adaeze | "Salary, London" | GBP 15000 | mine
  - Adaeze | "My private savings" | GBP 5000 | private
  - Chidi | "Savings, Lagos" | NGN 14500000 | family
  - Mum | "House Fund" | USD 9000 | house
  - Family | "Land, back home" | NGN 25000000 | family
- headline: "Family money in ₦, £ and $. One clear total."
- sub: "Savings in Lagos, salary in London, land back home. Share the house fund with family, keep your private money private. No bank login."
- Cards: "₦, £, $, € and CFA. …", "House in Nigeria. Life in London. …", and the same third card.
- Business: owner Adaeze, staff Chidi, accountant Ifeoma, shop "Shop, Lagos", warehouse "Warehouse, Onitsha".

**India** (`in`, home `INR`, symbols `₹, AED and $`)
- People: Ayesha, sibling Rahul, nominee Sara.
- Rows:
  - Ayesha | "Salary, Dubai" | AED 42000 | mine
  - Ayesha | "My private savings" | AED 15000 | private
  - Rahul | "Savings, Pune" | INR 1850000 | family
  - Mum | "House Fund" | USD 10000 | house
  - Family | "Flat, Pune" | INR 6200000 | family
- headline: "Family money in ₹, AED and $. One clear total."
- sub: "Savings in Pune, salary in Dubai, a flat back home. Share the house fund with family, keep your private money private. No bank login."
- Cards: "₹, AED, $, £ and €. …", "Flat in India. Life in Dubai. …", and the same third card.
- Business: owner Ayesha, staff Rahul, accountant Meera, shop "Shop, Pune", warehouse "Warehouse, Nashik".

**Detection** (first match wins):
1. Time zone `Africa/Lagos`, or a language ending `-NG` → `ng`.
2. Time zone `Asia/Kolkata`, `Asia/Calcutta` or `Asia/Dubai`, or a language ending `-IN` → `in`.
3. Otherwise → `gh`.

- [ ] **Step 1: Write the failing tests.**
  - `detectCountry('Africa/Lagos', ['en-GB'])==='ng'`, `detectCountry('Europe/London', ['en-NG'])==='ng'`, `detectCountry('Asia/Dubai', [])==='in'`, `detectCountry(undefined, ['hi-IN'])==='in'`, `detectCountry('Europe/London', ['en-GB'])==='gh'`, `detectCountry('America/New_York', ['en-US'])==='gh'`.
  - `chosenCountry({getItem:()=> 'ng'}, 'Europe/London', ['en-GB'])==='ng'`.
  - `chosenCountry({getItem:()=> 'xx'}, 'Asia/Kolkata', [])==='in'`.
  - `chosenCountry({getItem:()=>{throw new Error()}}, undefined, [])==='gh'`.
  - Every set has exactly 3 cards, 5 rows, one `house` row and one `private` row. Every row currency is in `PER_BASE`. `COUNTRY_SETS.gh.headline` and `.sub` equal the spec strings verbatim.
- [ ] **Step 2:** Run `npx vitest run src/components/landing/__tests__/countries.test.ts`. Expected: FAIL (module missing).
- [ ] **Step 3:** Implement. `chosenCountry` defaults `tz` from `Intl.DateTimeFormat().resolvedOptions().timeZone` and `langs` from `navigator.languages`, and guards all storage access with try/catch.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit: `feat(landing): Ghana, Nigeria and India sample sets with browser-only detection`.

### Task 4: Passbook hero (replaces the playground)

**Files:**
- Create: `frontend/src/components/landing/passbook.ts` and `frontend/src/components/landing/PassbookHero.tsx`
- Delete: `frontend/src/components/landing/PlaygroundPanel.tsx`, `playground.ts` and `__tests__/playground.test.ts` (superseded; `sample.json` and `sampleMath.ts` go too if nothing else imports them, otherwise they stay)
- Test: `frontend/src/components/landing/__tests__/passbook.test.ts`

**Interfaces:**
- Consumes: `CountrySet`, `PER_BASE` and `Scope` from Task 3; `convert` from `sampleMath.ts` (move it into `passbook.ts` if `sampleMath.ts` is deleted).
- Produces:
  ```ts
  export type Viewer = 'you' | 'mum' | 'nominee'
  export interface PassbookLine { who: string; label: string; currency: string; amount: number; shown: number; visible: boolean }
  export interface PassbookPage { lines: PassbookLine[]; total: number; currency: string; locked: boolean; readOnly: boolean }
  export function passbookView(set: CountrySet, viewer: Viewer, currency?: string): PassbookPage
  export function formatMoney(amount: number, currency: string): string   // Intl, 0 decimals, symbol form (GH₵, ₦, ₹, £, $, AED)
  ```

Viewer rules:
- `you` sees every line.
- `mum` sees `house` lines only. Every other line has `visible:false` and `shown:0`.
- `nominee` sees every line, with `readOnly:true` and `locked:true` (shown as "Opens only after the waiting period").
- `total` = the sum of `shown` converted to `currency` (default `set.home`) via `PER_BASE`, rounded to whole units.

- [ ] **Step 1: Write the failing tests.**
  - `passbookView(gh,'you').total` equals the rounded sum of all five rows converted to GHS.
  - `passbookView(gh,'mum').total` equals the House Fund converted to GHS, and exactly one line is visible.
  - The nominee view has `locked && readOnly`, and its total equals the `you` total.
  - `passbookView(gh,'you','GBP').currency==='GBP'`.
  - `formatMoney(92000,'GHS')` contains `92,000` and `GH₵`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement `passbook.ts`.
- [ ] **Step 4: Build `PassbookHero({ set }: { set: CountrySet })`.**
  - **Left:** the H1 (`set.headline`) and sub, then the buttons "Create free account" (`startLogin({ signup: true })`) and "See how sharing works" (`href="#sharing"`), then the line "Free for ever, every feature. No ads. Your data is never sold."
  - **Right:** a passbook page on paper with a gold offset edge (the mockup's option C).
    - The rows, then the family total (with `landing-total` animation on change).
    - "My private part: only me" with a lock on the private row.
    - A stamp: "Nominee: {set.nominee} can request access if something happens to me".
    - A segmented "Who is looking?" switch (You / Mum / {nominee} (nominee)) as a radiogroup.
    - A small currency select: home, GBP, USD, plus AED for India.
    - In the Mum view, hidden lines read "Not shared with Mum" and show 0. The nominee view puts a stamp-red "Read only. Opens only after the waiting period" across the page.
  - Headline font: Libre Caslon Display.
- [ ] **Step 5:** Run `npx vitest run` and `npx tsc -b --noEmit`. Expected: PASS.
- [ ] **Step 6:** Commit: `feat(landing): passbook hero with who-is-looking switch`.

Ruling (plan): the passbook hero **replaces** the salary/private-% playground. The playground's Dubai/AED salary story is the familya-like framing being retired. Its idea, that a member sees 0 for parts not shared, lives on in the Mum view. Cost if wrong: the old panel is in git history (`3a23ff5`) and can be restored below the hero.

### Task 5: Page structure, routes, switcher and home sections

**Files:**
- Modify: `frontend/src/components/landing/audiences.ts` (new audiences, redirects, sources), `frontend/src/components/landing/Landing.tsx` (section order, header, switcher), `frontend/src/App.tsx:107-110,202` (redirect + source), `frontend/src/components/landing/AccessCard.tsx` (set names), `frontend/src/theme.css` (`.landing*` classes to passbook colours; keep the `.dark .landing` guard, recoloured)
- Create: `frontend/src/components/landing/HomeSections.tsx` (`FreeBand`, `ThreeCards`, `TrustRow`, `NomineeBlock`, `SharingBlock`), `frontend/src/components/landing/CountrySwitcher.tsx`
- Test: `frontend/src/components/landing/__tests__/audiences.test.ts` (rewrite)

**Interfaces:**
- Consumes: Task 3 (`COUNTRY_SETS`, `chosenCountry`, `rememberCountry`, `Country`); Task 4 (`PassbookHero`).
- Produces:
  ```ts
  export type Audience = 'home' | 'ghana' | 'nigeria' | 'india' | 'family-business' | 'nominee' | 'self-hosting'
  export function resolvePublicPath(pathname: string): { audience: Audience; redirectTo?: string; source: string }
  // source: 'page-<audience>' ; for /families → { audience:'ghana', redirectTo:'/ghana', source:'page-families' }
  //                             for /business → { audience:'family-business', redirectTo:'/family-business', source:'page-business' }
  //                             home → source 'home' (no source captured, as today)
  export function countryFor(audience: Audience): Country | null   // ghana→gh, nigeria→ng, india→in, others null (use chosenCountry)
  ```
  `audienceFromPath` is removed. App uses `resolvePublicPath`: if `redirectTo`, call `history.replaceState(null, '', redirectTo)`. Source capture keeps the `page !== 'home'` rule using `source`.

Home order (`/`, `/ghana`, `/nigeria`, `/india`):
1. PassbookHero.
2. FreeBand: "Free, and staying that way" with the existing PROMISES list.
3. ThreeCards (`set.cards`).
4. TrustRow, five items with simple line icons: "Receipts attached", "Vault for documents", "Log of who changed what", "Nominee access", "Export anytime".
5. NomineeBlock: heading "If something happens to you, your family isn't left guessing". Two lines from the `/nominee` copy (Task 6), then a link "How nominee access works" to `/nominee`.
6. SharingBlock (`id="sharing"`): a table with Person / Sees / Can change.
   - Rows: "Mum: House Fund | Nothing"; "{business.staff}: Shop sales | Shop entries"; "{business.accountant}: Journals | Adjusting journals".
   - Before writing, check each row against the backend role permissions (`backend/app/services/permissions*` / roles seed). Reword any row that the code doesn't support, and ledger the change.
7. FeatureBoard (existing).
8. Steps, the self-hosting teaser, the closing call to action and the footer, as today.

**Header nav:** Ghana-first audience links ("Family business", "Nominee access", "On your own server"), then Features, Sign in, Create free account, and the CountrySwitcher (a `<select>` labelled "Country", options Ghana / Nigeria / India).
- On `/` the switcher re-renders in place and calls `rememberCountry`.
- On a country page it navigates to that country's path.

**Page titles and descriptions** are new and unique for `home`, `ghana`, `nigeria`, `india`, `family-business` and `nominee`. `self-hosting` stays.

- [ ] **Step 1: Write the failing tests.**
  - `resolvePublicPath('/families')` deep-equals `{audience:'ghana',redirectTo:'/ghana',source:'page-families'}`.
  - `resolvePublicPath('/business/').redirectTo==='/family-business'`.
  - `resolvePublicPath('/nigeria').source==='page-nigeria'`.
  - `resolvePublicPath('/nominee').audience==='nominee'`.
  - `resolvePublicPath('/transactions').audience==='home'`.
  - `countryFor('india')==='in'`, `countryFor('home')===null`.
  - Titles and paths are unique across `AUDIENCES`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement `audiences.ts`, then App wiring, then the components and the CSS recolour. Remove every Indian name from AccessCard in favour of the set's `business` names.
- [ ] **Step 4:** Run `npx vitest run`, `npx tsc -b --noEmit` and `npm run build`. Expected: PASS.
- [ ] **Step 5:** Commit: `feat(landing): Ghana-first home, country pages, switcher and redirects`.

### Task 6: Nominee and family-business pages

**Files:**
- Create: `frontend/src/components/landing/NomineePage.tsx`, `frontend/src/components/landing/FamilyBusinessPage.tsx`
- Modify: `frontend/src/components/landing/Landing.tsx` (render them for their audiences)
- Test: `frontend/src/lib/__tests__/nominee.test.ts` (add cases)

**Interfaces:**
- Consumes: `Audience`, `resolvePublicPath` (Task 5); `chosenCountry`, `COUNTRY_SETS` (Task 3); existing `keepNomineeToken` and `hasNomineeToken` from `@/lib/nominee`.

**`/nominee` copy, in order:**
- "If I die tomorrow, my family doesn't know where my money is. In Ghana or in London." (London and the home country come from the set; India reads "In India or in Dubai".)
- "My nominee can see everything, change nothing, and every vault entry she opens is logged."
- "I set 14 days. If she requests access and I don't refuse, it opens. If I'm fine, I cancel it."
- "It's not a will. It hands over visibility, not ownership."
- Then: "How it works" (invite → they accept → they request → the waiting period runs → access opens read-only, or you refuse), and the call to action.
- If you find code showing that attachment opens are logged, "every vault entry" may revert to "every document". Ledger it either way.

**`/family-business`:**
- The marketer's line, verbatim for Ghana, with names from `set.business`: "My staff can enter shop sales. They cannot see warehouse stock or my full amounts. My accountant sees journals only."
- Then the reworked business highlights and the AccessCard. Check them against the roles, as in Task 5 step 3.

- [ ] **Step 1: Write the failing tests.**
  - `keepNomineeToken('?token=abc')===true`, and afterwards `hasNomineeToken()===true`.
  - `resolvePublicPath('/nominee')` → `nominee` with no redirect.
  - Read `App.tsx` as text and assert the `hasNomineeToken()` check appears before the `<Landing` render. This is a regression guard for Review Focus 1.
- [ ] **Step 2:** Run. Expected: the source-order case passes already, and the new resolver cases pass after Task 5. If all pass at once, note in the ledger that this task's tests are guards, not RED.
- [ ] **Step 3:** Build both pages.
- [ ] **Step 4:** Run `npx vitest run` and `npx tsc -b --noEmit`. Expected: PASS.
- [ ] **Step 5:** Commit: `feat(landing): nominee and family-business pages`.

### Task 7: WhatsApp share

**Files:**
- Create: `frontend/src/lib/whatsapp.ts`, `frontend/src/components/WhatsAppShare.tsx`
- Modify: `frontend/src/components/Members.tsx` (`InviteForm` success message), `frontend/src/components/Nominees.tsx:64` (add success), `frontend/src/components/InviteLink.tsx` (beside Copy link)
- Test: `frontend/src/lib/__tests__/whatsapp.test.ts`

**Interfaces:**
- Produces:
  ```ts
  export function inviteText(kind: 'member' | 'nominee', email: string, origin: string): string
  export function referralText(link: string): string
  export function whatsappUrl(text: string): string   // 'https://wa.me/?text=' + encodeURIComponent(text)
  export function WhatsAppShare({ text }: { text: string }): JSX.Element  // <a target="_blank" rel="noopener noreferrer">Share on WhatsApp</a>
  ```

Exact text:
- **member:** "I've added you to our family books on WorthWise. Look for the invite email sent to {email}, then sign in at {origin}."
- **nominee:** "I've added you as my nominee on WorthWise. Look for the email sent to {email}, then sign in at {origin}."
- **referral:** "I keep our family money on WorthWise: every currency in one total, free. Join me here: {link}"

- [ ] **Step 1: Write the failing tests.**
  - `inviteText('member','a+b@x.com','https://worthwise.marketmantra.tech')` equals the member string exactly.
  - `decodeURIComponent(whatsappUrl(t).split('text=')[1])===t` for a `t` containing `+`, `&` and `₵`.
  - Neither invite text contains `token` or `?`.
  - The nominee text contains "as my nominee".
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement. Show `WhatsAppShare` after a successful member invite and after a nominee add (using `window.location.origin`), and next to the referral Copy button. Log nothing.
- [ ] **Step 4:** Run `npx vitest run` and `npx tsc -b --noEmit`. Expected: PASS.
- [ ] **Step 5:** Commit: `feat(sharing): share invites and your referral link on WhatsApp`.

Ruling (plan): the referral link (`InviteLink`) also gets a WhatsApp button. It is a personal link built to be shared, carries no invite secret, and is the most direct fit for the marketer's "WhatsApp share for invites". Cost if wrong: remove one button.

### Task 8: Install prompt

**Files:**
- Create: `frontend/src/lib/install.ts`, `frontend/src/components/InstallButton.tsx`
- Modify: `frontend/src/main.tsx` (call `captureInstallPrompt(window)` before render), `frontend/src/App.tsx` (header), `frontend/src/components/landing/Landing.tsx` (header)
- Test: `frontend/src/lib/__tests__/install.test.ts`

**Interfaces:**
- Produces:
  ```ts
  export function isIosSafari(ua: string): boolean          // iPhone|iPad|iPod and Safari, not CriOS/FxiOS/EdgiOS
  export function isStandalone(win: Window): boolean        // display-mode: standalone or navigator.standalone
  export function captureInstallPrompt(win: Window): void   // listens for beforeinstallprompt, preventDefault, keeps the event
  export function useInstall(): { canInstall: boolean; install: () => Promise<void>; showIosHint: boolean; dismissIosHint: () => void }
  // iOS hint dismissal key: 'ww-ios-hint-dismissed'
  ```

UI:
- `InstallButton` shows "Install WorthWise" when `canInstall`.
- On iOS Safari, when not standalone and not dismissed, it shows the one-time hint "Tap Share, then Add to Home Screen" with a close button.
- Otherwise it renders nothing.

- [ ] **Step 1: Write the failing tests.**
  - `isIosSafari` is true for a Safari iPhone UA and false for CriOS, desktop Safari and Android Chrome.
  - Dismissal is written under `ww-ios-hint-dismissed` and read back.
  - `captureInstallPrompt` on a fake window: dispatching a `beforeinstallprompt` Event calls `preventDefault`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement. No service worker.
- [ ] **Step 4:** Run `npx vitest run` and `npx tsc -b --noEmit`. Expected: PASS.
- [ ] **Step 5:** Commit: `feat(pwa): install button and iPhone add-to-home hint`.

Ruling (plan): no service worker. Current Chrome installs a site with a valid manifest and icons without one, and it keeps finance data from ever being cached. Cost if wrong: on a browser that insists on one, the button does not appear and the iOS hint still works. A fetch-through worker with no caching can be added later.

### Task 9: Whole-release check

- [ ] **Step 1:** From `frontend/`, run `npx vitest run`, `npx tsc -b --noEmit` and `npm run build`. Expected: all pass.
- [ ] **Step 2:** From `backend/`, run `uv run pytest tests -q --ignore=tests/integration -p no:cacheprovider`. Then run the full integration suite once (command in `worthwise-deploy` memory / ledger; needs Docker `ww-pg`). Expected: all pass. `test_independence` must pass with the new landing data.
- [ ] **Step 3:** Run `npm run preview` and check in a browser at 390 and 1280 px:
  - `/`, `/ghana`, `/nigeria`, `/india`, `/nominee`, `/family-business`, `/self-hosting`, `/families` (→ `/ghana`) and `/business`;
  - the viewer switch and the currency switch;
  - the country switcher;
  - the signed-in app in light and dark themes (dashboard, entries, reports);
  - nothing clipped, focus visible, reduced motion respected.
  Fix what you find, with a test where the bug is logic.
- [ ] **Step 4:** Commit any fixes. Do not merge or push.
