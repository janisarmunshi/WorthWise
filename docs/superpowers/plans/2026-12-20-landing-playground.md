# Landing Playground Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The public landing page opens with a working playground on sample books, and lists every feature, built, in progress or planned, on a filterable board with small live controls.

**Architecture:**
- **Pure modules** do all the maths and hold all the data, each unit-tested:
  - `playground.ts` for the sample books;
  - `features.ts` for the feature list;
  - `guides.ts` for today's guide text;
  - `demos.ts` for the tile controls.
- **Thin React components** render them: `Playground`, `FeatureBoard`, `TileDemo`, `GuidePanel`.
- `Landing.tsx` is recomposed around them. Nothing calls the network.

**Tech Stack:** React + TypeScript + Tailwind, vitest. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-20-landing-playground-design.md`

## Global Constraints

- **No network calls and no tracking.** Nothing a visitor types leaves the page.
- **Keep the brand:** colours `#0E3B39` (teal), `#E8C47C` / `#B07D22` (brass), `#EEF4F0` (mint); fonts via the existing classes `landing-display` (Bricolage Grotesque) and `.landing` (IBM Plex Sans). The page stays light even when the app's dark theme is on.
- **Motion** only answers the visitor's action. Reuse `.landing-total`. Nothing moves on its own, and `prefers-reduced-motion` turns all of it off.
- **Copy, verbatim:**
  - Playground label: `Sample books. Nothing you type leaves this page.`
  - Secondary amounts are described as `a private part only you and the people you choose can see`.
  - Viewers: `You (owner)` and `Your brother`.
- **Statuses:** `built` | `progress` | `planned`, labelled `Built` / `In progress` / `Planned`.
  - Primary and secondary is `progress`.
  - WhatsApp reminders and the daily rate feed are `planned`.
  - Dark mode is `built`.
  - "Decided against" items never appear: tags, payroll, invoicing, bank feeds, tax filing, native apps, scheduled reports, legal wills.
- **Search-result titles and descriptions** per page stay as in `audiences.ts`.
- **Accessibility:**
  - The filter chips are a radio group.
  - The guide panel is a dialog: focus moves in, Escape closes it, and focus returns to the opening link.
  - Keyboard focus is visible on both backgrounds (`landing-focus` / `landing-focus-light`).
- **Where to work.** In a separate worktree at `C:/Janisar/Projects/MarketMantra/wothWise-landing`, on branch `landing-playground` cut from `main`. Run `npm ci` in its `frontend/`.
  - This branch is released together with `equal-secondary-parts`, never before.
  - Do not merge, push or deploy.
- **Commit messages** end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Salary input:** empty, letters, commas or a negative number. The table shows no NaN and treats the value as 0, and commas are stripped. Test: Task 1 `ignores what is not a number`.
2. **A private part of 0% or 60%:** no negative primary, and the rows still add up. Test: Task 1 `the slider ends add up`.
3. **Rounding after conversion:** every row's and the net worth's Total equals the rounded Primary + the rounded Secondary in GHS, INR, AED and USD. Test: Task 1 `every currency adds up after rounding`.
4. **A filter with no matches** shows a plain sentence, not an empty grid. Today every filter has items, but a status change could empty one. Test: Task 3 `filterFeatures returns nothing for an unused status`, plus the empty-state sentence in Task 4.
5. **A tile's guide id that no longer exists** must not open an empty panel. Test: Task 3 `every guide id exists`.

---

### Task 1: The playground's maths

**Files:**
- Create: `frontend/src/components/landing/playground.ts`
- Test: `frontend/src/components/landing/__tests__/playground.test.ts`

**Interfaces:**
- Consumes: `convert` from `./sampleMath`; `sample.json` (accounts, `per_base`).
- Produces:

```ts
export type Viewer = 'owner' | 'member'
export interface PlayInput { salary: string; privatePct: number; viewer: Viewer; currency: string }
export interface PlayRow { name: string; primary: number; secondary: number; total: number }
export interface PlayBooks { rows: PlayRow[]; netWorth: { primary: number; secondary: number; total: number }; salaryPrimary: number; salarySecondary: number }
export function parseSalary(raw: string): number            // commas stripped; NaN/negative -> 0; whole units
export function playgroundBooks(input: PlayInput): PlayBooks
```

- **Rules (from the spec):**
  - The salary in AED splits into `secondary = round(salary * pct / 100)` and `primary = salary - secondary`.
  - The salary lands in the Dubai account (`currency === 'AED'`), so that row is `18,500 + primary` plus `secondary`. All other rows are Primary only.
  - Each part is converted with `convert` and rounded to whole units. `total = primary + secondary`.
  - With `viewer === 'member'`, every secondary is 0.
  - Net worth is the sum of the rounded parts.

- [ ] **Step 1: Write the failing tests**

```ts
describe('playground books', () => {
  const at = (o: Partial<PlayInput>) => playgroundBooks({ salary: '100000', privatePct: 30, viewer: 'owner', currency: 'AED', ...o })
  it('splits the salary in the Dubai account', () => {
    const dubai = at({}).rows.find((r) => r.name.includes('Dubai'))!
    expect([dubai.primary, dubai.secondary, dubai.total]).toEqual([88500, 30000, 118500])
  })
  it('the brother sees no secondary and a smaller net worth', () => {
    const b = at({ viewer: 'member' })
    expect(b.rows.every((r) => r.secondary === 0 && r.total === r.primary)).toBe(true)
    expect(b.netWorth.total).toBeLessThan(at({}).netWorth.total)
  })
  it('every currency adds up after rounding', () => {
    for (const currency of ['GHS', 'INR', 'AED', 'USD']) {
      const { rows, netWorth } = at({ currency })
      for (const r of rows) expect(r.total).toBe(r.primary + r.secondary)
      expect(netWorth.primary).toBe(rows.reduce((s, r) => s + r.primary, 0))
      expect(netWorth.total).toBe(netWorth.primary + netWorth.secondary)
    }
  })
  it('the slider ends add up', () => {
    expect(at({ privatePct: 0 }).netWorth.secondary).toBe(0)
    expect(at({ privatePct: 60 }).salaryPrimary).toBe(40000)
  })
  it('ignores what is not a number', () => {
    expect(parseSalary('1,00,000')).toBe(100000)
    expect(parseSalary('abc')).toBe(0)
    expect(parseSalary('-5')).toBe(0)
  })
})
```

- [ ] **Step 2: Run the tests.** From `frontend/`: `npx vitest run src/components/landing/__tests__/playground.test.ts`. Expected: FAIL (module not found).
- [ ] **Step 3: Implement** `playground.ts` as in Interfaces.
- [ ] **Step 4: Run the tests again.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(landing): sample books for the playground`.

---

### Task 2: The playground at the top of the home page

**Files:**
- Create: `frontend/src/components/landing/Playground.tsx`
- Modify: `frontend/src/components/landing/Landing.tsx` (remove `HOME_SLIDES`, `QuickPick`, the "Also included" paragraph; home renders `Playground`)
- Modify: `frontend/src/components/landing/Hero.tsx` (one message only: drop slides, timer, dots, the `zero` visual; signature `Hero({ page }: { page: AudiencePage })`)
- Delete: `frontend/src/components/landing/QuickPick.tsx`, `frontend/src/components/landing/ZeroCard.tsx`
- Modify: `frontend/src/theme.css` (landing rules only, if needed)

**Interfaces:**
- Consumes: `playgroundBooks`, `parseSalary`, `Viewer` (Task 1).
- Produces: `Playground()`, a self-contained `<section id="try">` on the dark band.

- [ ] **Step 1: Build `Playground`.**
  - **Left side:** the home headline `All your money, in every currency, adding up.`, the intro from `AUDIENCES.home.intro`, and the Create free account and Sign in buttons as in today's Hero.
  - **Right side:** a light panel with:
    - the label (exact copy) and a live mark;
    - a salary input (`inputMode="decimal"`, AED suffix, default `100000`);
    - a range from 0 to 60 in steps of 5, default 30, showing Primary and Secondary in AED;
    - the viewer and currency segmented controls, as radio groups with `aria-checked`;
    - a line under the viewer explaining what that viewer sees;
    - the table with Primary | Secondary | Total and a Net worth row. Secondary cells are brass when non-zero, muted when 0;
    - the net worth figure, keyed on `currency + viewer + total` so `.landing-total` replays.
  - Format money with `Intl.NumberFormat(currency === 'INR' ? 'en-IN' : 'en-US', { maximumFractionDigits: 0 })`.
  - **On a phone,** the controls stack above the table.
- [ ] **Step 2: Recompose `Landing`.**
  - Home renders `<Playground />`. Audience pages render `<Hero page={page} />`.
  - Delete `QuickPick.tsx` and `ZeroCard.tsx`, and every reference to them.
- [ ] **Step 3: Verify.** From `frontend/`, `npx tsc -b --noEmit` and `npx vitest run` are green. `grep -rn "QuickPick\|ZeroCard\|HOME_SLIDES" src` prints nothing.
- [ ] **Step 4: Commit** `feat(landing): a playground on sample books opens the home page`.

---

### Task 3: Every feature as data

**Files:**
- Create: `frontend/src/components/landing/guides.ts` (move `GUIDES` and `Guide` out of `FeatureGuide.tsx` unchanged, except the `import` guide, which names CSV, OFX and QIF files)
- Create: `frontend/src/components/landing/features.ts`
- Test: `frontend/src/components/landing/__tests__/features.test.ts`

**Interfaces:**
- Produces:

```ts
// guides.ts
export interface Guide { id: GuideId; title: string; what: string; steps: string[]; tip: string }
export type GuideId = 'currencies' | 'projects' | 'entries' | 'recurring' | 'import' | 'budgets' | 'loans' | 'reports' | 'investments' | 'sharing' | 'nominee' | 'safety'
export const GUIDES: Guide[]
// features.ts
export type Status = 'built' | 'progress' | 'planned'
export type Area = 'ledger' | 'currencies' | 'sharing' | 'banks' | 'recurring' | 'investments' | 'budgets' | 'reports' | 'protection' | 'security' | 'experience'
export type DemoId = 'loan' | 'nominee' | 'budget' | 'investment' | 'import' | 'vault' | 'drill' | 'reminder'
export interface Feature { id: string; area: Area; title: string; line: string; status: Status; guide?: GuideId; demo?: DemoId }
export const AREAS: { id: Area; title: string }[]      // in the spec's order
export const STATUS_LABEL: Record<Status, string>      // Built / In progress / Planned
export const FEATURES: Feature[]                        // the spec's itemised list, one entry per line
export function filterFeatures(list: Feature[], status: Status | 'all'): Feature[]
export function countByStatus(list: Feature[]): Record<Status | 'all', number>
```

- **`FEATURES`** is built line by line from "The itemised list" in the spec: area, title, status (B, W, P), and a one-line `line` written in the same plain voice.
- **Guides.** Attach `guide` where today's guide covers the feature: currencies, projects, entries, recurring, import, budgets, loans, reports, investments, sharing, nominee, safety.
- **Demos.** Attach `demo` to: the loans line (`loan`), "Nominees per project" (`nominee`), the category budgets line (`budget`), the cost/gains line (`investment`), the statement import line (`import`), the encrypted vault line (`vault`), the comparison/drill line (`drill`) and email reminders to a borrower (`reminder`).

- [ ] **Step 1: Write the failing tests**

```ts
it('every feature has a known area and status', ...)              // AREAS ids, STATUS_LABEL keys
it('counts match the list', () => {
  const c = countByStatus(FEATURES)
  expect(c.built + c.progress + c.planned).toBe(FEATURES.length)
  expect(c.all).toBe(FEATURES.length)
  expect(filterFeatures(FEATURES, 'planned')).toHaveLength(c.planned)
})
it('filterFeatures returns nothing for an unused status', () =>
  expect(filterFeatures(FEATURES.filter((f) => f.status !== 'progress'), 'progress')).toEqual([]))
it('primary and secondary is in progress; WhatsApp and the rate feed are planned; dark mode is built', ...)
it('nothing decided against is listed', () => {
  const banned = /\b(tags?|payroll|invoic|bank feeds?|tax filing|native app|scheduled report|legal will)/i
  expect(FEATURES.filter((f) => banned.test(`${f.title} ${f.line}`))).toEqual([])
})
it('every guide id exists', () =>
  expect(FEATURES.filter((f) => f.guide && !GUIDES.some((g) => g.id === f.guide))).toEqual([]))
it('ids are unique and eight features carry a demo', ...)
it('the import guide names CSV, OFX and QIF', ...)
```

- [ ] **Step 2: Run the tests.** Command: `npx vitest run src/components/landing/__tests__/features.test.ts`. Expected: FAIL (module not found).
- [ ] **Step 3: Implement** `guides.ts` and `features.ts`. `FeatureGuide.tsx` imports `GUIDES` from `guides.ts` until Task 4 removes it.
- [ ] **Step 4: Run the tests again,** plus `npx tsc -b --noEmit`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(landing): every feature and its status as data`.

---

### Task 4: The feature board and its guide panel

**Files:**
- Create: `frontend/src/components/landing/FeatureBoard.tsx`, `frontend/src/components/landing/GuidePanel.tsx`
- Modify: `frontend/src/components/landing/Landing.tsx` (the nav link `How it works` → `Features` with `href="#features"`; the strip; the board on every page in place of `<FeatureGuide />`)
- Delete: `frontend/src/components/landing/FeatureGuide.tsx`

**Interfaces:**
- Consumes: `FEATURES`, `AREAS`, `STATUS_LABEL`, `filterFeatures`, `countByStatus` and `GUIDES` (Task 3).
- Produces:
  - `FeatureBoard()`, a `<section id="features">`;
  - `GuidePanel({ guide, onClose }: { guide: Guide; onClose: () => void })`;
  - a slot for demos, `renderDemo?: (id: DemoId) => ReactNode`, which Task 5 fills.

- [ ] **Step 1: The strip.** Four facts in one row (two on a phone), between the playground or hero and the board:
  - `3 zeros` – No price, no ads, no data sold
  - `Any currency` – Totals in the one you think in
  - `Access per project` – Each person sees only their part
  - `Nominees` – Your family can step in if needed
- [ ] **Step 2: The board.**
  - **Heading:** `Everything WorthWise does, and what's coming`.
  - **Filter chips:** `All`, `Built`, `In progress`, `Planned`, each with its count from `countByStatus`, as a `role="radiogroup"`.
  - **Tiles** are grouped under the area titles; areas with no tile under the current filter are skipped. Each tile has:
    - a title and its line;
    - a status pill: green for Built, blue for In progress, brass for Planned;
    - for Planned tiles, a dashed border and a hatched background;
    - `How it works` when `guide` is set, which opens `GuidePanel`.
  - **Empty filter:** the sentence `Nothing here right now.`
- [ ] **Step 3: The panel.**
  - `GuidePanel` is a `role="dialog"` with `aria-modal` and `aria-labelledby`.
  - It shows the guide's `what`, the numbered `steps` and the `tip`.
  - Focus goes to the close button on open. Escape and the close button close it. Focus returns to the link that opened it.
- [ ] **Step 4: Verify.** `npx tsc -b --noEmit` and `npx vitest run` are green. `grep -rn "FeatureGuide\|ww-guide\|How it works</a>" src` prints nothing.
- [ ] **Step 5: Commit** `feat(landing): a board of every feature, filterable by status`.

---

### Task 5: Small working controls on eight tiles

**Files:**
- Create: `frontend/src/components/landing/demos.ts`, `frontend/src/components/landing/TileDemo.tsx`
- Modify: `frontend/src/components/landing/FeatureBoard.tsx` (pass `renderDemo`)
- Test: `frontend/src/components/landing/__tests__/demos.test.ts`

**Interfaces:**
- Consumes: `DemoId` (Task 3) and the `renderDemo` slot (Task 4).
- Produces:

```ts
export function monthsToRepay(principal: number, annualRatePct: number, emi: number): number  // whole months, rounded up; Infinity when emi <= monthly interest
export function budgetState(spent: number, budget: number): 'under' | 'near' | 'over'        // near from 90%
export function holdingGain(units: number, buy: number, now: number): { amount: number; pct: number }
export function TileDemo({ id }: { id: DemoId }): JSX.Element
```

- **What each control does:**
  - **Loan:** ₹23,50,000 at 8.5% with a ₹25,000 EMI. A "Prepay ₹2,00,000" switch shows the months left before and after.
  - **Nominee:** a "90 days without signing in" switch shows "Handover starts after the waiting period you set".
  - **Budget:** a slider for spent against a ₹20,000 budget, labelled under, near or over.
  - **Investment:** a current-price slider from ₹80 to ₹160, against 100 units bought at ₹100, shows the gain and its %.
  - **Import:** CSV, OFX and QIF chips each show one parsed sample line.
  - **Vault:** "Reveal" shows a masked sample number and a line saying "Reveal logged: you, just now".
  - **Drill:** clicking a sample figure lists the two sample entries behind it.
  - **Reminder:** a preview of the sample email reminder.
- All sample data is fictional, and every control works on the keyboard.

- [ ] **Step 1: Write the failing tests**

```ts
it('repays with no interest in principal / emi months', () => expect(monthsToRepay(1200, 0, 100)).toBe(12))
it('prepaying shortens the loan', () =>
  expect(monthsToRepay(2150000, 8.5, 25000)).toBeLessThan(monthsToRepay(2350000, 8.5, 25000)))
it('an EMI below the interest never repays', () => expect(monthsToRepay(2350000, 8.5, 10000)).toBe(Infinity))
it('budget turns near at 90% and over above 100%', () => {
  expect([budgetState(17000, 20000), budgetState(18000, 20000), budgetState(20001, 20000)]).toEqual(['under', 'near', 'over'])
})
it('gain and percent', () => expect(holdingGain(100, 100, 130)).toEqual({ amount: 3000, pct: 30 }))
```

- [ ] **Step 2: Run the tests.** Command: `npx vitest run src/components/landing/__tests__/demos.test.ts`. Expected: FAIL.
- [ ] **Step 3: Implement** `demos.ts`, then `TileDemo`, and wire it through `renderDemo`.
- [ ] **Step 4: Run the tests again,** plus `npx tsc -b --noEmit`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(landing): eight features you can try on their tiles`.

---

### Task 6: The rest of the page, tightened, and a look in the browser

**Files:**
- Modify: `frontend/src/components/landing/Landing.tsx` (the Free for ever, Own server, Three steps, Your books stay yours and footer sections, restyled; text unchanged)
- Modify: `frontend/src/theme.css` (landing rules only)

- [ ] **Step 1: Restyle the kept sections.**
  - **What to change:** fewer full-width bands, and no three equal columns of heading-plus-paragraph. For example:
    - the promises as one horizontal ledger-style row;
    - the three steps as a numbered line, since they really are a sequence;
    - the security band kept dark, as the closing call to action.
  - **What stays:** the text and the links, exactly as they are.
- [ ] **Step 2: Look at it.**
  - **How:** run the dev server (`run` skill) and check `/`, `/families`, `/business` and `/self-hosting` at 390 px and 1280 px wide.
  - **Check that:**
    - the playground stacks on a phone;
    - there's no sideways scroll except inside the table;
    - the panel opens and closes with the keyboard;
    - focus is visible;
    - with reduced motion on, nothing animates.
  - Take screenshots at both widths and fix anything that collides.
- [ ] **Step 3: Verify.** `npx tsc -b --noEmit`, `npx vitest run` and `npm run build` are green.
- [ ] **Step 4: Commit** `feat(landing): the rest of the page in the new look`.
- [ ] **Step 5: Report back.** The branch waits for the primary and secondary release; it is not merged or deployed.
