# Uvařto: first 100 users

Written 2026-11-29. Every number below was measured that day unless it is marked as an assumption.

## The answer

Do not send traffic yet. The live site crashes when a visitor opens any recipe from the search results, and the fix (PR #122) is not deployed. Fix that this week, then get the first 100 users in three steps: 20 people you ask personally, then Czech Facebook cooking groups with one honest founder post each, then search pages for "co uvařit z X" that build slowly in the background. No ads until the first two steps show that visitors turn into users.

Realistic pace: 100 users by about 31 January 2027 (8 weeks after the fix ships), with Christmas in the middle.

## What counts as a user

An account created on or after 2026-11-30, not yours and not QA, that has saved at least one shopping list or finished at least one meal plan. Both are rows in the database (`SavedShoppingList`, `DietaryGoal` with status completed), so the count can be checked any day. Visits and signups without either do not count.

## Where we are today

| Fact | Value | Source |
|---|---|---|
| Accounts in prod | 8, all of them yours, admin or QA by email (one, id 13, has no email: please confirm it is yours) | prod DB, read-only, 2026-11-29 |
| Outside users | 0 | same |
| Saved shopping lists | 0 | same |
| Subscriptions | 3 active, all on your own accounts. 0 paying customers | same |
| Signups with a campaign tag | 0 of 3 attribution rows carry a source | same |
| Facebook Page posts published by the pipeline | 2 ever (28 Sep and 2 Oct). 21 rejected, 4 drafts waiting | same |
| Launch (prompt, recipes, shopping list) | Live on prod since 27 Nov (PR #120 and #121) | git, live site |
| QA verdict on that release | NO-GO: recipe sheet crashes for every recipe; "Bez masa" chip returned fish and chicken | docs/qa/2026-11-27-report.md; crash data shape re-checked 2026-11-29 |
| Fix | PR #122, open, not merged | GitHub |
| Domain | eatalnicek.eu. uvarto.eu does not resolve | DNS lookup |
| Visit analytics (Umami) | Not deployed, plan is a draft. We have no visit numbers at all | docs/analytics/umami-setup-plan.md |
| Recipes in the collection | 535 published | prod DB |
| Prices | Free; Standard 99 Kč and Premium 199 Kč a month | /api/billing/plans/ |

What the search does well and badly today (7 live searches, 2026-11-29, one run each, so a small sample):

| Query | Result | Verdict |
|---|---|---|
| co uvařit z vepřové kýty | řízek, segedín, vepřový řízek | good |
| co uvařit z mletého masa | karbanátky, plněné papriky, sekaná | good |
| co uvařit z kuřecích prsou | 2 rizota, kuřecí guláš, "expresní svíčková" | acceptable |
| co uvařit z krkovice | kapustnice, francouzské brambory, uzené | weak |
| rychlá večeře z brambor | dishes of 40 to 70 minutes | fails the word "rychlá" |
| krabičky do práce na celý týden | three salmon dishes and rizoto | weak |
| keto večeře | four salmon dishes | weak |

So the one promise the product keeps is "co uvařit z [maso]" plus "what is on sale this week". That is also the steadiest demand: Google Trends for Czechia over three years shows "co uvařit" flat all year (monthly index 22 to 32), while "keto" and "krabičková dieta" jump in January (keto 54 in January against 28 in November; krabičková 26 against 16). Google suggests, in this order: co uvařit z vepřové kýty, kuřecích prsou, vepřové pečeně, vepřové plece, mletého masa.

## Week 0 (30 Nov to 6 Dec): make the site safe to show

Not a bet, a gate. Nothing below starts until these are done.

| Task | Who | Effort |
|---|---|---|
| Merge and deploy PR #122, then rerun QA including the logged-in part (save a list, build a plan, reach checkout). Needs the QA credentials set | Robert merges and pushes; code runs QA | S |
| Count visits. Either the Umami plan as drafted, or Umami Cloud (check its current free tier) to skip the droplet. The site's content security policy currently allows scripts only from itself and Facebook, so either option needs a small code change | Robert decides; code | M |
| Prove campaign tags work: sign up once through a link ending `?utm_source=test` and check the attribution row is filled. Today all 3 rows are blank | code, read-only check | S |
| Set the Turnstile keys (bot check is off on prod; only rate limits protect search) | Robert | S |
| Fix two pages that contradict the product: /o-nas says the tool shows "exactly how much it will cost in shops" (we show no prices), /jak-to-funguje describes the old flow | code | S |
| Decide the domain (see decisions) | Robert | S |

Tag every link you share like this, so signups can be traced: `https://eatalnicek.eu/?q=co uvařit z mletého masa&utm_source=facebook&utm_medium=group&utm_campaign=<group-name>`. The `q=` part opens the site with results already showing.

## Bet 1: twenty people you ask yourself (weeks 1 and 2)

Send the message below to 40 to 50 Czech or Slovak speakers you know who cook at home. Ask five of them to share their screen for ten minutes while they plan a real shop. You said in August you would not pay for this product; these twenty people tell us whether that has changed before strangers see it.

- Persona: Budget Family and Time-Pressed Couple.
- Expected effect: 20 users. Assumption: about half of the people asked try it, and about half of those save a list. Not measured.
- Effort: S. Owner: Robert.
- Measure: signups with `utm_campaign=friends` that saved a list or finished a plan; your notes on where each watched person got stuck.
- Target: 10 users by 13 Dec, 20 by 20 Dec.
- Kill or rework: fewer than 8 users from 40 asks by 20 Dec, or 3 of the 5 watched people fail to get from search to a shopping list on their own. Then stop acquisition and fix what they hit.

Message (ty voice):

> Ahoj, pustil jsem ven Uvařto. Napíšeš, co máš doma nebo na co máš chuť, a ukáže ti recepty a které suroviny jsou tenhle týden v akci. Zkusíš to prosím na pět minut, až budeš plánovat další nákup? Nejvíc mě zajímá, kde se zasekneš. [odkaz]

Gloss: Hi, I've released Uvařto. You type what you have at home or what you feel like, and it shows recipes and which ingredients are on sale this week. Could you try it for five minutes next time you plan a shop? I mostly want to know where you get stuck. [link]

## Bet 2: Czech Facebook cooking groups (weeks 2 to 8)

One founder post per group, with permission, asking for feedback rather than selling. Then one useful post a week: what is on sale and what to cook from it. The pipeline already writes that text for you (the "Pro skupiny" reply in the Slack thread of each deals post).

Pick groups by searching Facebook for "co dnes vařit", "levné vaření", "vaření pro rodinu", "recepty z letáku". I have not verified any group's size or rules, so read each group's rules first and write to an admin before posting. Start with five.

- Persona: Budget Family.
- Expected effect: 50 to 60 users over six weeks. Assumption, not measured: a permitted post in an active group brings 100 to 300 visits and 3 to 5 percent of visitors save a list. Replace both with real numbers after the first two posts.
- Effort: M, about two hours a week. Owner: Robert posts and replies; the pipeline drafts the weekly text; code reports the numbers.
- Measure: visits per campaign tag (Umami), signups and users per `utm_campaign` (database).
- Targets (running total of users, all bets): 20 by 20 Dec, 35 by 3 Jan, 55 by 17 Jan, 75 by 24 Jan, 100 by 31 Jan.
- Kill: after 5 permitted posts or 500 tagged visits, fewer than 10 users. Then the problem is the product or the pitch, not the reach, and more posting will not fix it.

Message to a group admin (formal, because you are writing to a stranger):

> Dobrý den, jsem autor webu Uvařto. Ukazuje recepty podle toho, co má člověk doma, a k nim suroviny, které jsou ten týden v akci v letácích. Hledání je zdarma a bez registrace. Mohl bych web ve skupině jednou představit a poprosit členy o zpětnou vazbu? Pokud to pravidla nedovolují, respektuji to. Děkuji, Robert

Gloss: Hello, I'm the author of Uvařto. It shows recipes based on what you have at home, with the ingredients that are in that week's leaflet deals. Search is free and needs no registration. May I introduce it once in the group and ask members for feedback? If the rules don't allow it, I respect that. Thank you, Robert

Group post (ty voice):

> Ahoj, se svolením adminů. Udělal jsem web Uvařto na otázku „co dnes uvařit“.
>
> Napíšeš třeba „co uvařit z mletého masa“ a hned vidíš recepty z českých webů, u každého s odkazem na původní zdroj, s kaloriemi na porci a s tím, které suroviny jsou tenhle týden v akci v letácích. Vybereš si pár jídel a dostaneš k nim jeden nákupní seznam.
>
> Hledání je zdarma a bez registrace. Účet potřebuješ, jen když si chceš seznam uložit.
>
> Dělám to sám a je to čerstvě venku, takže chyby tam určitě jsou. Budu rád, když to zkusíš a napíšeš mi do komentářů, co nefungovalo nebo co ti tam chybí.
>
> [odkaz]

Gloss: Hi, with the admins' permission. I built a website, Uvařto, for the question "what to cook today". You type for example "what to cook from minced meat" and straight away see recipes from Czech websites, each with a link to the original source, calories per portion, and which ingredients are in this week's leaflet deals. You pick a few dishes and get one shopping list for them. Search is free with no registration. You need an account only if you want to save the list. I'm doing this alone and it is freshly out, so there are surely bugs. I'd be glad if you tried it and told me in the comments what didn't work or what is missing. [link]

Replies you will need:

> Díky, přesně tohle potřebuju vědět. Podívám se na to.

Gloss: Thanks, that's exactly what I need to know. I'll look into it.

> Hledání, recepty i přehled akcí jsou zdarma. Platí se jen za víc uložených seznamů a jídelníčků, ceník je na webu.

Gloss: Search, recipes and the deals overview are free. You pay only for more saved lists and meal plans; the price list is on the site.

> Ceny nepočítáme. Ukazujeme jen, co je ten týden v letácích v akci a ve kterém obchodě.

Gloss: We don't calculate prices. We only show what is in that week's leaflets and in which shop.

For any comment you cannot answer in Czech, paste it to me and I will write the reply.

## Bet 3: search pages for "co uvařit z X" (build in December, judge in February)

One public page per top ingredient ("Co uvařit z kuřecích prsou", "z mletého masa", "z vepřové kýty" and so on), listing our recipes for it with this week's deals. Start with the ten ingredients Google suggests and where our results are good. This is the only channel that keeps working when you stop posting, but a new site competes with large recipe sites here, so expect little for two months.

- Persona: Budget Family, Time-Pressed Couple.
- Expected effect: close to zero users before February. Unknown after; that is what the bet measures.
- Effort: M. Owner: code builds; Robert submits the pages in Search Console.
- Measure: Search Console impressions and clicks on those pages; users whose first visit landed on one.
- Kill: 8 weeks after the pages are indexed, fewer than 500 impressions a month across all of them.
- Do this after the domain decision, so the pages are built once on the final address.

## What not to do

- No Meta ads yet. The Pixel has no conversion history, one of its events is being suppressed, and we do not know whether a visitor becomes a user. Revisit when Bet 2 shows at least 3 percent of tagged visitors saving a list; then a 7-day test of about 1,500 Kč is enough to learn the cost per user.
- Do not promote "rychlá večeře", "krabičky do práce", "keto" or any medical diet. The live results for the first three are weak (table above) and there is no medical-diet mode. Keto and krabičková searches peak in January, so if you want that wave, the results have to be fixed in December; that is product work, not marketing.
- No user counts, testimonials, "ušetříš X Kč", "exkluzivní slevy" or "recepty do 30 minut" anywhere. We have 0 outside users and compute no savings.
- Do not rely on the automated Page posts for reach. Two posts in three months and a Page with no measured audience is not a channel yet. Keep it only as the source of the weekly group text.
- No Pinterest, Instagram, Reddit, email tool or influencer outreach until the first 100.
- No posting in groups without an admin's yes. One removed post costs the group for good.

## Weekly check (10 minutes, Mondays)

Ask for the "growth numbers" and I will run the read-only query: new accounts, users by the definition above, split by `utm_campaign`, lists saved, plans finished. Add visits per campaign from Umami once it runs.
