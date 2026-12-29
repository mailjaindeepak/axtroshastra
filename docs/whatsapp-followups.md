# WhatsApp follow-ups: abandoned checkout and abandoned lead

Code: `winback.py` (who and when), `whatsapp_sender.py` (AiSensy call), `api.py` (timer + admin routes),
`db/message_log.sql` (send log), `static/ax-restore.js` (reopens a saved preview).

## Owner decisions (2026-12-16)

| Topic | Decision |
|---|---|
| Templates | Checkout: `checkout`. Lead: `lead_dropoff`. Both English, also for Hindi visitors. |
| Timing | Runs every 15 minutes. The 10:00 run handles events from 9:30 to 9:45. |
| Which events | Only the newest 15-minute slot: the 10:00 run covers 9:30 to 9:45. Nobody older is messaged, so a slot missed by quiet hours, a restart or the per-run cap is skipped, not sent late (owner's decision, 19 Dec 2026). |
| Frequency | Each message once per person, ever. A person = last 10 digits of the mobile. |
| Buyers | Anyone who ever paid (or was refunded) is never messaged, also when that number was only used at Razorpay. Checked again just before each send. |
| Qualifies for both | Checkout only. No checkout message within 24 hours of a lead message; by then the checkout is too old, so it never gets one. |
| Quiet hours | No sends from 9 pm to 9 am IST. People from that time are not messaged later. |
| Link | The person's own saved preview, with the Pay button |
| Consent | Only people who submitted a form carrying the WhatsApp line (`winback.CONSENT_VERSIONS`) |
| Schedule | Timer inside the app; the database stops double sends across servers |

## Pages covered

| Product | Pages | Checkout | Lead |
|---|---|---|---|
| Marriage | `/en|hi/marriage` | yes | no: phone is only saved when Pay is tapped |
| Marriage | `/en|hi/marriage-v2`, `/en|hi/marriage-v3` | yes | yes |
| Career Intelligence | `/en|hi/career-intelligence`, `/en/career-intelligence-v2`, `/en|hi/career-intelligence-v3`, `/en|hi/career-intelligence-v4` | yes | yes |
| Life Blueprint | `/en|hi/life-blueprint` | yes | yes |
| Life Blueprint | `/en|hi/life-blueprint-v2` (link opens the order summary, there is no preview) | yes | yes |
| Annual Report | `/en/annual-report` | yes | yes |
| Numerology | `/en/numerology` (opens `/en/numerology/preview/<id>`) | yes | yes |
| Compatibility, Business Growth | `/en|hi/...` | yes | yes |
| IQ Test | `/en/iq-test` | yes | yes |

`winback.LINKS` is the list in code. Not covered: marriage-v4, career-growth, diwali, vastu-career,
relationship-harmony.

## Where the data comes from

- Checkout started = a `payments` row with status `created`, written by `/api/order` and `/api/mulank/order`.
  The browser's `events.begin_checkout` row has no report id, so it is not used.
- Lead = a `reports` row with status `preview` that has a user (phone) attached.
- The number messaged is the report owner's (typed in the form or popup), never Razorpay's contact.

## Template values

| | `checkout` | `lead_dropoff` |
|---|---|---|
| {{1}} | first name, or "there" when it is missing, not a plain name (a link, digits), or a Compatibility report (two people) | same |
| {{2}} | product name, for example "Life Blueprint" | same |
| {{3}} | button: text after `https://axtroshastra.com/` | same |

Checked against the live `checkout` and `lead_dropoff` templates and their campaigns' sample requests (`Checkout_dropoffs`, `lead_dropoff`, 2026-12-18): 3 variables, sent as `templateParams` [name, product, link path] with `buttons` left empty. The bare-domain link was checked and loads.

## Settings

| Variable | Effect |
|---|---|
| `AISENSY_API_KEY` | Already used for paid report delivery |
| `WINBACK_ENABLED` | `1` starts the timer. Anything else = no customer is messaged; the test send still works |
| `AISENSY_CHECKOUT_CAMPAIGN` | Campaign name (live: `Checkout_dropoffs`, case matters). Empty = checkout messages off |
| `AISENSY_LEAD_CAMPAIGN` | Campaign name (live: `lead_dropoff`). Empty = lead messages off |
| `WINBACK_BLOCKLIST` | Optional comma-separated numbers never to message |

## Failures

`message_log` holds one row per person per message: `claimed`, `sent`, `skipped` or `failed`.
- A clear rejection is retried, at least 10 minutes later, only while the event is still in the current 15-minute slot; in practice it is not retried.
- A timeout or a 5xx server error is not retried: the message may have gone out.
- Opted-out numbers are not retried.
- An account problem (bad key, no credits, campaign not live, wrong parameters) or an AiSensy outage stops that run
  after one person. Credits, key and connection problems do not use up a person's tries.
- A row stuck on `claimed` means the app stopped mid-send. It is never resent.

## Admin routes (STATS_KEY)

- `GET /api/admin/followups` is the dry run: who would be messaged now, numbers masked, plus recent failures. Sends nothing.
- `POST /api/admin/followups/test` sends one real message, only to a number on the dashboard Team list.
