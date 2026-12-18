# WhatsApp follow-ups: audit log

Base `origin/aws-mysql` @ 9840c2f, branch `feature/whatsapp-followups`. Each round is a fresh reviewer. Reproduce or drop.

| Round | Finding | Result |
|---|---|---|
| 1 | AiSensy 5xx was retried, so a person could get the message again | Confirmed, fixed: never retried |
| 1 | A typed "name" such as a link went into the message | Confirmed, fixed: plain names only, else "there" |
| 1 | An outage used up everyone's one chance; long credit shortages too | Confirmed, fixed: run stops; credits, key and connection problems are free |
| 1 | Test route put a full phone number in the URL | Confirmed, fixed: last 4 digits, must be on the Team list |
| 2 | A privacy-page test still expected the old date | Confirmed, fixed |
| 2 | Checkout soon after a lead message was never reminded (24-hour wait against 24-hour age) | Confirmed, fixed: its 24 hours start after the wait |
| 2 | Compatibility messages could greet the partner | Confirmed, fixed: "there" |
| 2 | Any 400 mentioning "phone" or "blocked" was treated as personal | Confirmed, fixed: only opt-out is |
| 3 | Someone who paid under another number, giving this one only to Razorpay, could be messaged | Confirmed, fixed |
| 3 | The round 2 checkout fix missed lead messages with an unknown outcome | Confirmed, fixed: one shared rule |
| 4 | Clean, no findings | |

The 4-round cap is reached with one clean round, not the two in a row that CLAUDE.md section 20b asks for.
After round 4 the author added a separate on switch (`WINBACK_ENABLED`), so a test send does not also start
real sending. It has tests but no separate review.

## Not verified
- The SQL has not run on MySQL. The logic passed on a SQLite stand-in. CI has MySQL 8.4 and runs `pytest db/`.
- AiSensy's exact format for the button value ({{3}}). Check it against the campaign's sample request and one test send.
