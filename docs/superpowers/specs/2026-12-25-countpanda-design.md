# CountPanda: rename, Bamboo pop makeover and new addresses

Date: 2026-12-25. Status: draft for the owner's approval.

## Intent

WorthWise has a same-category name clash (worthwise.pro). The owner registered **countpanda.com** and is renaming the whole product to **CountPanda**. With the new name comes a new look: the owner asked for a "complete makeover" that is "trendy and vibrant", and picked the **Bamboo pop** direction from three mockups (the mockup is in `.superpowers/brainstorm/340-1798236899/content/countpanda-look.html`, option A). At the same time the sign-in service authYantra moves from `auth.marketmantra.tech` to **auth.marketyantra.com**, the owner's primary domain.

Success: a visitor to countpanda.com sees a bright, friendly CountPanda site; signing in goes through auth.marketyantra.com and lands in an app that clearly belongs to the same brand; every old link still works.

## Goals

1. **Name.** "CountPanda" replaces "WorthWise" everywhere a person sees it: public pages, articles, the app, emails, page titles, PWA manifest, icons, share (og) pictures, the authYantra console's WorthWise links and the OAuth client's display name.
2. **Public pages: full Bamboo pop restyle.** Home (Ghana, Nigeria, India), families, business, self-hosting, nominee, articles index and article pages. Copy stays as it is except the name.
3. **App: recolour only.** Light mode moves to the Bamboo pop palette, fonts and logo through the existing colour tokens (`frontend/src/theme.css`, `--c-*` scales consumed by `tailwind.config`). Screen layouts are not changed. **Dark mode stays black/violet** as the owner chose on 2026-12-22.
4. **Addresses.**
   - `countpanda.com` is the main address; `www.countpanda.com` forwards to it.
   - `auth.marketyantra.com` is the sign-in address (same server, 200.97.160.153, same authYantra instance and database).
   - `worthwise.marketmantra.tech` forwards (308, path and query kept) to `countpanda.com`.
   - `auth.marketmantra.tech` forwards (308, path and query kept) to `auth.marketyantra.com`.

## Non-goals

- No app layout redesign (menus, cards, screen structure). That would be a separate project.
- No change to dark mode colours.
- No new features, no copy rewrite beyond the name.
- Search across everything is the next project, not part of this one.
- The bare domain `marketmantra.tech` is the owner's to redirect at their DNS host; we only make sure our server keeps the `auth.` and `worthwise.` forwards working.

## Anti-goals (a failure even if it works)

- Anyone loses data or lands as a stranger after sign-in. User and organisation IDs must stay identical: authYantra is renamed, not re-installed.
- Old backups stop restoring, or people's remembered settings vanish. Keep unchanged: browser storage keys (`ww-*`), backup FORMAT `"worthwise-backup-2"`, the borrower-link `_LINK_LABEL`, database names, service names, folder paths, env variable names (`WW_*`).
- Any claim on the site that the code does not back (standing honesty rule; no "encrypted" wording for Only me).
- A secret printed, copied into a backup folder, or committed.
- Personal data sent to an outside service.
- The look reads as a generic template: the panda mark and the sticker-like book card are the memorable element; everything around them stays quiet.

## Constraints

- Merge, deploy and push only when the owner says so; one release, built and fully tested before merge.
- Server changes that need root (new nginx sites, certificates) go into one script the owner runs with their sudo password. Passwordless on the server: `nginx -t`, `systemctl reload nginx`, start/stop worthwise-api, restart authyantra-api, psql/pg_dump as postgres.
- DNS is done: countpanda.com, www.countpanda.com and auth.marketyantra.com resolve to 200.97.160.153 (checked 2026-12-25).
- authYantra has 4 accounts, all the owner's; signing everyone out once is acceptable.
- Keep each Python file's own line endings.

## Approaches considered

**Old addresses.**
1. *Forward old to new (chosen by the owner).* One canonical site for Google, one sign-in setup, old links keep working. Cost: anyone who installed the app from the old address reinstalls from countpanda.com.
2. *Serve both side by side.* Rejected: duplicate pages split search ranking, two sign-in setups, browser data split between addresses.

**How far the look reaches.**
1. *Public pages only.* Rejected: bright homepage, brown app, feels like two products.
2. *Public pages fully plus app recoloured (chosen by the owner).*
3. *Full app redesign.* Deferred: far bigger, a separate project.

**Look.** Three directions were mocked: A Bamboo pop (chosen), B Candy blocks (thick outlines, hard shadows), C Night glow (violet with sunrise gradient).

## Decided: the Bamboo pop look

- **Palette** (light): page `#F4FBF6`, ink `#1A1A1A`, white panels `#FFFFFF`, bamboo green `#19B36B` (primary actions, links, the "go" colour), mango `#FFB627` (highlights, the book card's offset shadow), coral `#FF6B5E` (sparing accent, splashes). Soft tints of each for chips (`#DDF5E8`, `#FFF0CC`, `#FFE1DE`). Text on green buttons must meet WCAG AA; if white on `#19B36B` fails, darken the button green (builder's call, keep the hue).
- **Type:** headings Bricolage Grotesque (800, tight tracking), body Figtree (400/600). Loaded from Google Fonts with `display=swap` (or self-hosted; builder's call, must not break prerendered pages).
- **Mark:** a geometric panda face: black ears, white face with black outline, two black eye patches whose inner white rings read as zeros ("count"), small bamboo-green nose. Used as favicon, app icon, PWA icons, header logo and in og pictures. The full mark at large sizes; a simplified face at 16px.
- **Shapes:** pill buttons; the family book card is a white rounded panel with a 2px ink outline and a mango offset shadow; currency chips as small tinted pills; soft blurred mango/coral blobs behind the hero only.
- **Motion:** at most the existing hero total animation; respect reduced motion.
- **App recolour:** map the app's token scales so the main accent (currently emerald) becomes bamboo green, amber becomes mango, rose/red keep their meaning (losses, errors) but shift toward coral only where it stays clearly "warning/loss". Gains/losses must stay distinguishable. The app's surfaces move from cream to the light green-white page colour. Dark tokens unchanged.

## Decided: addresses and sign-in

- WorthWise server `.env`: `WW_OIDC_ISSUER`, `WW_OIDC_JWKS_URL`, `WW_AUTHYANTRA_BASE_URL`, `WW_AUTHYANTRA_CONSOLE_URL` move to `https://auth.marketyantra.com…`; `WW_OIDC_REDIRECT_URI`, `WW_FRONTEND_BASE_URL` to `https://countpanda.com…`; `WW_CORS_ORIGINS` to `https://countpanda.com` (old origin can be dropped since it forwards). Mail sender display name becomes CountPanda.
- `frontend/.env.production`: `VITE_OIDC_REDIRECT_URI` and the authYantra address to the new ones.
- authYantra server `.env`: `ISSUER` and `FRONTEND_URL` to `https://auth.marketyantra.com`, `CORS_ORIGINS` to include `https://countpanda.com`. The WorthWise OAuth client's redirect URIs gain `https://countpanda.com/callback` (via the existing `update_worthwise_client.py` pattern) and its display name becomes CountPanda. Console build: `VITE_WORTHWISE_URL=https://countpanda.com`.
- Everyone signs in again once (issuer changes). Microsoft sign-in, if configured, needs the new callback added in Azure by the owner.
- Site settings: `SITE` in `landing/seo.ts`, canonical links, sitemap, robots, og-cards script, prerender output all use `https://countpanda.com`.
- nginx (owner's sudo script): new server blocks for countpanda.com (serves `/var/www/worthwise` and proxies the API exactly as the current site does), www.countpanda.com (301 to apex), auth.marketyantra.com (proxies authYantra exactly as today); certificates via certbot; the two old server blocks become 308 forwards. Back up `/etc/nginx` first; `nginx -t` before reload.

## Owner's tasks (outside the code)

- Run the server script with sudo at go-live.
- Search Console: add and verify countpanda.com (DNS TXT at Namecheap), then use Change of Address from the old property.
- Azure (only if Microsoft sign-in is used): add the new callback.
- Trademark lawyer check of "CountPanda" (panda-themed money apps exist: PandaCount, Panda Bookkeeping, Bao Budget, Bill Panda).

## Settled after the builder check

- **Hard switch of the issuer, no grace period.** authYantra `ISSUER` and WorthWise `WW_OIDC_ISSUER` change together in one short planned window; everyone signs in again (the owner accepted a one-time sign-out). No code to accept two issuers.
- **User IDs and signing keys survive.** Checked in authYantra: `sub` is the user's database ID and the key id comes from `JWT_KEY_ID`, neither derives from `ISSUER`. First-party console tokens use `aud = ISSUER`, so console sessions also end once; fine.
- **Browser data on the old address is not migrated.** The `ww-*` keys hold only small conveniences (country, flash message, hidden hints, return path, sign-up source/referrer, nominee token, app prefs); a one-time reset is acceptable. There is no service worker, so nothing cached masks the forward. The PWA reinstall from countpanda.com is the known cost (my call).
- **Old hosts forward with 308 (method and body kept), whole host including `/api` and `/webhooks`.** Emailed links, borrower links and reminder links keep working because path and query are kept. Google treats 308 as permanent like 301 (my call; replaces "301" above).
- **The authYantra webhook URL moves.** `registered_apps` holds two apps, both WorthWise: "WorthWise" (redirect URIs + `webhook_url` on the old host) and "worthwise" (one old redirect URI, no webhook). Update the first app's redirect URIs (add `https://countpanda.com/callback`, keep localhost ones) and `webhook_url` to `https://countpanda.com/webhooks/authyantra`; rename its display name to CountPanda. Leave the second app alone (not used by the live config; owner can remove it later). No other clients depend on `auth.marketmantra.tech`.
- **Darker green if needed applies everywhere green carries text** (buttons, links, focus rings) for one consistent green (my call).
- **Fonts are self-hosted** (files in the frontend build), not loaded from Google Fonts, so visitors' addresses are not sent to an outside service (my call, follows the privacy anti-goal). Same for the public pages and the app.

## Left to the builder

- Exact token values for every shade of the app scales, as long as the anchors above hold and contrast passes.
- Font loading method; icon rendering pipeline (the existing brand-asset tests define what must exist).
- Section-by-section public page styling within the look, keeping content and existing accessibility (aria-live total, focus rings, reduced motion).
- Release order on go-live day, as long as nobody is left with a broken sign-in for more than a few minutes and every step has a rollback (backups as in previous releases).
