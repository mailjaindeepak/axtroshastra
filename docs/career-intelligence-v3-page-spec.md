# /en/career-intelligence-v3: landing page spec (26 Dec 2026)

A test variant of `/en/career-intelligence`. Same product (`career_intelligence`), same report, same price (Rs 499).
Build against this doc; if the page needs to differ, change this doc first.

## Owner decisions (26 Dec 2026)
| Question | Decision |
|---|---|
| Where | New test page. The live page stays as it is. Not in the sitemap, `noindex,follow`, self-canonical. Not on the homepage. |
| Flow | Form, then straight to Razorpay, no preview (same as marriage-v3). |
| Proof | Only what we can prove. No ratings, report counts, reviews or countdown until there is real data. Owner later asked for a struck MRP of ₹999 (hero, order section, bottom bar), line icons, and no address under "Who is behind it". |
| Audience | All professionals, organised by situation, not by age. |
| Language | English first, then Hindi (built 26 Dec after the English was approved). |

## Sections, in order
1. **Hero**: what it is, price, "Get my report", three real report pages.
2. **Nine questions**: the nine questions page 2 answers, each with the pages that go deeper.
3. **What you get**: the six parts, page ranges and how to use each. Text and icons only: the page screenshots were cropped and made the section too long (owner, 26 Dec).
4. **Who it is for and why**: six situations in compact cards, no page references (owner, 26 Dec), then who should not buy it.
5. **How it is worked out, and who we are**: method, how to check our chart yourself, the sample person's North Indian kundli, team, company, payment, privacy, limits.
6. **Order**: price, what happens after payment, form.
7. **FAQ**, then footer.

Every section has background art, reused from the Life Blueprint page: `hero-3.webp` behind the hero and order form,
and its zodiac wheel, stars and sigil as `static/sx-*.svg` elsewhere.

## Facts the copy relies on (checked in code)
- 59 pages; nine answers on page 2: `career_intelligence_report.py`, rendered and counted.
- Swiss Ephemeris, Lahiri ayanamsa: `engine.py`. Do not write "NASA" or "JPL data".
- Unknown birth time is calculated at 12:00 noon, a rough time at the middle of the band: `api.create_kundli`.
  Say so. Never say "other sites assume noon".
- Not every page is personal. Some pages are the same for every reader, so never write "every page is about you".
- The "Astrological basis" notes on report pages 25 and 26 always say Saturn, whatever the chart: never sell them as proof.
- The promotion answer has no date: say "how", not "when".
- A generated report cannot be cancelled; a paid but undelivered one is put right: `/terms` 10 and 11.
- `static/ci-v3-kundli.svg` is the preview's own drawing (`_buildKundli` in `career-intelligence.html`) with engine positions.
  Report page 54 prints the same positions in the South Indian layout, so the caption says so.
- Sample pages are real renders for a made-up person (Neha Kulkarni, 18 May 1984, 07:45, Pune), labelled as a sample.

## Hindi page: `/hi/career-intelligence-v3`
- `pages/career-intelligence-v3.hi.html`: same sections, ids and scripts as the English page. Change both together.
- Orders from it get the Hindi report. Sample pages are the existing `static/career-intel-sample-hi-NN.jpg` (Rajesh Menon,
  14 Mar 1972, 10:30, Bengaluru; `tools/make_report_samples.py`), and `static/ci-v3-kundli-hi.svg` is the same person.
- The FAQ on personal pages differs on purpose: in the Hindi report only pages 4, 5, 24 and 57 to 59 are the same for everyone
  (five charts compared), while the English report also repeats pages 43 and 53.
- The language switch carries birth details and phone, but never the name or a report already made.

## Price variant: `/en|hi/career-intelligence-v4` (28 Dec 2026)
- Copies of the v3 pages sold at the full MRP of Rs 999: no struck price, no discount. Same report and same flow.
- Charged by variant: `CAREER_INTEL_V4_PRICE_PAISE` in `api.py`. Pay buttons are named `pay_999` and `pay_999_retry`.
- To keep the price test fair, make any other change on both v3 and v4.

## Behaviour
- Every missing or impossible input shows an inline message; a blank birth time is never sent.
- Closing Razorpay keeps the report: the same details reopen payment, changed details build a new report.
- `?rid=` win-back links open this page with "continue to payment" (`winback.LINKS`, `static/ax-restore.js`).

## Events saved in our own database

Same set and same rules as Life Blueprint v2, on both language pages:

- Funnel: `page_view`, `form_start`, `generate_lead`, `begin_checkout`, `purchase`.
- `form_start` fires once, on the first real entry (typing or choosing), never on a tap or focus.
- `scroll` with label `25`, `50` or `75`, once each. Depths passed by a button's jump are not counted, and reminder links (`?rid=`) send none.
- `button_click` with the button's `data-ev` name. Names are identical in English and Hindi.

`scroll` and `button_click` need the server part from `feature/life-blueprint-v2` (`axEvent`, the `/api/event` label and the `events.event_name` change). Until that is deployed the page makes the calls and nothing is saved.
