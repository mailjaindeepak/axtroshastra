# Audit: US numerology page localisation (2026-12-22)

Branch `feature/us-numerology-localize`, base `origin/aws-mysql` 59c4f5c. Owner brief: US wording on /us/numerology
(Birthday / Life Path / Name Number, Month-Day-Year date, email-only form, free-preview wording, short consent,
Lo Shu explained, FAQ fixed, US sample, privacy-safe funnel events). India pages unchanged.

Owner decisions (22 Dec 2026): honest email line ("Your preview opens right here. We'll email your full report link if
you buy.") instead of promising a preview email that does not exist; a short FAQ note that 11 and 22 show as 2 and 4
(no master numbers); no marketing checkbox (nothing would honour it).

## Round 0: author

- Checked the three names against numerology.py: Mulank = birth day reduced, Bhagyank = day+month+year digit sums
  reduced (no master numbers), Namank = Chaldean letters of the full name. Relabelled only; no calculation changed.
- Found while building: the existing sample (India's too) is the older two-number report, not the 21-page blueprint
  buyers get. The US sample is built from the blueprint. India's sample is left as it is (follow-up for the owner).
- Bug found in the browser: the submit handler's parameter `ev` hid the new event helper `ev()`, so every submit
  threw after the request and the preview never opened. Renamed to `axEv`; test guards against shadowing.

## Round 1: independent reviewer

| # | Finding | Status |
|---|---|---|
| 1 | Paid PDF (download + email attachment) built before the US pass: buyer saw "Mulank" in the PDF | CONFIRMED, fixed (`mulank_fulfilment.py`), test `test_the_paid_us_pdf_uses_the_us_wording` |
| 2 | British spellings left in the blueprint ("favour", "centred"...); test only covered the older report | CONFIRMED, fixed: stem list in `numerology_us.SPELLING`; test now covers teaser, preview and blueprint; scan of 56 birth dates (168 documents) clean |
| 3 | "What you get" listed a 3-year snapshot and working style that the on-page preview does not show | CONFIRMED, fixed: list rewritten to match `numerology_teaser` output |
| 4 | Day-first "14·03·1991" in the working; "date of birth" in rendered text | CONFIRMED, fixed: shown as "March 14, 1991"; "birth date" |

Quality notes, not changed: Razorpay email prefill is lost after a page refresh; US analytics value is a fixed 49;
the server records the current US consent version regardless of the page's value (a cached old page would be
recorded as the new version); a stale comment in the sample tool (fixed).

## State

Not converged: one independent round. Database tests were not run locally (no MySQL); CI runs them on push.

## Owner change: no sample on the India page (22 Dec 2026)

`/en/numerology` no longer has "View a sample report" or the sample overlay. The page script only wires the overlay
where a page has one. The US builder adds the button and overlay back for `/us/numerology` (US sample files); the
built US page is byte-identical apart from those guarded script lines. `static/numerology-sample.*` stay on disk, so
any old shared link still opens. Checked: India form posts (mocked) with no script errors, sticky bar and Escape/Tab
are safe without a dialog; US sample opens with 21 pages and closes. Not re-audited by an independent reviewer.
