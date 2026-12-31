# USD (international) pages — plan

Status: decisions recorded 2026-12-18 (see §4). Nothing built yet.

Goal: sell reports to buyers outside India, priced in USD and paid through a **second,
international-enabled Razorpay account**, promoted on X (Twitter). Start with Life Blueprint
at **$49.90** (India page stays ₹999). Build it so each further product is
"one page + one price row", not another round of payment plumbing.

---

## 1. What the code assumes today (and what breaks for a US buyer)

| Area | Today | Problem for USD pages |
|---|---|---|
| Price | `api.py:423-479` `*_PRICE_PAISE` + `_order_amount_paise(rec)`; Life Blueprint = 99900 | Single currency. No notion of market. |
| Razorpay | One account: `RAZORPAY_KEY_ID/SECRET/WEBHOOK_SECRET` (`api.py:417-419`), one cached `rzp_client()` (`api.py:487`), `payments._rzp()` for reconcile/refund | Needs a second account; order, verify, webhook, reconcile and refund must all pick the right one. |
| Order | `/api/order` hardcodes `"currency": "INR"` (`api.py:2399-2405`); `record_order` never passes currency, so `payments.currency` defaults to INR (`db/db_v2.py:117`) | USD order would be stored as INR. |
| Webhook / verify | One secret each; verify uses `RZP_SECRET` for HMAC (`api.py:2510`) | A USD payment fails signature check with the India secret. |
| Reconcile backstop | `_find_recoverable_v2` asks one Razorpay client about every unpaid order (`api.py:2592-2611`) | USD orders are invisible to the India client, so a missed webhook is never recovered. |
| Dashboard money | `amount_paise` summed as rupees | $49.90 (4990 cents) would show as ₹49.90. |
| Server-side tracking | Purchase/checkout sent with `currency="INR"` (`api.py:2201, 2284`) | X/Meta/GA would get wrong values. |
| Page JS | `jeevan.html` hardcodes ₹999 / ₹1999 and `currency:'INR', value:999` in gtag/fbq (lines 1258-1474) | Needs its own USD page. |
| Phone / contact popup | `[6-9]\d{9}` then `"+91" + digits` (`api.py:2012-2014, 2083-2085`); `users.py:43` forces `+91 + last 10 digits` | A US buyer can't get past the popup; if they could, `+1 415…` would be stored as a wrong `+91` number. Mobile is the user dedupe key. |
| Delivery | WhatsApp via AiSensy to the popup number (§1) | Many US buyers won't want WhatsApp; email has to be a real delivery path. |
| **Birth place → chart** | Gazetteer is India-only (`gazetteer.py`, ~6,600 Indian towns). Free text falls to Nominatim, and then `_tz_for` returns **+5.5 (IST)** for non-Indian places because `timezonefinder` is commented out of `requirements.txt`. Unknown place → Delhi. | **A New York birth would be computed at IST: wrong lagna, wrong houses, wrong dasha.** This is the biggest risk; the report would simply be wrong. |

The good news: `gazetteer.tz_offset_hours(iana, local_dt)` already handles DST and historical
offsets, `tzdata` is installed, and the X pixel + `twclid` capture already exist
(`api.py:82, 1094-1120`).

---

## 2. Design

### 2a. One idea: a report has a *market*
- `market` = `in` | `intl`, decided **server-side from the page/route** when `/api/kundli` runs,
  stored on the report (`meta.market` + `currency`). Never taken from the client at order time.
- Replace `_order_amount_paise(rec)` with `_order_price(rec) -> (amount_minor, currency, account)`,
  backed by one table: `PRICES[(product, market)]`. Start with
  `("blueprint","intl"): (4990, "USD", "intl")`. All existing India entries unchanged.
- An `intl` report for a product with no USD price → refuse the order (no silent INR fallback).

### 2b. Two Razorpay accounts, cleanly separated
- New env (owner sets via `eb setenv`, never in code/chat): `RAZORPAY_INTL_KEY_ID`,
  `RAZORPAY_INTL_KEY_SECRET`, `RAZORPAY_INTL_WEBHOOK_SECRET`.
- `rzp_client(account)` returns a cached client per account; `payments._rzp()` the same.
- `/api/order`: creates the order on the report's account, with its currency; `record_order`
  stores the currency; response returns that account's `key_id` (the page already reads
  `order.key_id` / `order.currency`).
- New webhook route `/api/webhook/intl` with its own secret (configured in the intl Razorpay
  dashboard). Shares the same capture/deliver code path as `/api/webhook`.
- `/api/verify`: look up the order's payment row first, then HMAC with **that account's** secret.
- Guard USD payments the strict way (same as `_paid_product_problem` for Vastu/RHV): captured,
  currency == USD, amount == server price, order created by us.
- Reconcile + admin refund: loop over both accounts; each order is queried only on its own account.

### 2c. Money reporting
- `payments.amount_paise` keeps meaning "minor units of `payments.currency`" (rename later, not now).
- Dashboard: split revenue by currency (₹ total, $ total), never sum across. Optional INR
  equivalent shown separately (Razorpay settles international payments in INR; the settled
  figure can come from the settlement report later). Keeps §13 "persist the real charged amount".

### 2d. International birth places (must ship before any ad spend)
- Extend the offline gazetteer with GeoNames `cities15000` worldwide (each row carries an IANA tz),
  so autosuggest works for US/UK/Canada/UAE/Australia etc. Resolved city → IANA tz →
  `tz_offset_hours` at the birth date (correct DST, correct historical offsets).
- Re-enable `timezonefinder` for the free-text / Nominatim path, or reject unresolved
  international places with an inline error (§1: never silently default to Delhi/IST).
- Add US/UK/AU births (including DST-boundary dates) to `tests/birth_accuracy.json` and verify
  against AstroSage (§21).

### 2e. Contact popup + delivery
- Popup gets a country-code picker; store E.164. Fix `users.py` normalisation to keep the real
  country code (today it forces +91). India pages keep their current 10-digit rule.
- Email becomes required (or at least primary) on intl pages; delivery = report link + PDF by email,
  WhatsApp only if the number is given and AiSensy can reach it. The AiSensy `amount` param must
  show `$49.90`, not ₹.

### 2f. The page
- New page copied from `jeevan.html`: USD prices in the hero, unlock buttons and sticky bar;
  `begin_checkout` / `purchase` events with `currency:'USD', value:49.90`; server-side tracking
  sends the report's currency. X pixel events already wired; confirm the Purchase event carries value.
- Copy review for a non-Indian reader: no ₹, no "UPI", no IST; explain "Vedic / sidereal"
  briefly since US readers know tropical sun signs. Report body: check for India-only phrasing.
- Legal: terms/refund pages need USD pricing and international refund wording — Razorpay's
  international activation review checks for this.
- Usual rules: `<head>` block (§2), sitemap + `robot.spec.js` (§3), reviews (§5), report buttons (§9).

---

## 3. Phases

| # | Phase | Who | Notes |
|---|---|---|---|
| 0 | Open the intl Razorpay account and apply for **international payments** (cards + PayPal); ask for USD multi-currency; webhook to `/api/webhook/intl` | Owner | Longest lead time (KYC + intl approval, often 1-3 weeks). Start now. Also check export-of-services / LUT for GST with your CA. |
| 1 | Market + price table + two-account plumbing (2a-2c) + tests | Dev | Generic for all products. Test-mode keys only. |
| 2 | International birth places + timezone (2d) + accuracy tests | Dev | Blocker for launch. Independent of phase 1. |
| 3 | Popup country code + email delivery (2e) | Dev | |
| 4 | Life Blueprint USD page (2f) + legal page updates | Dev | Mock and approve copy first (§17/§18). |
| 5 | End-to-end in Razorpay test mode with international test cards: order → pay → webhook → verify → reconcile → refund → dashboard shows $ | Dev | Then §20 audit loop. |
| 6 | Owner deploy, one real $49.90 payment, refund it, then start X ads | Owner | |
| 7 | Further products: one page + one `PRICES` row each | Dev | |

Phases 1, 2 and 3 don't depend on each other and can run in parallel.

---

## 4. Owner decisions (2026-12-18)

1. **URL:** `/us/<report-name>`, e.g. `/us/life-blueprint`. Same prefix for every future USD page.
2. **Indexing:** not indexed. `canonical` points at the India English page
   (`/us/life-blueprint` → `https://www.axtroshastra.com/en/life-blueprint`). Kept out of
   `sitemap.xml`. No hreflang tags (there is no Hindi twin). Still added to `robot.spec.js` so
   the smoke test checks it. **Canonical only, no `noindex`** (owner confirmed).
3. **Language:** English only. No Hindi twin, no `#axlang` toggle on `/us/` pages
   (deliberate exception to §7/§9).
4. **Price display:** ~~$99~~ **$49.90**. Charged amount is 4990 USD cents.
5. **Delivery:** email required on `/us/` pages, WhatsApp optional.
6. **Price by page only:** separate pages, no geo-redirect. Market comes from the route.
7. **Homepage:** `/us/` pages stay off `/`.

### Razorpay account
The international-enabled Razorpay account already exists (phase 0 mostly done). Before go-live,
confirm in that account: `axtroshastra.com` is its registered website, USD is enabled for
checkout, and a webhook points at `/api/webhook/intl` for `payment.captured`.

---

## 5. Progress

### 2026-12-18: `/us/life-blueprint` page built (phase 4, page only)
- `pages/us-life-blueprint.html`, made from `jeevan.html`: ~~$99~~ $49.90 everywhere, English only (no
  `#axlang`, no hreflang), canonical to `/en/life-blueprint`, og:url `/us/life-blueprint`.
- Contact: email required, WhatsApp optional with a country-code box (sent as E.164, e.g. `+447700900123`).
  Saved under its own sessionStorage key so it never mixes with the India page's contact.
- Copy for a non-Indian reader: "Vedic (sidereal)" explained in the hero, the "why different" block and a new
  FAQ; "upay" → "remedies"; FAQ adds price and email delivery.
- Removed for now: the "Explore reports" section and the teaser's "Explore more" links (every target is an
  INR page today); the 4.7★ rating tile and customer quotes (only the report count stays; US FTC rules on
  reviews make unverified quotes and ratings a real risk). Teaser copy lives in `static/tv-jeevan-us.json`.
- Page events send `currency:'USD', value:49.90` (begin_checkout, purchase).
- Route `/us/life-blueprint` in `api.py` returns **404 unless `US_PAGES_ENABLED=1`**: until the payment work
  lands, its buy button would open an INR order on the India account.
- Test: `tests/test_us_life_blueprint_page.py`.

**Known gaps (belong to later phases):**
- Birth city: the city list is India-only, so a US city can't be picked yet (phase 2).
- `/api/order` still makes INR orders on the India account (phase 1).
- A buyer who gives no WhatsApp number has no user row, so `/api/order` answers `contact_required` (phase 3:
  email-only users).
- Site-wide injected tracking still sends `generate_lead` as 1 INR to Google Ads and X, and server-side
  CAPI events are INR (phase 1, tracking currency).
- Smoke test (`robot.spec.js`) entry to be added when the page goes live; it would 404 until then.

### 2026-12-20: payment setup (phase 1)
- `markets.py`: market (`in` / `us`), USD price table (`blueprint` = 4990 cents), which account a currency
  belongs to, env names for both accounts, `format_amount`.
- `/api/kundli`: a report from a `/us/` path gets `meta.market = "us"`; a `/us/` request for a product with no
  USD price is refused (422).
- `/api/order`: a `us` report gets a USD order on the international account (`RAZORPAY_INTL_*`), the payment row
  stores `currency='USD'`, and the response carries the international `key_id`. India orders are unchanged.
- `/api/webhook/intl` (new, secret `RAZORPAY_INTL_WEBHOOK_SECRET`) and `/api/webhook` share one handler. Either
  way round, a payment from the wrong account never unlocks a report. A `us` payment must be captured, USD,
  for our own USD order, and exactly the amount stored on that order.
- `/api/verify`: picks the signing secret and the client from the order row's currency; same strict USD check.
- Reconcile backstop: asks each account only about its own orders; same strict check before recovering.
- Refund (`payments.refund`): goes to the account that owns the payment.
- Server-side ad events (Meta CAPI / GA4 / LinkedIn / X purchase): real value and currency (49.90 USD).
- WhatsApp: the approved `report_message` template says "Namaste ... ji" and "₹{{2}}", so a USD report uses
  the template named by `AISENSY_CAMPAIGN_INTL`, with `{{2}}` = "$49.90". **Until the owner creates and gets that
  template approved and sets the env var, USD buyers get no WhatsApp; email still goes.**
- `demo_guard`: a live international key also counts as "production".
- Tests: `tests/test_usd_payments.py`.

**Owner setup before go-live (`eb setenv`, never in code):** `RAZORPAY_INTL_KEY_ID`, `RAZORPAY_INTL_KEY_SECRET`,
`RAZORPAY_INTL_WEBHOOK_SECRET`; in the international Razorpay dashboard a `payment.captured` webhook to
`https://www.axtroshastra.com/api/webhook/intl`; optionally `AISENSY_CAMPAIGN_INTL`.

**Owner decision 2026-12-22: both items below are deliberately NOT being fixed for now** (skip the admin
dashboard and lead-tracking fixes). Until they are, read /us/ revenue from the international Razorpay
dashboard, not ours, and expect /us/ leads in Google Ads / X to show as 1 INR.
**Still open:** dashboard revenue counts USD cents as rupees (and shows the INR price for `/us/` rows); the
injected Google Ads / X bridges still send `generate_lead` as 1 INR.

### 2026-12-20: US birth places
- `gazetteer_us.json.gz`: 17 341 US places (population >= 1 000, 50 states + DC) with lat/lon and each place's own
  IANA timezone, built offline from geonamescache's bundled GeoNames data by `tools/build_gazetteer_us.py`.
- `gazetteer.suggest(q, limit, market="us")`: name prefix by population, a short nickname list (NYC, LA, SF, DC,
  Philly, Vegas, NOLA), and "City, ST" / "City, State" narrows to that state. India search is unchanged.
- `/api/city-suggest?market=us`; the `/us/` page asks for it ("City, State"). `/api/kundli` falls back to the US
  list (and accepts the "City, State" label) for a `/us/` report when no lat/lon/tz is sent.
- Daylight saving comes from the IANA zone at the birth date (`tz_offset_hours`), e.g. Phoenix never shifts.
- The `/us/` search also lists Indian places (owner decision, 2026-12-20: buyers there include people born in
  India). Name-prefix matches first, then by population, across both countries; Indian places read
  "Pune, Maharashtra, India". Places in other countries are not listed yet.
- Tests: `tests/test_us_gazetteer.py`, plus a typed-place case in `tests/test_usd_payments.py`.

### 2026-12-20: email-only checkout
- A `/us/` buyer who gives an email and no WhatsApp number gets an **email-only account** (`users.country_code`
  and `users.mobile` NULL) at `/api/kundli`, or at `/api/order` if the report has no account yet. They can pay;
  delivery sends the email and skips WhatsApp (never to Razorpay's contact, §1).
- Email-only accounts match only other email-only accounts by email, never a phone account (login is by phone,
  so matching by email would let anyone put a report into a stranger's account). An email-only account never
  replaces a phone account already on a report.
- **Schema change:** `users.country_code` / `users.mobile` become NULL-able. `db/schema_v2.sql` has it for new
  databases; on an existing database `db_v2.allow_email_only_users` runs at start-up **only when
  `US_PAGES_ENABLED=1`** (idempotent, a quick `ALTER TABLE users MODIFY ...`). Until it has run, an email-only
  buyer simply gets `contact_required` as before.
- India pages unchanged: no phone still means `contact_required`.
- Known limits: email-only buyers cannot log in to `/account` (they use the emailed report link); a buyer who
  later gives a phone gets a separate phone account; the dashboard lists buyers by phone, so email-only buyers
  show only under Razorpay's payment contact.
- Tests: `tests/test_email_only_checkout.py`.

### US Numerology (/us/numerology), 2026-12-21

Owner decisions: **$49, with $99 struck through**; email required, WhatsApp optional (any country). The rest
follows the /us/ decisions above: English only, canonical `/en/numerology`, not in the sitemap, not on the
homepage, dark (404) until `US_PAGES_ENABLED=1`.

- **Page:** `pages/us-numerology.html` is GENERATED from `pages/numerology.html` by
  `tools/build_us_numerology_page.py`. Rerun it after any change to the India page; every replacement must
  match exactly or it stops. It removes hreflang, the India review quotes and the 4.7 rating tile, and the
  India-only phone check. It adds email plus an optional international WhatsApp number, sends
  `variant:'/us/numerology'`, and reports USD 49 in tracking events. It also uses its own saved-report key,
  so an India report is never restored here.
- **Prices without forking the renderers:** the numerology renderers are shared with India and actively
  edited, so they are left alone. `numerology_us.localize()` runs after rendering on every page a US buyer
  sees (landing offer, preview, preview PDF, teaser fragment, paid viewer). It swaps ₹1,999, ₹1,000 and
  ₹999 for $99, $50 and $49. The test fails if any rupee sign survives.
- **Money:** `mulank_payment.price_of(rec)` charges a report with `meta.market="us"` 4900 USD on the
  international account (no pre-orders). `settle()` checks the stored order's currency, the account the
  payment came from, the amount and the currency.
- **Webhook:** new route `/api/mulank/webhook/intl`, using `RAZORPAY_INTL_WEBHOOK_SECRET`.
- **Verify** picks the secret and client from the order's currency.
- **Recovery** runs one sweep per account, each asking only about its own orders.
- **Delivery:** email (English, link plus PDF, sent once, recorded as `em`). WhatsApp only when a number was
  given AND `AISENSY_CAMPAIGN_INTL` is set; never the India template.
- **Tracking:** Purchase is 49 USD.
- **Win-back:** the US form stores consent `2026-12-us-mulank`, which is not in
  `winback.CONSENT_VERSIONS`, and `/us/` variants are not in `winback.LINKS`. So no India-template
  reminder reaches a US buyer.
- **Life Blueprint fix:** US buyers' delivery email is now English (it was "Namaste! Aapki ... report ready hai").
- **Owner setup before go-live:** on the international Razorpay account, add a second webhook,
  `https://www.axtroshastra.com/api/mulank/webhook/intl` (event `payment.captured`, same secret as
  `/api/webhook/intl`).
- **Tests:** `tests/test_us_numerology.py`. The 8 database-free tests pass. The end-to-end database tests
  (order, webhook, verify, recovery, email delivery, India unchanged) have NOT been run yet: the local MySQL
  (Docker) is down.

### US Career Intelligence (/us/career-intelligence and /us/career-intelligence-v2), 2026-12-31

| US page | India page | Flow |
|---|---|---|
| `/us/career-intelligence` | `/en/career-intelligence` | free preview, then pay |
| `/us/career-intelligence-v2` | `/en/career-intelligence-v3` | form, then pay, no preview |

- **Price:** $9.99 with $24.99 struck through, the same as the other US pages (`markets.USD_PRICES`). Both pages sell the
  same product (`career_intelligence`), so they share one price.
- **Generated:** `python tools/build_us_career_pages.py .` writes both pages and `static/tv-ci-us.json` from the India
  files. Rerun it after a change to those files or to the USD price; it stops if a rupee price is left.
- **Follows the /us/ rules above:** English only, email required, WhatsApp optional, US and Indian birth places, not in
  the sitemap or on the homepage, dark (404) until `US_PAGES_ENABLED=1`. No customer quotes, no star rating, no links to
  rupee-priced reports.
- **Search:** `/us/career-intelligence` has its canonical at `/en/career-intelligence`. `-v2` is `noindex` with its own
  canonical, like the India v3 it is made from.
- **Different from the India text on purpose:** the India page says other sites assume 12 noon for an unknown birth time.
  We do too, so the US page says so. The US page also asks for a missing rough birth time instead of using 1 PM.
- **Payment, webhook, refund, email:** the existing `/us/` code, unchanged. No new Razorpay webhook is needed.
- **Tests:** `tests/test_us_career_intelligence.py`.
