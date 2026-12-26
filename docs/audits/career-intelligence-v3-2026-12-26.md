# Audit: /en/career-intelligence-v3 (26 Dec 2026)

## Round 0 (author)
Kept fixed-text report pages out of the samples; blocked a blank birth time; stated the noon rule for unknown times.

## Round 1 (independent reviewer): 8 confirmed, no payment or recipient bug
| # | Finding | Result |
|---|---|---|
| 1 | "Astrological basis" claim: report pages 25-26 always say Saturn (17 of 120 charts really are) | Claim removed. Report not changed, see below |
| 2 | FAQ said all timing is personal; pages 43 and 53 are fixed text | FAQ names those pages |
| 3 | Early-career pitch hid that the report assumes long experience | Said plainly |
| 4 | "When could my next promotion come?" gets no date in the report | Now "How is ... likely to come?" |
| 5 | Razorpay script failing once could not be retried | Script is fetched again on retry |
| 6 | A hanging /api/order or /api/kundli left the overlay up | 20 s and 30 s limits |
| 7 | A bad value in the hidden minute box blocked submit with no message | Box disabled when hidden |
| 8 | E2E passed without /api/verify and tracking | Both asserted; retry, hang, free pass, already paid added |

## Round 2 (new independent reviewer): 6 new, round 1 fixes confirmed
| # | Finding | Result |
|---|---|---|
| 1 | After the Back button, the time fields shown did not match the time sent | Fields re-read on load and pageshow |
| 2 | "Building your report" had no limit if the check hung | 10 s per check, 90 s overall, then "don't pay again" with a link |
| 3 | "Same timing every time" is false: timing depends on the order date | Copy corrected |
| 4 | "What hides your work" is not in the report | Copy corrected |
| 5 | Income question pointed to pages that do not discuss income | Now "Answered on page 2" |
| 6 | E2E ignored the Razorpay options and the save time limit | Both asserted |

## Round 3 (new independent reviewer): 7 new, round 2 fixes confirmed
| # | Finding | Result |
|---|---|---|
| 1 | Back from the paid report could restore the page under "Building your report" for good | Shows "Your report is ready" with a button to open it |
| 2 | Minute 75 was silently changed to 59 | Refused; the visitor corrects it |
| 3, 4 | Two "who it is for" lines and page references did not match the report | Corrected |
| 5-7 | E2E missed a broken win-back screen, a pass never sent, and a wrong purchase amount | All asserted |

## Round 4 (new independent reviewer): 3 new, all low; round 3 fixes confirmed
| # | Finding | Result |
|---|---|---|
| 1 | Back after opening a late-confirmed report left the message covering the page | Fixed, asserted |
| 2, 3 | E2E missed a wrong GA purchase value and a broken used-pass message | Both asserted |

Findings per round: 8, 6, 7, 3 (the last with no high or medium). The 4-round limit is reached without two identical
rounds, so by CLAUDE.md 20b the owner decides whether this is ready. The round 4 fixes were checked by tests, not by a fifth reviewer.
Never exercised: real Razorpay checkout and WhatsApp delivery.

## Existing problem in the paid report (owner to decide, not part of this change)
English report pages 8, 13, 25, 26, 37, 42, 43 and 53 carry fixed sample text (CLAUDE.md 22), some of it contradicting
the buyer's own answers on pages 2 and 3. `career_intelligence_assets.py`, `career_intelligence_report.py`.
Round 2 also found: on page 2, answers 2 and 9 contradict each other in 100 of 300 random charts ("Not right time to
switch" and "your chart says move"), and the "best window in the next three years" can start in the past.
Round 3 also found: the best window can fall outside the three years shown (41 of 300 charts; page 3 can say
"Jul 2029 - Dec 2031 in 2028"); page 2's job/business answer can contradict page 32's score (44 of 400); page 15 always
says "deliberate-evidence", even for a risk taker.
