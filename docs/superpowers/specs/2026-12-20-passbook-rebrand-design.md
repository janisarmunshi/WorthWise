# Passbook rebrand and Ghana-first landing — design

Date: 2026-12-20. Status: builder check done; awaiting owner approval.

## Why

- **The problem.** WorthWise looks and sounds too close to familya.io, a multi-currency household budgeting app. Familya uses calm screenshot pages and AED, INR and PHP. Our current teal and brass look uses Dubai and Pune sample books.
- **Marketing feedback,** which the owner agrees with. We undersell the product. The real story is **family continuity**:
  - nominee access;
  - sharing and roles per project;
  - the vault, the audit log and export.

  Ghanaian diaspora families are the first audience.
- **Success looks like:**
  - a visitor from Accra or London recognises themselves in three seconds;
  - nobody mistakes us for Familya;
  - nominee access reads as a headline;
  - the site, the app and the icon read as one brand.

## Decided by the owner

1. **Audience:** Ghana diaspora first. Geo-swap for other countries.
2. **Look:** "Heirloom passbook".
   - Colours: cocoa `#2B1D16`, paper `#EFE6D8`, gold `#C9A227`, stamp red `#B3261E`.
   - Type: Libre Caslon (Display for headings, Text for long copy).
   - Motifs: passbook pages with a gold offset edge, and a rubber-stamp mark.
   - Reference mockup: `docs/superpowers/specs/assets/2026-12-20-passbook-identity-directions.html`, option C. This is the source of truth for the palette, the passbook page with its gold offset edge, and the stamp. The logo mark is drawn fresh in that style.
3. **Scope of the look:** one brand across the site and the app. It is a token swap, so the app's screen layouts stay as they are.
4. **Geo-swap** comes from the visitor's own browser (time zone and language). There is no network lookup. A country switcher is offered, and each country has its own fixed page.
5. **Marketing points accepted:**
   - one hero, no carousel;
   - nominee access marketed on its own;
   - "Free, and staying that way" moved up;
   - three cards instead of six promises;
   - trust icons;
   - separate pages for Ghana, family business and nominee;
   - WhatsApp share for invites;
   - a PWA install prompt.
6. **Process:** work on branch `passbook-rebrand` cut from `main`. Merge to main only when the whole release is built and tested, and only when the owner asks. Never push.

## Approaches considered

**Look scope.**
- **(A) One brand, token swap across site and app.** Chosen. A medium job, and there is no brand jump at sign-in.
- (B) Website only. Fastest, but sign-up lands in an app that looks like another product.
- (C) Full app redesign. Too big; it could be a later project.

**Country detection.**
- **(A) Browser time zone and language.** Chosen. It is private, keeps the "nothing leaves this page" promise, and needs no server change.
- (B) Server IP lookup. More accurate, but it profiles visitors and needs a geo database.

## Non-goals and anti-goals

- **Non-goals:**
  - new app layouts;
  - offline mode;
  - IP geolocation;
  - new finance features;
  - producing the videos (the copy lines are provided for them).
- **Anti-goals:**
  - claiming anything the product does not do. Every claim on a page must match working code. Planned items stay marked "Planned".
  - tracking visitors;
  - anything that makes the brand read as Familya again: screenshot-led calm SaaS, or AED/INR/PHP in the default view.
  - breaking WCAG AA contrast.

## 1. Identity

- **Tokens.** The app's Tailwind palettes already read CSS variables (`tailwind.config.js`, `src/theme.css`). Remap them:
  - `slate` becomes warm cocoa neutrals, from paper to cocoa;
  - `emerald` (brand and primary actions) becomes the passbook brand ramp. Builder's call within the palette: cocoa ink for primary buttons, gold for highlights;
  - `amber`, `rose`, `sky` and `red` keep their meaning (warning, negative, info, error) but are re-tuned to sit with the palette. Rose and red move toward stamp red.
  - Dark theme = cocoa background with paper text.
  - Keep the documented rule in theme.css: text shades reach 4.5:1 on page, card and input backgrounds, in both themes.
- **Type.**
  - Headings use Libre Caslon Display, in the app and the site.
  - App body text and all figures stay in a clean sans with tabular numbers, for readability. Keep the current app body font unless it clashes. Builder's call.
  - Landing long copy may use Libre Caslon Text.
- **Logo.**
  - A new wordmark "WorthWise" in Caslon, plus a small mark: a passbook/stamp roundel containing a W.
  - Regenerate the icon set from the new SVG: favicon.svg/.ico, 16/32 PNG, apple-touch-icon 180 (full-bleed), 192/512 and maskable 512.
  - Update the theme-color and manifest colours to cocoa.
- **Landing's own palette.** The landing page uses fixed passbook colours whatever the app theme. The dark-mode leak guard from the last release (`.dark .landing …`) must keep working.

## 2. Landing restructure

### Country sets (sample data, all fictional)

| Set | Used when | Headline currencies | People |
|---|---|---|---|
| Ghana (default) | time zone Africa/Accra, Europe/London, America/*, or anything not matched below | GH₵, £ and $ | Ama (London), Kwame (Accra), Mum (shared House Fund), sister as nominee |
| Nigeria | time zone Africa/Lagos, or language `*-NG` | ₦, £ and $ | Adaeze (London), Chidi (Lagos), Mum, sister as nominee |
| India | time zone Asia/Kolkata, Asia/Calcutta or Asia/Dubai, or language `*-IN` | ₹, AED and $ | Ayesha (Dubai), Rahul (Pune), Mum, sister as nominee |

- The switcher choice is stored in localStorage only.
- `/ghana`, `/nigeria` and `/india` always show their set and ignore detection.
- Totals must be computed from the sample amounts at fixed sample rates. They must add up, so don't hard-code a figure.

### Home page (`/`), top to bottom

1. **Hero.** Copy from marketing, verbatim for Ghana. Other sets swap names and currencies.
   - H1: "Family money in GH₵, £ and $. One clear total."
   - Sub: "Savings in Accra, salary in London, land back home. Share the house fund with family, keep your private money private. No bank login."
   - Buttons: "Create free account" and "See how sharing works". The second anchors to the sharing section.
   - Below: "Free for ever, every feature. No ads. Your data is never sold."
   - **Hero visual:** a passbook page, not a wide table. It shows:
     - the people rows;
     - the family total in the set's home currency;
     - "My private part: only me";
     - "Nominee: my sister can request access if something happens to me" (stamp).
   - It stays interactive, reusing the playground logic. A "Who is looking?" switch offers You / Mum / Sister (nominee), and shows what each sees:
     - Mum sees the House Fund only, with private parts at 0;
     - the nominee view is read-only and marked "opens only after the waiting period".
   - A small currency switch is optional. Builder's call.
2. **Free band.** "Free, and staying that way" with its existing copy, moved directly under the hero.
3. **Three cards,** replacing the six promises. Ghana copy:
   - "Every currency, one total": "GH₵, £, $, €, CFA. Net worth in the currency you think in."
   - "A project for each country": "House in Ghana. Life in London. Kept apart, or seen together."
   - "Loans, land and property counted."
   - Other sets swap the currencies and places.
4. **Trust icon row:**
   - Receipts attached
   - Vault for documents
   - Log of who changed what
   - Nominee access
   - Export anytime
5. **Nominee block.** Headline and lines for the nominee story, linking to `/nominee`.
6. **Sharing block** (anchor target for "See how sharing works"). A roles table with set names: Mum sees House Fund; staff see Shop but not Warehouse; the accountant sees journals only.
7. Feature board (existing, restyled), steps, self-hosting, closing call to action, footer.

### New pages

- **`/nominee`.**
  - Lines to use, verbatim where true:
    - "If I die tomorrow, my family doesn't know where my money is. In Ghana or in London."
    - "My nominee can see everything, change nothing, and every document she opens is logged."
    - "I set 14 days. If she requests access and I don't refuse, it opens. If I'm fine, I cancel it."
    - "It's not a will. It hands over visibility, not ownership."
  - Checked against the code:
    - The waiting period can be 1, 7, 14 or 30 days (`WAIT_DAYS`; default 7), so the "14 days" line stands.
    - Every vault reveal is written to the audit log (`vaults.py`, `vault.reveal`), whoever opens it.
    - My call: the second line becomes "My nominee can see everything, change nothing, and every vault entry she opens is logged." The original said "every document", and only vault reveals are known to be logged. If the builder finds that attachment opens are logged too, the original wording may stay.
  - **Route clash.** `/nominee?token=…` is already the emailed nominee-accept link (`App.tsx:72`).
    - My call: the marketing page lives at `/nominee`, and only when there is no `token` in the URL.
    - With a token, the existing accept flow runs unchanged.
    - There is no backend change, and a test pins both cases.
- **`/family-business`.**
  - Ghana set: Shop in Accra, Warehouse in Kumasi; Ama (owner), Kwame (staff, Shop only), Efua (accountant, journals only).
  - Line: "My staff can enter shop sales. They cannot see warehouse stock or my full amounts. My accountant sees journals only."
  - Check the roles against the real permission model.
- **`/ghana`, `/nigeria`, `/india`:** the home page with the set fixed.
- **Existing routes:** `/families` redirects (client-side) to `/ghana`, and `/business` to `/family-business`. `/self-hosting` stays.
- **Search titles and descriptions:** each page gets its own, in `audiences.ts` or its successor.
- **Sign-up source.**
  - My call: new keys `page-ghana`, `page-nigeria`, `page-india`, `page-family-business` and `page-nominee`.
  - The old `page-families` and `page-business` keys keep counting when someone arrives through the redirect.
  - Only 4 sign-ups exist so far, so nothing comparable is lost.

## 3. WhatsApp invite share and install prompt

- **WhatsApp.** Where an owner invites a member or a nominee, add "Share on WhatsApp" after the invite is created.
  - It opens `https://wa.me/?text=<message>`.
  - **Checked against the code:**
    - Member invites are sent by authYantra (`members.py` `invite`), and the API returns no link.
    - Nominee invites are emailed with a secret token link.
    - Neither link reaches the browser.
  - **My call: the WhatsApp message is a nudge, never a link with a secret.** For example: "I've added you to our family books on WorthWise. Look for the invite email sent to <their email>, then sign in at https://worthwise.marketmantra.tech." For a nominee, use the same wording with "as my nominee".
  - The plain site address is the only link in it, and there is no backend change.
  - Don't log the message.
- **Install prompt.**
  - Capture `beforeinstallprompt` and show a small "Install WorthWise" button: in the signed-in app header or menu, and on the landing page.
  - On iOS Safari, show a one-time hint: "Tap Share, then Add to Home Screen". Dismissal is stored in localStorage.
  - The manifest exists. A service worker is needed only if a target browser requires one for installability. If it is added, it must not cache API responses (finance data must never be served stale), and only cache the static shell if needed.

## Constraints

- React+TS+Tailwind+vitest frontend. No backend changes are needed (checked for the invite share and the nominee route).
- No tracking and no new network calls on the landing page. Libre Caslon loads from Google Fonts, like the current fonts (my call: existing practice, and Libre Caslon is under the open font licence).
- The app's own screens, including anything after sign-in, use the app theme with the new tokens. Only the landing pages use fixed passbook colours.
- `prefers-reduced-motion` is respected. Keyboard focus is visible on both cocoa and paper backgrounds.
- The test `backend/tests/test_independence.py` exempts `components/landing` (sample books). Keep the new country sets inside that folder.

## Left to the builder

- Exact shade ramps, within the palette and the AA rule.
- Logo drawing details.
- Section spacing and responsive layout at 390 and 1280 px.
- Icon choices for the trust row.
- Whether the currency switch stays in the hero.

## Review and testing (owner's preference)

- Run the full backend suite once at the end, plus vitest, tsc and the build.
- Light review for copy and styling.
- A careful review only for the invite share (privacy) and for contrast.
- Check in a browser at 390 and 1280 px, in light and dark app themes, for Ghana, Nigeria and India.
