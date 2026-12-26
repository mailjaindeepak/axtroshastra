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

## Existing problem in the paid report (owner to decide, not part of this change)
English report pages 8, 13, 25, 26, 37, 42, 43 and 53 carry fixed sample text (CLAUDE.md 22), some of it contradicting
the buyer's own answers on pages 2 and 3. `career_intelligence_assets.py`, `career_intelligence_report.py`.
