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
| Language | English first. Hindi after the English is approved. |

## Sections, in order
1. **Hero**: what it is, price, "Get my report", three real report pages.
2. **Nine questions**: the nine questions page 2 answers, each with the pages that go deeper.
3. **What you get**: the six parts, page ranges, one real page from each, and how to use it.
4. **Who it is for and why**: six situations and what the report gives each, then who should not buy it.
5. **How it is worked out, and who we are**: method, how to check our chart yourself, team, company, payment, privacy, limits.
6. **Order**: price, what happens after payment, form.
7. **FAQ**, then footer.

## Facts the copy relies on (checked in code)
- 59 pages; nine answers on page 2: `career_intelligence_report.py`, rendered and counted.
- Swiss Ephemeris, Lahiri ayanamsa: `engine.py`. Do not write "NASA" or "JPL data".
- Unknown birth time is calculated at 12:00 noon, a rough time at the middle of the band: `api.create_kundli`.
  Say so. Never say "other sites assume noon".
- Not every page is personal. Some pages are the same for every reader, so never write "every page is about you".
- The "Astrological basis" notes on report pages 25 and 26 always say Saturn, whatever the chart: never sell them as proof.
- The promotion answer has no date: say "how", not "when".
- A generated report cannot be cancelled; a paid but undelivered one is put right: `/terms` 10 and 11.
- Sample pages are real renders for a made-up person (Neha Kulkarni, 18 May 1984, 07:45, Pune), labelled as a sample.

## Behaviour
- Every missing or impossible input shows an inline message; a blank birth time is never sent.
- Closing Razorpay keeps the report: the same details reopen payment, changed details build a new report.
- `?rid=` win-back links open this page with "continue to payment" (`winback.LINKS`, `static/ax-restore.js`).
