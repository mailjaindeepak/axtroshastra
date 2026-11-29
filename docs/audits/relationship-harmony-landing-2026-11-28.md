# Audit: Relationship Harmony Vastu Report (landing page, preview, payment guard, 16-card report)

Branch `feature/relationship-harmony-vastu`, based on `upstream/aws-mysql`. Spec: `docs/relationship-harmony-vastu-spec.md`. Status: **NOT CONVERGED.** Rounds 1 and 2 done and their fixes applied; round 3 (a fresh review of the round 2 fixes) and the database test gate have NOT been completed yet. Per CLAUDE.md section 20e this PR is not ready to merge until both are done and this file says so.

## What was and was not run
- Run, green: 175 database-free tests (`tests/test_rhv_engine.py`, `tests/test_rhv_report.py`) with `pytest --noconftest`.
- Run, green: a 16-page PDF print at 323x623 pt from the real renderer (Chrome, headless), and a real-browser pass of the landing page against a throwaway local server with every outside host blocked.
- **NOT RUN:** every test that needs MySQL (landing/API, payment, payment readiness, funnel events reaching the `events` table, the Vastu Career and Numerology regression files, the full suite), Playwright E2E, the Robot Customer smoke (Node is not installed on the author's machine), `tests/test_report_buttons.py`, `tests/test_hindi_leakage.py`. Nothing here may be read as proof of those.
- Environment differences from CI: Python 3.13 (CI uses 3.12); `pyswisseph` has no Windows 3.13 wheel (a `pysweph` substitute is installed).

## Round 0 (author self-audit)
Known and recorded before any review: working-default Vastu rules (section 11 of the spec, all PENDING owner approval); the sale gate (`READY_FOR_SALE=False`, `/api/order` returns 409); two reviews, not the 5 to 8 CLAUDE.md section 5 asks for; no Hindi twin yet (owner decision).

## Database-free gate run (29 Nov 2026, Python 3.13, every `.env` variable blanked, `ALLOW_NO_DB=1`)
- Full `pytest tests db` on this branch vs a clean export of `upstream/aws-mysql` (d459a4c): **both 6 passed, 3 collection errors, rest skipped (branch 1,881 skipped, upstream 1,571 skipped; the 310 difference is this PR's new tests).** The 3 errors are the same on both trees (`tests/test_annual_banned_words.py`, `tests/test_annual_report.py`, `tests/test_engine_annual.py`: `ValueError: too many values to unpack` from the Windows Swiss Ephemeris substitute): environmental and pre-existing. **No new failure and no new collection error from this PR.**
- This run PROVES ALMOST NOTHING about behaviour: nearly every test is skipped without MySQL. It only shows that the new files import and collect.
- `pytest --noconftest tests/test_rhv_engine.py tests/test_rhv_report.py`: 186 passed (no database needed).
- Real server boot (sealed env, no database): `/en/relationship-harmony-vastu` 200, bare path 301, sitemap and homepage contain it, `POST /api/relationship-harmony` returns a teaser and returns 422 with the field name for a loose date and a missing phone, no traceback in the boot log. `/healthz` returns 503 because it checks the database (unchanged by this PR).
- NOT RUN: all MySQL tests, Playwright E2E, the Robot Customer smoke (no Node), `tests/test_report_buttons.py` for this product, Hindi leakage, the CI import audit on Python 3.12.

## Round 1 (three independent reviewers: payment/API, page/funnel, engine/renderer)
Each finding was checked against the code. "Fixed" means fixed in this branch with a test; "Shared" means the defect is in code other products use and is OUT OF SCOPE for this PR by the owner's decision (separate small PR, stacked); "Owner" means a decision is needed.

| # | Sev | Where | Finding | Disposition |
|---|---|---|---|---|
| 1 | blocker | `pages/relationship-harmony-vastu.html` `checkout()` and the sticky bar | Unlock buttons were dead while the sale gate was closed (an early `return` on `T.ready===false`): no order, no 409, no message. Reproduced. | **Fixed.** The buttons call the server; the 409 message shows. Test: `tests/test_rhv_funnel_events.py::test_gate_closed_unlock_is_refused_by_the_server_...` |
| 2 | major | `relationship_harmony_report.py` pages 10, 11 | Names were escaped twice (D'Souza showed as `D&#x27;Souza`). Reproduced. | **Fixed** (raw names passed in). New test `test_names_are_escaped_exactly_once`. |
| 3 | minor | same, `.head`/`.remember` | A single unbroken 60-character name overflowed the page. Reproduced. | **Fixed** (`overflow-wrap`). |
| 4 | major | `api.py` `create_order` reuse block (this PR's code) | Two simultaneous taps could both miss the order reuse and create two live Razorpay orders (double charge if both were paid). Reasoned, not run. | **Fixed:** report row locked with `SELECT ... FOR UPDATE` and the reuse read is a locking read. New test `test_two_simultaneous_orders_...` (**needs MySQL, not yet run**). |
| 5 | minor | engine `_parse_dob`, `today`, `_clean_name` | Looser than the spec: `2000-1-5`, a leading space, fullwidth digits were accepted; a `datetime` for `today` raised `TypeError`; a zero-width or control-character name and non-string names were accepted. Reproduced. | **Fixed** with tests. Zero-width joiner is deliberately kept (Indian scripts). |
| 6 | minor | engine content | Page 4 promised "where they differ, we say so" but nothing does; an "ideal" verdict said "keep it" while the move list said to shift the bed; the "change" verdict promised pages that show a bed change even when the bed cannot move. | **Fixed** (wording). |
| 7 | minor | page FAQ | "five free changes for tonight" was false: only one fix is free. | **Fixed.** |
| 8 | minor | page JS | `t.names.partner` missing printed "undefined"; a non-array `t.locked` threw after state was stored; a stale "not completed" message stayed after a later success. | **Fixed.** |
| 9 | major | shared beacon (`api.py` `_BEACON_SCRIPT`) | The `?pass=<token>` link is saved in `events.page_url` and read by analytics before the page strips it. Also true for Vastu Career. Strict test kept: `test_pass_token_is_not_stored_in_the_events_table` (expected to FAIL until fixed). | **Shared.** Separate PR (owner agreed). |
| 10 | major | shared `_deliver_paid_report` | A free-pass unlock sends a Rs 99 server Purchase to the ad platforms (`tracking.py` docstring says not to). Strict test kept: `test_a_free_pass_unlock_sends_no_server_side_purchase_event` (expected to FAIL until fixed). | **Shared.** Separate PR. |
| 11 | minor/major | shared `tracking.track_purchase` | The report id (also the private access link) is sent to Meta, GA4, LinkedIn, OpenAI and X as the event id; Numerology hashes it instead. For this product the report holds two people's names and birth dates. | **Owner decision needed.** |
| 12 | minor | shared `/api/refund`; `_find_recoverable_v2` / `_reconcile_and_deliver` | Refund only records a row (does not mark the payment refunded or relock the report); the recovery loop applies a captured payment without the strict amount/currency/order check. | **Shared.** Documented, not changed. |
| 13 | minor | shared footer disclaimer | The injected footer says reports use "planetary positions"; this product has no chart. | **Owner decision needed** (shared legal text). |
| 14 | major | owner gate | The homepage card, two homepage reviews and sitemap entry advertise a product that cannot be bought yet. | **Owner decision recorded** (card approved; spec says it must not go live before the report is sellable). Do not deploy while the gate is closed. |
| 15 | minor | page | After a timed-out verify, a second tap hits `already_paid` and redirects without a Purchase event; a pass user who refreshes loses the pass; `/api/verify` has no client timeout. | Open, minor, documented. |

## Checked and found correct (round 1)
Wrong amount, currency, status or product cannot unlock a report; the sale gate cannot be bypassed by a free pass, verify, the webhook or recovery; Vastu Career behaviour is unchanged by the generalised `_paid_product_problem` (diffed against the old function); no SQL injection; funnel events fire once each with the report id as event id and Purchase never fires for a closed or failed payment, a free pass or a revisit; no name, date of birth or phone goes to a third party; no XSS (all API text goes through `textContent`, injected `<img onerror>` did not run); all 16 cards for 2,106 input combinations; no sample-couple data or Vastu Career wording in the report; no bed-moving instruction in any "cannot move" fix; banned-word and dash scans clean.

## Round 2 (three fresh independent reviewers, HEAD 60f72db)
Round 2 confirmed the round 1 fixes and the "checked and correct" list above, and found NEW issues, so the audit is not converged (two consecutive rounds with no new bug are needed, hard cap 4 rounds).

| # | Sev | Where | Finding | Disposition |
|---|---|---|---|---|
| 16 | low-med | `api.py` order-reuse block (my round 1 fix) | The `payments ... FOR UPDATE` range read could take a gap lock; two different reports' first orders could deadlock (InnoDB 1213, a 500 for one buyer). Not reproduced. | **Fixed.** The step now runs in READ COMMITTED (no gap locks, latest-commit reads) after a commit; reuse returns release the lock. |
| 17 | low | same | "Paid" was read before the lock and not re-checked; a webhook between the two could allow a second order. | **Fixed.** `SELECT status ... FOR UPDATE` then `already_paid` if paid. Test added. |
| 18 | low | same | The reuse path returned without committing, losing the visitor-identification write. | **Fixed** (commit before the step). |
| 19 | medium | engine `_clean_name` | Names made only of U+200E, U+00AD, U+200D, U+202E (bidi/format characters) passed validation and could show a blank or spoofed name. Reproduced. | **Fixed:** soft hyphen and bidi controls stripped, at least one visible character required (ZWJ/ZWNJ inside real names kept). Tests added. |
| 20 | medium | engine `report_content` | `today` as a `datetime` raised `TypeError` on the renderer path. Reproduced. | **Fixed** inside `_parse_dob`. Test added. |
| 21 | low | report content | Page 3 said "every step also works if you keep it where it is" while later pages told some buyers to turn the bed; page 9 suggested a "solid headboard" (a purchase) on a free-changes report. | **Fixed** (wording), tests added. |
| 22 | low | page JS | Back after the payment redirect (bfcache) left the unlock buttons disabled; `begin_checkout` could fire when the Razorpay script failed to load; a malformed `locked` item half-restored the preview. | **Fixed.** |
| 23 | low | page JS | `payment.failed` re-enables the buttons while Razorpay's modal is still open (a click in that window could start a second checkout; the server reuses the order); a few stale or imprecise messages (free-pass timeout wording, `VERIFY_NET_FAIL` carry-over). | Open, minor, documented. |
| 24 | low | server | The create route's API accepts names such as "12345" and stores an unvalidated `meta._email` (Vastu Career does the same); the page requires a letter in a name. Page text uses `textContent`, so no XSS. | Open, minor, documented. |
| 25 | low | report layout | With two 60-character names the page 16 title lines touch, and on some pages the Remember block sits close to the page number. No overflow, nothing clipped. | Open, cosmetic. |
| 26 | low | tests | The report vocabulary test uses a spread, not all 81 Mulank pairs x 27 combinations; `text_of` strips attributes (SVG `aria-label`); `BED_MOVING` is a narrow list. The reviewer scanned the full matrix with a wider verb list by hand and found no violation. | Open; follow-up to widen. |

## CI failure after PR #148 merged (29 Nov 2026) and the fix branch
PR #148 was merged on the owner's decision before the database gate and audit round 3 had run. `aws-mysql` CI had been green on d459a4c; after the merge (140286e) "Python tests (engine + API)" failed, and the scheduled `ops-monitor` failed. The owner pasted the CI log: 4 failures. All 4 were reproduced here against a private MySQL 8.0 (port 3399, scratch data dir; never the owner's MySQL) and fixed on `fix/relationship-harmony-ci-green`:

| CI failure | Cause | Fix |
|---|---|---|
| `test_a_free_pass_unlock_sends_no_server_side_purchase_event` | shared bug (audit #10): `_deliver_paid_report` sent a server Purchase for a free pass | `free_pass=True` skips `track_purchase` |
| `test_pass_token_is_not_stored_in_the_events_table` | shared bug (audit #9): `?pass=` stored in `events.page_url` | `beacon.clean_page_url()` (case-insensitive) before storing; the page removes the token in a script at the top of `<head>`; new `tests/test_beacon_pass_token.py` |
| `test_every_funnel_event_reaches_the_events_table_for_a_real_sale` | MY WRONG TEST ASSUMPTION: expected `payments.method == 'upi'`; the browser `/api/verify` path stores no method | corrected the assertion (status/amount/currency kept). All five-event assertions before it had passed. |
| `test_gate_closed_unlock_is_refused_...` | MY TEST COUNTING: it also counted its own direct `/api/order` call | counts only the click's call |
| (not in CI, found here) `test_two_simultaneous_orders_...` | the `FOR UPDATE` row lock from round 2 deadlocked against `attach_user` (MySQL 1213) | replaced by a per-report advisory lock (`GET_LOCK('rhv_order:<rid>')`); no row locks |
| `ops-monitor` (live site) | the new page 404s live until deployed and was not in the bot's merged-before-deploy list | added to the `PENDING_DEPLOY` default in `robot.spec.js` |

Results (Python 3.13, Windows, private MySQL 8.0.43; CI uses 3.12 on Linux):
- This PR's tests (`test_rhv_*.py`, `test_beacon_pass_token.py`): **310 passed, 0 failed** (including the real-browser funnel-events test, the race test and both shared-bug tests). Before the fixes: 5 failed, 305 passed.
- Full `pytest` on the fix branch: 1,560 passed, 275 failed, 7 errors. Pre-merge baseline (d459a4c export): 1,247 passed, 274 failed, 7 errors. **281 failures are identical on both trees** (Windows + Python 3.13 + the Swiss Ephemeris substitute: annual, celebrity, dashboard, Hindi, contact capture, etc.), so they are environmental and pre-existing here. The only difference was `tests/test_mulank_browser.py::test_the_whole_journey_in_a_real_browser[desktop-1280]` (a Numerology real-browser timeout under full-suite load); re-run twice on each tree it passed 5/5 every time, so it is a timing flake, not a regression.
- NOT RUN: Playwright E2E, the Robot Customer smoke (no Node), CI itself on Linux/3.12. Whether CI is green again is not known until the fix is pushed and CI runs.

## Sale opened (29 Nov 2026, owner decision)
The owner asked twice for the payment gateway to work and for the report to be put on sale. `READY_FOR_SALE` now defaults to True (`RHV_SALE_CLOSED=1` closes it without a code change). This was done knowingly with the Vastu rules still working defaults (spec section 11), the audit not converged, and the live Razorpay/WhatsApp setup unproven. Tests: this PR's 315 database tests pass against a private MySQL 8.0; 6 Numerology tests fail identically on the pre-merge baseline (Windows, Python 3.13; pre-existing here). NOT proven: a real Razorpay payment, WhatsApp delivery, the live webhook. Open before the first customer: one real test purchase and refund, review of privacy/terms for the partner's name and date of birth, the report-link-to-ad-platforms decision.

## Still to do before this audit can be called converged
1. Run the database gate (`run_rhv_gate.py`) and record every result here, including expected failures for findings 9 and 10 until the separate PR lands.
2. Round 3: a fresh independent reviewer re-checks the round 1 and round 2 fixes and looks for anything new. Stop only when two consecutive rounds confirm the same set with no new bugs (hard cap 4 rounds, then escalate to the owner).
3. Owner decisions: findings 11 and 13, the shared legal disclaimer on the report page, the Share-on-WhatsApp button, approval of the working-default Vastu rules, and when to open the sale gate.
