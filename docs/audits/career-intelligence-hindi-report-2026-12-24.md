# Hindi Career Intelligence report: audit log (2026-12-24)

Status: **not fully gated.** MySQL was not available, and the owner chose to skip the database tests. Two review rounds were run and their findings fixed; no clean round has been run after the last fixes, so the loop in CLAUDE.md section 20b has not converged. Do both before pushing.

## Design
- `career_intelligence_hi_report.render_career_intelligence_hi(payload)` renders the English report, rebuilds the chart-dependent blocks from the payload, then looks up every other text in `career_intelligence_hi_data`. Missing text is logged and fails the tests.
- `api.create_kundli` sets `meta.lang` to `hi` for `/hi/` orders; `api._render_for` picks the renderer.
- Sample: `python tools/make_report_samples.py pdf career-intel-sample-hi`, then `images`.

## Checks
- 1,440 random charts, all 12 lagnas: no English left, no missing text, 59 pages each.
- 48 charts measured in headless Chrome: no overflow, no overlapping drawing labels.
- Real PDF from `pdfgen`: 59 pages, 323 x 623 pt, bundled Mukta font. Pages checked by eye for clipped matras.
- English render through `_render_for` is identical to calling the English renderer, whose files are unchanged.
- Not run: any test using the `client` fixture (includes the Hindi and English order-to-report tests), Playwright E2E, robot_customer.

## Round 1 (independent), fixed
Page 2 promotion line read as "more than"; tied life-stage scores named one band; past peaks; page 8 contradicted page 7; journey marker for Sun/Jupiter periods; gender agreement; "Ownership", "hierarchy" and "skip evidence" wording; period "about to finish" with years left; section 5b words; one decision style with two names; unsupported Visionary claim.

## Round 2 (independent), fixed
Page 42 contradicted page 43 on ties (caused by the round 1 fix); period "just begun" after 6 years; exact age at the end of the peak band; page 20 heading; list of non-adjacent bands; a share-button assertion that could not fail (removed).

## Open: in the English report too, not changed here
- Fixed sample-customer text on every English report: "Saturn-ruled", "Phase ends ~2029", "between 45 and 55", "Year 2 ahead", archetype matrix position, decision reading (section 22).
- Page 2 can say "not the right time to switch" while page 3 says the window is now.
- A blank name crashes the renderer.
- Life-stage scores are often tied or flat, because the dasha tree stops about 10 years ahead.

## Added after round 2
PDF download and WhatsApp share buttons (section 9) on the English, English v2 and Hindi report pages: the fixed bar the Diwali and Annual reports use. It is on the served page only, never in the PDF.

## Release note
Previews made on `/hi/career-intelligence` before this change have `lang = en` and would unlock an English report. Ship the landing page and this change together.
