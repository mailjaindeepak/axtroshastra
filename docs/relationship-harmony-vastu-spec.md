# Relationship Harmony Vastu Report: landing-page phase spec (DRAFT for owner approval)

Status: draft, 28 Nov 2026. Scope of this phase: everything BEFORE the paid report (landing page, form, 4-page free preview, order/verify/webhook wiring, funnel events, observer bot, tests). The 16-card paid renderer is NOT in this phase; until it exists and the owner approves it, the order route refuses payment (409 `not_available`). Per CLAUDE.md §18 the build is checked against this doc; change it deliberately, never by drift.

Visual references (owner-reviewed, SAMPLE text): `docs/mockups/relationship-harmony-vastu-preview-mock.html` (4 pages) and `docs/mockups/relationship-harmony-vastu-report-mock.html` (16 cards). Build playbook: https://claude.ai/artifact/LUqoswuKwZD5UT4t1UVMCb. Model product: Vastu Career (`vastu_career.py`, `pages/vastu-career.html`, `/api/vastu-career`).

## 1. Decisions confirmed by the owner (28 Nov 2026)
- Name: **Relationship Harmony Vastu Report**. Product key `relationship_harmony`. Page `/en/relationship-harmony-vastu` (bare `/relationship-harmony-vastu` 301s to it, keeping the query string). Indexable, in `sitemap()`, in the robot test.
- Price Rs 499, shown against a struck-through MRP of Rs 999 (owner, 26 Dec 2026; Rs 99 at launch, Rs 299 from 1 Dec 2026; Vastu Career is Rs 499 too), server constant `RELATIONSHIP_HARMONY_PRICE_PAISE = 49900`, by product. English only for now; Hindi is built after English is approved.
- Own create route `POST /api/relationship-harmony`; shared `/api/order`, `/api/verify`, `/api/webhook`; report at `/report/{id}`.
- Verdict rules: working defaults below, every cell PENDING owner approval. Sales blocked (`/api/order` 409) until `READY_FOR_SALE` is True, which needs the owner's approval of the rules and the 16-card report.
- Payment guard: the existing `_vastu_payment_problem` is GENERALISED to take the product and price; Vastu Career behaviour must not change (its 18 payment tests stay green).
- WhatsApp number is a REQUIRED form field (+91, 10 digits starting 6-9).
- Homepage card YES (with carousel review entries). The card must not go live before the report is sellable.
- Reviews: two, rephrased from the owner's text (section 6). No invented reviews.
- Mulank only for colours (not built in this phase). `not_sure` bed direction: verdict withheld, how-to-check card shown.
- Funnel: standard shape (CLAUDE.md §1). Event id is the report id (opaque `secrets.token_urlsafe(12)`), as Vastu Career.
- One PR on `upstream/aws-mysql`: page, API, tests, bot, mocks, spec. Push/PR only on the owner's explicit go-ahead after a converged audit (CLAUDE.md §15, §20).

## 2. Inputs and validation (explicit inline errors, never a silent default, §1)
| Field | Required | Rule |
|---|---|---|
| name | yes | 1 to 60 chars |
| partner_name | yes | 1 to 60 chars |
| dob | yes | `YYYY-MM-DD`, real date, not in the future, year >= 1900 |
| partner_dob | yes | same rule |
| bed_direction | yes | one of N, NE, E, SE, S, SW, W, NW, `not_sure`. Question wording: "Which direction does your head point when you sleep?" with a hint "Use a phone compass if unsure" |
| bed_flexibility | yes | `can_move` "Yes, I can move it", `a_little` "I can make a small adjustment", `cannot` "No, I cannot move it" |
| phone | yes | strip +91/91/0 prefix, must match `[6-9]\d{9}`, stored `+91XXXXXXXXXX` |
| email | no | accepted by the API, not asked on the form |
| consent_ts, consent_v, captcha_token, variant, website (honeypot) | as other funnels | same handling as `/api/vastu-career` |
Errors are 422 with `{field, message}`. The two people may share a name or a date of birth. No time or place of birth is collected.

## 3. Engine `relationship_harmony_vastu.py` (deterministic, no LLM, no chart)
`compute_relationship_harmony(name, partner_name, dob, partner_dob, bed_direction, bed_flexibility, today=None)` raises `RhvInputError` (with `.detail()` giving `{field, message}`) or returns:
```
{ "product": "relationship_harmony",
  "meta": {name, partner_name, dob, partner_dob, bed_direction, bed_flexibility, lang:"english", generated},
  "teaser": { names:{you, partner}, verdict:"ideal"|"acceptable"|"change"|"unknown", label, direction, direction_name,
              why:str, one_fix:{title,text}, locked:[{title,sub}x6], ready:bool } }
```
`READY_FOR_SALE = os.environ.get('RHV_SALE_CLOSED','').strip() != '1'` (True by default, owner decision 29 Nov 2026). `teaser.ready` mirrors it. The teaser contains only free data: no colours, no full fix list, no corner.

Verdict table (direction the HEAD points; PENDING, working default, every cell awaits the owner; SE, SW and NW are extrapolations):
| Verdict | Directions |
|---|---|
| ideal | S, E |
| acceptable | W, SW, SE, NW |
| change | N, NE |
| unknown | not_sure (no verdict; how-to-check text) |

One free fix for tonight (PENDING copy, chosen from verdict and flexibility; each must work if the bed cannot move):
- ideal: keep the bed as it is, clear the space under it.
- acceptable: cover any mirror that faces the bed.
- change + can_move: turn the bed so the head points South or East.
- change + a_little: turn the head end a little toward East or South.
- change + cannot: keep the bed where it is, cover any mirror facing it and clear under the bed.
- unknown: how to find the direction with a phone compass.
Six locked items (titles): Move, cover or remove; Five changes for tonight; Your colours and your partner's; Colours for the two of you; Your home's harmony corner; If the bed cannot move.
Wording rules: "traditionally" and "according to Vastu"; no promises, no marriage-timing, fertility or compatibility-score claims; neutral for any couple; no Meta health/wellness words (§5b); no em-dashes.

## 4. API (`api.py`)
- `class RelationshipHarmonyIn` (fields per section 2) and `POST /api/relationship-harmony`: honeypot, captcha, phone normalisation, compute, `meta.variant/consent_ts/consent_v/_email`, `rid = secrets.token_urlsafe(12)`, `reports_v2.save_report(..., product="relationship_harmony", phone=phone)`, returns `{report_id, teaser}`. Same shape as `create_vastu_career`.
- `/api/order`: price branch in `_order_amount_paise` (29900); gate: for product `relationship_harmony`, 409 `not_available` unless the engine's `READY_FOR_SALE` is True (checked before contact/attribution/pass steps, as the Vastu gate is). Free-pass redemption never bypasses the gate.
- `_vastu_payment_problem` generalised to `_paid_product_problem(product, ...)` using a small table `{product: price_paise}`; used in `/api/webhook` and `/api/verify` for both products. Behaviour for Vastu Career is byte-for-byte equivalent in its tests.
- `PRODUCT_LABEL["relationship_harmony"] = "Relationship Harmony Vastu Report"` and the dashboard icon map entry; `_render_for` raises a clear not-implemented for this product until the renderer exists (no silent blank report); `_deliver_paid_report` generic path unchanged.
- Routes: `GET /en/relationship-harmony-vastu` via `_serve_page_with_nav`; `GET /relationship-harmony-vastu` 301 keeping the query. Sitemap entry for `/en/relationship-harmony-vastu` only.

## 5. Landing page `pages/relationship-harmony-vastu.html`
Served through `_serve_page_with_nav` (analytics, nav, footer injected centrally). Head block per CLAUDE.md §2 (canonical, hreflang en and x-default, og tags, meta description). Section order (playbook section 5): hero (eyebrow, headline, tagline, badge line) with the form; free 4-page preview; sticky pay bar; trust strip; reviews; (the sample-report section, its pop-up and the "View a sample report" button were removed by the owner on 28 Nov 2026); why it is different; FAQ; final call to action; footer. Visual style matches the Vastu Career page and the mocks.
- Headline and tagline (owner, 1 Dec 2026): "What does your bedroom's Vastu reveal about your relationship?" / "Start with a 1-minute bedroom Vastu check". The form button reads "Check My Bedroom Vastu" (no arrow) and there is no text under it. The FAQ "Is the preview really free?" was removed.
- Form: your name, partner's name, your date of birth (3 boxes), partner's date of birth (3 boxes), head direction (select), can you move the bed (select), WhatsApp number (+91), consent checkbox, honeypot. Inline errors from the API's `{field, message}`. No silent defaults.
- Preview (owner, 28 Nov 2026): after submit, the four pages from the real teaser are stacked one under another on the SAME URL, styled like the PDF report pages (no cards, no pager, no swiping): (1) cover with both names, (2) bed verdict with the head-direction compass (or the how-to-check card for `not_sure`), (3) one real fix for tonight, (4) the locked list with the descriptions BLURRED and fading out, and over it a clear unlock card: "Unlock your full 16-page report", "Unlock my Full Report for Rs. 499" and the line "Your report is made for you and sent right after payment. If it does not reach you, we will resend it." The sticky bar is a single button and nothing else (no extra text lines): "Check My Bedroom Vastu" before a preview exists, "Unlock my Full Report for Rs. 499" once the preview is open. The unlock button is ALWAYS shown (no "Opening soon" note). While the sale gate is closed the server refuses the order (409) and the page says "The complete report is not on sale yet. Your free preview stays on this page." Recorded deviation: a visible unlock button that cannot complete a purchase until the gate opens; the owner chose this knowingly.
- Free passes: `?pass=<token>` handled as on the Vastu page, sent with `/api/order`; a pass never counts as a sale and cannot bypass the sale gate.
- State in `sessionStorage` key `rh_state`. Price shown comes from one constant in the page and is asserted equal to the server constant by a test.
- Funnel events (exactly as Vastu Career, the shared contract in the code; CLAUDE.md §9): on first form `focusin` (once) `gtag('event','form_start',{method:'relationship_harmony'})` and `fbq('trackCustom','FormStart')`; after the create call `fbq('track','Lead',{},{eventID:RID})` and `gtag('event','generate_lead',{method:'relationship_harmony_preview'})`; on checkout open `fbq('track','InitiateCheckout',{value:299,currency:'INR'})` and `gtag('event','begin_checkout',{currency:'INR',value:299})`; after verified payment (not for a free pass) `fbq('track','Purchase',{value:299,currency:'INR'},{eventID:RID})` and `gtag('event','purchase',{transaction_id:RID,currency:'INR',value:299})`. The page source must contain the literal `fbq('track','Lead'` and `fbq('init'`, and the standard analytics block (GA4, Meta Pixel, Clarity) in the head.
- Never send a name, date of birth, report text or raw phone number to a third party.

- Buttons (owner, 2 Dec 2026): the floating bar and the page-end button both read 'Check My Bedroom Vastu'; the bar is at most 420 px wide, centred. Once a preview is open, tapping the bar opens payment; only page four's button names the price. This replaces the earlier 'Unlock my Full Report for Rs. 499' bar text.

## 6. Reviews (owner text, rephrased; no em-dashes)
1. "We had a rough patch. Fights happen, but getting back to normal was taking us too long. I found this report by chance and tried a few of the changes it listed, and it really helped us." Mannat Kohli, 29.
2. "Good report. It gives the reasoning behind every suggestion, so it doesn't feel like random rules." Raghav Saxena, 33.
Only these two are shown. The homepage carousel gets the same two. CLAUDE.md §5 asks for 5 to 8; the owner has supplied two, so this is a recorded deviation until more real reviews exist.

## 7. Homepage card
A `.prod .card` for the report plus the two entries in `#revsTrack`, in the existing house format (no cloned carousel elements, §4). Card copy awaits the owner's approval before it goes live; the card links to the landing page only.

## 8. Observer bot and watcher
`ops/robot_customer/robot.spec.js`: add `{path:'/en/relationship-harmony-vastu', label}` to `ALL_PAGES`; add a `FUNNELS` block with a `fillRelationshipHarmony` helper (lead name contains "Robot Customer", fake phone), `hasTeaser`, and the sessionStorage `reportId` accessor. `ops/watcher.py` has no page list, so it needs no change (recorded for the audit). The bot does not check events reach the database, so the pytest events test below does.

## 9. Tests (new phone numbers unique across the whole suite, §12)
- Engine: every direction x flexibility branch, `not_sure`, validation errors, same-name couples, banned vocabulary, no colour/fix leakage in the teaser, `READY_FOR_SALE` is False.
- Landing and API: page served; bare 301; head block, canonical, sitemap and no dead links; tracking markers (`fbq('init'`, `fbq('track','Lead'`); form fields match the engine; reviews are exactly the two; no persona or other product's claims; create returns teaser only; unpaid row saved with product `relationship_harmony`; field 422s; honeypot; phone required and normalised; price constants equal.
- Payment: order refused 409 while not ready; with the gate opened in the test, order is exactly 49900 and the client cannot change it; webhook and verify checks (captured, INR, the amount stored on our own order, so an order made before a price change still settles; a Rs 99 payment is refused) for the new product; Vastu Career payment tests unchanged and green; free pass cannot bypass the gate.
- Funnel events: real Chromium test modelled on `tests/test_mulank_funnel_events.py`: all five events (`page_view`, `form_start`, `generate_lead`, `begin_checkout`, `purchase`) reach the `events` table with the right `page_url` and, for purchase, 29900 paise INR and exactly one purchase; a free-pass run records no sale; DEMO_MODE and passes are not counted as sales (`is_test`).
- Bot registration: regex test that `robot.spec.js` lists the page and a funnel block, as `test_robot_checks_the_numerology_page_and_funnel`.
- Gates before any push (§10, §20): full pytest, Playwright E2E, robot smoke, `tests/test_report_buttons.py`, Hindi leakage, import audit, server boot and `/healthz`. Tests must test real behaviour; any red result is reported, never made green by weakening an assertion. Audit written to `docs/audits/relationship-harmony-landing-2026-11-28.md` (§20b); completion checklist (§16) posted unprompted.

## 10. Known deviations and open items (recorded, not hidden)
- No Hindi twin yet (English first, owner decision). No 16-card renderer yet, so no sale is possible (gate). Two reviews, not 5 to 8. Verdict table and fix copy are owner-pending working defaults.
- The existing Vastu Career page has no `captcha_token` or email field; this page copies that behaviour. Noted, not changed.
- The mocks say "bed faces West"; the form and preview say "head points West". The mocks are updated in this PR to match.

## 11. Working defaults awaiting approval (paid 16-card report, added 29 Nov 2026)
The renderer is `relationship_harmony_report.py` (`render_relationship_harmony(payload)`), driven only by the buyer's saved meta through `report_content(meta)` in `relationship_harmony_vastu.py`. It does not wire itself into `api.py` and does not change `READY_FOR_SALE`. Every table below is a WORKING DEFAULT built from commonly stated Vastu and numerology ideas, marked `PENDING owner approval` in the code, and awaits the owner's real rules. Nothing is final until approved.
1. Direction verdicts (section 3 table, reused unchanged from the engine): ideal S, E; acceptable W, SW, SE, NW; change N, NE.
2. Verdict card wording per verdict, and the Remember line chosen by bed flexibility (`report_content` verdict block, `flex_line`).
3. Not-sure card: the how-to-check steps and the table of directions against traditional readings (taken from table 1). For `not_sure` every fix assumes the bed cannot move.
4. Move list (`_move_items`): under the bed, devices at the headboard, and a third item chosen by verdict and flexibility (turn the head for change with can_move or a_little; keep feet off the door line for ideal or acceptable with can_move or a_little; heavy things on shelves above the bed when the bed stays).
5. Cover or remove list (`_COVER_ITEMS`): mirror facing the bed, dry plants, pictures of conflict or loneliness.
6. Five changes for tonight (`_tonight_items`): clear under the bed, cover the mirror, phones across the room, softer lights, and a fifth chosen by verdict and flexibility (turn the head only for change with can_move or a_little; otherwise make the bed together).
7. If the bed cannot move (`_in_place`): every item works with the bed where it stands; a solid headboard item is added for change and not-sure.
8. Mulank 1 to 9 colour lists (`MULANK_COLOURS`): three colours each with where to use it, one marked accent only for 1, 3, 8 and 9. Mulank itself comes from `numerology.compute_mulank`.
9. Shared palette rule (`_shared_palette`): your first soft colour, a shared Cream, your partner's first soft colour not already used, plus the first accent-only colour of either number, shown as accent only.
10. Quiet details list (`_QUIET`) and the "Why it matters" points.
11. Home corner = South-West (`_CORNER`): the label, the one-line meaning, how to find it, and the four "use the corner" steps.
Wording rules apply to all of it: "traditionally" or "according to Vastu", no promises, neutral for any couple, no Meta health or wellness words, no dashes. The shared legal disclaimer is kept on the report (the `no-report-disclaimer` marker is not set). Open: the owner has not decided whether to drop it.
