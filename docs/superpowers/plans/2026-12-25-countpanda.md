# CountPanda Release Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rename WorthWise to CountPanda, restyle the public pages in Bamboo pop, recolour the app's light mode, and prepare the move to countpanda.com and auth.marketyantra.com.

**Architecture:** Brand lives in a few shared places (theme tokens in `frontend/src/theme.css`, `components/brand/Logo.tsx`, `public/` icons and manifest, `landing/seo.ts` SITE); public pages carry hard-coded passbook hex colours that get swapped for Bamboo pop classes; the rename is a copy sweep with an allow-list of names that must not change. Server and authYantra changes are prepared as scripts and config, run only at go-live.

**Tech Stack:** React 19 + TS + Tailwind 3 + vitest; FastAPI + pytest; nginx/certbot on Ubuntu; authYantra (separate repo `C:\Janisar\Projects\MarketMantra\authYantra`).

**Spec:** `docs/superpowers/specs/2026-12-25-countpanda-design.md`

## Global Constraints

- Display name exactly `CountPanda` (one word, capital C and P).
- Main address `https://countpanda.com`; sign-in `https://auth.marketyantra.com`.
- Bamboo pop palette: page `#F4FBF6`, ink `#1A1A1A`, panels `#FFFFFF`, bamboo `#19B36B`, mango `#FFB627`, coral `#FF6B5E`, tints `#DDF5E8` `#FFF0CC` `#FFE1DE`. If white text on `#19B36B` is below 4.5:1, use one darker bamboo for every green that carries text (buttons, links, focus rings).
- Fonts: Bricolage Grotesque (headings, 800) and Figtree (body, 400/600), self-hosted (no request to fonts.googleapis.com / fonts.gstatic.com anywhere in the build).
- Dark mode token values (`.dark { ... }` in theme.css) unchanged; app dark headings keep IBM Plex Sans (self-hosted too, since Google Fonts goes).
- Never change: storage keys (`ww-*`, `worthwise-theme`), backup FORMAT `"worthwise-backup-2"`, borrower-link `_LINK_LABEL`, DB/service/folder names, `WW_*` env names, Python module names.
- Keep each Python file's own line endings. No secrets printed or committed. Nothing pushed, merged or deployed without the owner's say.
- Honesty rule: copy must match working code; content unchanged apart from the name.

## Review Focus

1. A page or email still says WorthWise (sweep missed a template string or prerendered HTML) → the rename tests in Task 4 scan source and built `dist/`.
2. Old passbook colours left on a public page (one cocoa band in a bright page) → Task 2 test scans landing and article files for the old hex list.
3. Text contrast drops under the new green/mango (mango text on white is unreadable) → Task 3 contrast test covers text tokens on page and card.
4. Dark mode accidentally recoloured → Task 3 test pins the `.dark` block byte-for-byte to its pre-change content.
5. Built bundle points at the old hosts or localhost → Task 6 bundle check greps `dist/` for `marketmantra.tech` and `localhost`.

---

### Task 1: Brand foundation (fonts, mark, icons, manifest)

**Files:**
- Modify: `frontend/package.json` (add `@fontsource-variable/bricolage-grotesque`, `@fontsource-variable/figtree`, `@fontsource/ibm-plex-sans` 400/500/600/700)
- Modify: `frontend/src/main.tsx` (import the font CSS), `frontend/index.html` (drop Google Fonts links, title `CountPanda: household and family-business books in every currency`, theme-color `#19B36B`)
- Modify: `frontend/src/components/brand/Logo.tsx`, `frontend/public/favicon.svg`, `frontend/scripts/icon-square.svg`, regenerated PNG/ICO icons via `scripts/make_icons.py`
- Modify: `frontend/public/site.webmanifest` (name/short_name `CountPanda`, theme_color `#19B36B`, background_color `#F4FBF6`)
- Test: `frontend/src/__tests__/brandAssets.test.ts`

**Interfaces:**
- Produces: `Mark({className})` and `Logo({size, tone, showName, className})` with the same props as today; `tone: 'paper'` renders the mark with light ears/patches for dark backgrounds. CSS variables `--font-heading: 'Bricolage Grotesque Variable', ...` and `--font-body: 'Figtree Variable', ...`.

- [ ] **Step 1: Rewrite brandAssets tests**: `'colours the manifest and the browser bar bamboo'` (manifest theme `#19B36B`, background `#F4FBF6`, index.html `name="theme-color" content="#19B36B"`, manifest name `CountPanda`); `'draws the panda mark in ink and bamboo, with nothing of the passbook stamp'` (favicon.svg contains `#1A1A1A` and `#19B36B`, not `#2B1D16`, not `#C9A227`); keep `'ships every icon the manifest names'`; new `'loads no fonts from Google'` (index.html has no `fonts.googleapis.com`/`fonts.gstatic.com`).
- [ ] **Step 2: Run** `npx vitest run src/__tests__/brandAssets.test.ts` → FAIL on colours, name and Google fonts.
- [ ] **Step 3: Implement**: panda mark SVG as in the approved mockup (ears, outlined face, eye patches with white zero rings, bamboo nose) in Logo.tsx and favicon.svg (32×32 viewBox; simplify the rings at 16px if they blur); square icon with the mark inside the maskable safe zone on `#F4FBF6`; fonts installed and imported; regenerate icons with `uv run --with resvg-py --with pillow python scripts/make_icons.py`.
- [ ] **Step 4: Run** the test → PASS; `npx tsc -b --noEmit` clean.
- [ ] **Step 5: Commit** `feat(brand): CountPanda panda mark, icons and self-hosted fonts`.

### Task 2: Public pages in Bamboo pop

**Files:**
- Modify: `frontend/src/theme.css` (the `.landing*` and `.article-body` rules), every file under `frontend/src/components/landing/*.tsx` that uses the old hex list, `frontend/src/articles/ArticlePages.tsx`, `frontend/src/components/InstallButton.tsx` (+ its test's colour expectation)
- Test: `frontend/src/components/landing/__tests__/palette.test.ts` (new)

**Interfaces:**
- Consumes: Task 1 fonts and `Logo`.
- Produces: landing utility classes renamed only where meaning changes: `.landing-display` (Bricolage 800, tight tracking), `.landing-book` (white panel, 2px ink outline, 22px radius, mango offset shadow; replaces `.landing-passbook`), `.landing-chip`, `.landing-focus` (bamboo outline on light), `.landing-focus-light` (mango outline on ink). Keep `.landing-total` animation and reduced-motion rule.

- [ ] **Step 1: Write the failing test** `palette.test.ts`: `'public pages use none of the passbook colours'`: reads every `.tsx` in `components/landing/`, `articles/ArticlePages.tsx` and the landing/article section of `theme.css`, and expects none of `#2B1D16 #EFE6D8 #C9A227 #8A6A12 #F7F2EA #B3261E #B8A88E #5E4A3C` (case-insensitive). Second test `'public pages use the Bamboo pop colours'`: Landing/PassbookHero sources together contain `#19B36B` (or the darker bamboo per Global Constraints) and `#FFB627`.
- [ ] **Step 2: Run** `npx vitest run src/components/landing` → the new test FAILS; existing landing tests pass.
- [ ] **Step 3: Implement** the restyle following the spec's "Decided: the Bamboo pop look": light page `#F4FBF6` throughout (no cocoa bands; the former dark sections become ink `#1A1A1A` panels only where contrast is the point, e.g. the closing "Your books stay yours" band, with mango focus rings); hero with soft mango/coral blobs; family book card as `.landing-book` with currency chips; pill buttons (bamboo primary, white with ink outline secondary); stamps become coral pills; article tables on `#F4FBF6` with light green rules. Keep all text, aria-live/aria-atomic on the total, focus visibility and reduced motion.
- [ ] **Step 4: Run** `npx vitest run src/components src/articles` → PASS; check `npm run build` and open `/`, `/ghana/`, `/families/`, `/articles/` locally at phone and desktop width (screenshots) for overflow and contrast.
- [ ] **Step 5: Commit** `feat(landing): Bamboo pop public pages`.

### Task 3: App recolour (light tokens only)

**Files:**
- Modify: `frontend/src/theme.css` (`:root` token values, header comment, `h1,h2,h3` font, the `.text-white.bg-amber-600` lines if needed), `frontend/src/index.css` (body font)
- Test: `frontend/src/__tests__/themeTokens.test.ts` (new)

**Interfaces:**
- Consumes: Task 1 font variables.
- Produces: same token names (`--c-slate-*`, `--c-emerald-*`, `--c-amber-*`, `--c-rose-*`, `--c-red-*`, `--c-sky-*`, `--c-indigo-*`, `--c-card`, `--c-gain`); emerald = bamboo scale with 500 ≈ `#19B36B`; amber = mango scale with 400 = `#FFB627`; rose/red = coral-to-deep-red (600 stays a clear loss/error red); slate = cool green-grey neutral with 50 = `#F4FBF6`; `--c-card: 255 255 255`.

- [ ] **Step 1: Write the failing test** `themeTokens.test.ts` parsing `:root` and `.dark` from theme.css: `'keeps the dark theme exactly as it was'` (the `.dark { ... }` block equals the string saved from `git show main:frontend/src/theme.css`, read via a fixture file `src/__tests__/fixtures/dark-theme.css` captured in this step); `'page background is the Bamboo pop page'` (`--c-slate-50` = `244 251 246`); `'light text tokens reach WCAG AA'`: contrast ≥ 4.5 for slate-500..900, emerald-600/700, rose-600, red-600, sky-700 against both `--c-slate-50` and `--c-card`, and white against emerald-600, rose-600, sky-700 (WCAG relative-luminance formula in the test).
- [ ] **Step 2: Run** `npx vitest run src/__tests__/themeTokens.test.ts` → FAIL on page colour (contrast may already pass).
- [ ] **Step 3: Implement** the new `:root` values meeting the test; headings use `--font-heading` (Bricolage), body Figtree; update the header comment to describe Bamboo pop.
- [ ] **Step 4: Run** the test, then the whole vitest suite (`npx vitest run --maxWorkers=4`, from PowerShell) → PASS; screenshot dashboard, a form and reports in light and dark.
- [ ] **Step 5: Commit** `feat(theme): recolour the app's light mode in Bamboo pop`.

### Task 4: Rename sweep (front end, back end, site address)

**Files:**
- Modify: user-facing strings in `frontend/src/**` (components, articles, landing content, `content.json`, page titles), `frontend/scripts/og-cards.mjs` + regenerated `public/og/*.png`, `frontend/scripts/prerender.mjs` if it names the product, `frontend/src/components/landing/seo.ts` (`SITE = 'https://countpanda.com'`, brand/site/app names), `frontend/.env.production` (`VITE_OIDC_REDIRECT_URI=https://countpanda.com/callback`, authYantra base URL to `https://auth.marketyantra.com`), `frontend/public/robots.txt`/sitemap source if present
- Modify: backend user-facing strings (`main.py` title, `export.py`, `schemas/account.py`, `services/backup.py` message only, `lending_reminders.py`, `nominees.py`, `reminders.py`, digest/mailer templates, `config.py` defaults that are addresses)
- Test: `frontend/src/__tests__/rename.test.ts` (new), `backend/tests/test_rename.py` (new); update existing tests whose expected strings contain WorthWise

**Interfaces:**
- Produces: no new code interfaces. Allow-list of names that stay: `ww-*` and `worthwise-theme` storage keys, `"worthwise-backup-2"`, `_LINK_LABEL`, identifiers/module/file names, env var names, code comments.

- [ ] **Step 1: Write the failing tests**: `rename.test.ts` `'no visible WorthWise left in the web app'`: scans `src/**/*.{ts,tsx,json}` excluding `__tests__`, strips `//` and `/* */` comments, and expects no `WorthWise` outside the allow-list strings; `'site address is countpanda.com'`: `SITE === 'https://countpanda.com'` and `.env.production` contains no `marketmantra.tech`. `test_rename.py` `test_no_visible_worthwise_in_backend_strings`: walks `app/**/*.py` with `ast`, collects string constants (skipping docstrings), expects none to contain `WorthWise`; `test_backup_format_unchanged`: `backup.FORMAT == "worthwise-backup-2"`.
- [ ] **Step 2: Run** both → FAIL listing the remaining strings.
- [ ] **Step 3: Implement** the sweep; regenerate og pictures (`node scripts/og-cards.mjs`); adjust the 2 article length tests and 1 SEO description test only if the one-character-longer name pushes them over (shorten the copy, not the limits).
- [ ] **Step 4: Run** `npx vitest run --maxWorkers=4` and the backend files touched (`bash $S/t.sh -q -n 8 -rfE tests/test_rename.py tests/<touched>`) → PASS; `npm run build` then `grep -rl WorthWise dist/ | grep -v assets/index` returns nothing visible (prerendered HTML clean).
- [ ] **Step 5: Commit** `feat: rename WorthWise to CountPanda in every visible place`.

### Task 5: authYantra side (separate repo, branch `countpanda`)

**Files (authYantra repo):**
- Modify: `ui/.env.production` (`VITE_WORTHWISE_URL=https://countpanda.com`), any console copy naming WorthWise, `auth-service/.env.example` (Google callback example to auth.marketyantra.com), the two `returnTo` tests' expected host
- Create: `auth-service/scripts/move_worthwise_client.py`: updates the registered app named exactly `WorthWise`: append `https://countpanda.com/callback` to `redirect_uris` (keep existing), set `webhook_url` to `https://countpanda.com/webhooks/authyantra`, set `app_name` to `CountPanda`; prints before/after (no secrets); `--dry-run` default, `--apply` to write.
- Test: `auth-service/tests/test_move_worthwise_client.py`

- [ ] **Step 1: Write the failing test**: pure function `moved(app: dict) -> dict` covering: adds the callback once (idempotent on a second run), keeps localhost URIs, sets webhook and name; leaves an app named `worthwise` (lowercase) untouched by the selector `select_app(rows) -> row` which matches `app_name == 'WorthWise'` exactly, or `'CountPanda'` on a re-run.
- [ ] **Step 2: Run** `pytest auth-service/tests/test_move_worthwise_client.py` → FAIL (module missing).
- [ ] **Step 3: Implement** the script and the config/test edits; rebuild the console (`cd ui && npm run build`) and check the bundle mentions `countpanda.com`, not `worthwise.marketmantra.tech`, and only the expected `localhost:3000`.
- [ ] **Step 4: Run** the authYantra test suite for the touched files and the ui vitest returnTo tests → PASS.
- [ ] **Step 5: Commit** in the authYantra repo `feat: move the WorthWise client to CountPanda and countpanda.com`.

### Task 6: Go-live scripts and final checks

**Files:**
- Create: `deploy/countpanda/nginx-setup.sh` (for the owner, run with sudo): backs up `/etc/nginx` to `/etc/nginx/backup-<date>-countpanda`; writes server blocks for `countpanda.com` (copy of the current WorthWise block with the new server_name), `www.countpanda.com` (308 to apex), `auth.marketyantra.com` (copy of the current authYantra block); runs `certbot --nginx -d countpanda.com -d www.countpanda.com -d auth.marketyantra.com`; turns the `worthwise.marketmantra.tech` and `auth.marketmantra.tech` blocks into `return 308 https://<new host>$request_uri;` (TLS kept); `nginx -t` then reload; prints how to roll back.
- Create: `deploy/countpanda/RUNBOOK.md`: ordered go-live steps: backups (DB dumps, code, web, both .env files copied to root-only backup with the user's sudo, never into a backup folder in plain view), set authYantra `ISSUER`/`FRONTEND_URL`/`CORS_ORIGINS`, WorthWise `WW_*` addresses per spec and the `WW_SMTP_FROM` display name to CountPanda, run `move_worthwise_client.py --apply`, deploy console static, deploy WorthWise backend + web, restart both, nginx script, checks (health, `/.well-known/openid-configuration` issuer, sign-in end to end, old hosts return 308), rollback per step.

- [ ] **Step 1: Write** the script and runbook; `bash -n deploy/countpanda/nginx-setup.sh` passes; read the live nginx blocks over SSH (read-only) so the copied blocks match today's settings exactly.
- [ ] **Step 2: Full verification**: full backend suite (`bash $S/t.sh -q -n 8 -rfE`), full vitest, `npx tsc -b --noEmit`, `npm run build`; `grep -rlE "marketmantra\.tech|localhost" dist/` shows nothing new beyond what main's build has; `grep -rl "fonts.g" dist/` empty.
- [ ] **Step 3: Commit** `chore(deploy): CountPanda go-live script and runbook`.
- [ ] **Step 4: Final whole-branch review** (fresh reviewer), fix Critical/Important with tests, then report to the owner; merge/deploy only on their word.
