# QA Prod Report — 2026-11-29 (domain cutover to uvarto.eu)

**VERDICT: GO**

Scope: public flows only on https://uvarto.eu (prod d44d808, PRs #130/#131). **Flow B (authed: login, plan generation, Stripe checkout) was NOT run** — no QA credentials in env. Nothing in this report says anything about logged-in surfaces, plan generation, or checkout after the cutover.

No check failed. Two non-blocking defects were found (rows marked WARN); neither is a host/cutover problem and I could not establish whether they predate this deploy.

Harness: Playwright MCP could not launch as root, so the run used the repo's e2e Chromium (`chromiumSandbox: false`) via node scripts, desktop 1366x900 and mobile 390x844. Read-only: no accounts created, no forms submitted, Google and plan-builder flows stopped before any submit.

## Results

| Flow | Check | Result | Notes |
|---|---|---|---|
| Redirects | `https://eatalnicek.eu/*` and `www.` → uvarto.eu, same path, query kept | PASS | GET and HEAD 301 in one hop; generic POST 308. `www.uvarto.eu` → apex 301. |
| Redirects | `http://eatalnicek.eu/*` | PASS | Two hops (http→https on the legacy host, then →uvarto.eu). The one-hop claim holds for https only. |
| Redirects | Exempt endpoints served on legacy host | PASS | `POST eatalnicek.eu/api/billing/webhook/` → 400, `POST /api/social/slack/interact/` → 400 (unsigned). Not redirected. |
| Redirects | Old link in a real browser: `eatalnicek.eu/recepty/12/peceny-losos-s-brokolici-a-bataty/` | PASS | Lands on the same uvarto.eu path, 200, correct recipe h1, canonical on uvarto.eu. `www.eatalnicek.eu/pricing?utm_source=old` keeps the query. |
| SEO | robots.txt, security.txt, sitemap.xml | PASS | Sitemap line and Canonical on uvarto.eu; sitemap 48/48 `<loc>` on uvarto.eu, 0 mentions of eatalnicek. |
| SEO | Canonical / og:url / og:image in rendered DOM | PASS | Checked on /, /pricing, /privacy, /terms, /o-nas, /jak-to-funguje, /login, 3 recipe details: all uvarto.eu. |
| SEO | Recipe JSON-LD, SSR and JS-injected (rendered DOM) | PASS | Recipe ids 12, 96 (direct load) and 97, 95 (client-side nav): one `Recipe` block, image URL on uvarto.eu, parses. |
| SEO | `/recepty` (no trailing slash) head | WARN | Served with the landing shell: landing title and `canonical=https://uvarto.eu/`. `/recepty/` is correct ("Recepty — Uvařto", self-canonical) and is what the sitemap lists, but every header/footer link points to `/recepty`. |
| Legacy hosts | Any request, link, asset or DOM string on eatalnicek.eu / squid-app / ondigitalocean | PASS | None across all pages; network hosts were uvarto.eu and Google Fonts only (plus Meta Pixel after consent, accounts.google.com after the Google click). Main JS/CSS bundle has no such strings. |
| A1 Landing | Hero, search input, chips, deals strip | PASS | "Co dnes uvařit?", 6 chips, 12 leaflet deals with shop and end date. |
| A1 Landing | Consent banner | PASS | "Odmítnout" dismisses and no Meta requests fire; "Přijmout" dismisses and loads fbevents. |
| A1 Search | Chip "Něco s kuřecím masem" → results | PASS | URL becomes `/?q=…` (results render inline on `/`; `/hledat?q=` also works and deep links restore results). 4 cards, chicken dishes, deal tags, images load. |
| A1 Search | Typed query "něco rychlého z kuřecích prsou" (the input's own placeholder example) | WARN | Returns "nic přesného nenašli" + 3 salmon recipes and a risotto. Same for "kuřecí prsa". API reports `understood: ["kuřecí prso"], exact: false`; "kuřecí maso" matches fine, so the "kuřecí prso" facet finds nothing. |
| A1 Search | Recipe card opens detail | PASS | Modal with time, kcal, macros, source credit, ingredients per portion, steps, deal line. |
| A1 Search | Deal chip (Brokolice) → recipes | PASS | "Co uvařit z brokolice", 4 relevant results. |
| A2 /recepty | Index renders, cards link to details | PASS | 24 cards, 24/24 images loaded, deal badges present. |
| A3 Recipe detail | 3 detail pages render | PASS | Ingredients, steps, nutrition, deals block with kupi.cz source, image loads. |
| A3 Recipe detail | Tab title after client-side nav from index | WARN (minor) | Title and canonical stay on the landing values until a hard reload; direct loads are correct. |
| A3 Shopping list | `/nakup` from 2 picked dishes | PASS | Merged list, "Tento týden v akci" group with shop + date, "do 2 jídel" markers. People 2→3 rescales amounts; "mám doma" strikes the line through. |
| A3 Shopping list | "Uložit si to" logged out | PASS | Signup modal (Google / e-mail → `/login?mode=register&next=/nakup`); "Teď ne" closes it. |
| A3 Shopping list | "Udělat z toho celý týden" / "Poskládej mi plán" | PASS | Plan-builder dialog opens. Not submitted. |
| A4 Pricing | `/pricing` renders tiers | PASS | Zdarma 0 Kč, Standard 99 Kč/měsíc, Premium 199 Kč/měsíc, FAQ. `/cenik` is not a route (falls back to landing); nav uses `/pricing`. |
| A4 Pricing | Paid plan click, logged out | PASS | "Vybrat Standard" → `/login?next=/pricing`. No Stripe request made. |
| A5 Auth pages | Login and registration forms render | PASS | Registration is the "Registrace" tab on `/login`; `/signup` is not a route. Nothing submitted. |
| A5 Auth pages | "Pokračovat přes Google" | PASS | Reaches accounts.google.com with `redirect_uri=https://uvarto.eu/api/auth/google/callback/`; Google's screen reads "Pokračovat do aplikace uvarto.eu". Stopped there. |
| A5 Legal | /privacy, /terms, /o-nas, /forgot-password | PASS | Real content, uvarto.eu canonicals. |
| A6 Mobile | 390x844 hamburger opens and navigates | PASS | Menu opens, "Recepty" navigates, 24 cards, no horizontal overflow; /nakup usable. |
| B | Login, plan generation, Stripe checkout | SKIP | Flow B disabled: no QA credentials in env. |
| — | Social card wordmark | SKIP | Not browser-testable. |

## Non-blocking follow-ups

1. **Search facet "kuřecí prso" matches nothing.** The placeholder text invites exactly this query and a first-time visitor gets salmon. Reproduced twice.
2. **`/recepty` without trailing slash canonicalises to the homepage.** Internal links all use the slashless form, so crawlers following nav links see the recipe index as a duplicate of `/`. Either link to `/recepty/` or serve the SSR head for both.
3. Client-side navigation to a recipe does not update `<title>` / canonical (JSON-LD is injected correctly).

## Console errors

none (no console errors, page errors, failed requests or 4xx/5xx responses on any uvarto.eu page).

## Screenshots

No failures. Reference screenshots (not committed; session scratchpad, may be cleaned up):
`/tmp/claude-0/-opt-llmDietPlanner/cd7d4d9f-8615-42a7-b6df-7d2aa83c72ed/scratchpad/shots/` — `placeholder-query.png` (follow-up 1), `nakup.png`, `nakup-save.png`, `pricing.png`, `google.png`, `mobile-menu.png`, `detail-12.png`.

## Resolution (added 2026-11-29, after the run)

1. Fixed and live: #132 (LLM-read ingredients match Czech case forms; no-match readings cache 5 min) + #136 (no-LLM keyword fallback matches case forms). Prod check: "kuřecí prso", "kuřecích prsou", "kureci prsicka" and the placeholder query return chicken dishes, `exact: true`.
2. Fixed and live: #134 — `/recepty` and `/recepty/<pk>/<slug>` without slash 301 to the SSR page; header/footer link `/recepty/`.
3. Open.
