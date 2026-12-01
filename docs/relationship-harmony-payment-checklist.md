# Relationship Harmony Vastu Report: payment checklist for the owner

Written 29 Nov 2026 from the code on branch `feature/relationship-harmony-vastu`. Plain language. "Verified" means I read it in the code. "UNVERIFIED" means I could not check it from here (no Razorpay, Twilio or database access). No secret values are in this file. Names only.

Product facts (verified): price Rs 299 = 29900 paise, currency INR, set on the server (`RELATIONSHIP_HARMONY_PRICE_PAISE` in `api.py`). The browser sends no amount.

## 1. Razorpay dashboard checklist
Do this in TEST mode first, then again in LIVE mode. Test and live have separate keys and separate webhooks.

- [ ] Keys: generate a Key ID and Key Secret for the mode you are in. Test keys start `rzp_test_`, live keys start `rzp_live_`.
- [ ] Payment capture: set to AUTOMATIC. The code never calls "capture" itself. If capture is manual, `payment.captured` never fires and nobody gets a report. (The `api.py` header says the same.)
- [ ] Webhook: Settings, Webhooks, add `https://www.axtroshastra.com/api/webhook`.
- [ ] Webhook event: tick `payment.captured`. The code ignores every other event (verified).
- [ ] Webhook secret: type a secret you choose, then put the same value in the server variable `RAZORPAY_WEBHOOK_SECRET`. If the two differ, every webhook is rejected with "bad signature". If the variable is empty, the webhook returns 503 (verified).
- [ ] Test vs live: the keys on the server decide the mode. Test keys cannot take real money. Live keys do.
- [ ] Check the dashboard shows the webhook as "Enabled" after saving. UNVERIFIED from here.

## 2. Environment variable names on the server
Set with `eb setenv` (CLAUDE.md section 19). Never put values in files or chat.

Needed for payment:
- `RAZORPAY_KEY_ID`
- `RAZORPAY_KEY_SECRET`
- `RAZORPAY_WEBHOOK_SECRET`
- `PUBLIC_BASE_URL` (the site address with no trailing slash; WhatsApp links and the PDF link are built from it, and WhatsApp sending is skipped if it is empty)
- `STATS_KEY` (the admin key used for `/api/refund`; the refund route is refused if it is empty)

Needed for WhatsApp: `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_FROM`, `TWILIO_CONTENT_SID`, `TWILIO_CONTENT_SID_TEXT`.

`DEMO_MODE` must be UNSET in production. The code also forces it off when it sees a live key, a public URL or Elastic Beanstalk, but do not rely on that. Never set it to 1 on the live server.

Optional: `RECONCILE_INTERVAL_SEC` (default 300 seconds, the recovery loop).

## 3. WhatsApp templates (what each one receives)
WhatsApp goes to the number typed on the form, never to Razorpay's contact number (verified in `_deliver_paid_report`). If no form number was saved, WhatsApp is skipped.

The code picks one of two templates in `send_whatsapp_report` (verified):

- `TWILIO_CONTENT_SID` is the MEDIA template (PDF attached). It is used only when the PDF is cached AND the public PDF address answers. It receives three variables: `{{1}}` the customer's name, `{{2}}` the login address (`PUBLIC_BASE_URL/login`), `{{3}}` the report id only. The template's media address must be `https://www.axtroshastra.com/report/{{3}}.pdf` (the `.pdf` at the end is required).
- `TWILIO_CONTENT_SID_TEXT` is the TEXT template (report link). It is used whenever the PDF is not ready or not fetchable. It receives two variables: `{{1}}` the customer's name, `{{2}}` the report link (`PUBLIC_BASE_URL/report/<id>`).

Important for this product: the report renderer does not exist yet (`api.py` raises "not built yet" for `relationship_harmony`). Until it is built, there is no PDF and no real report page, so a paid customer would not receive a usable report. See section 6.

The template wording (is it approved by Meta, does it mention "Relationship Harmony"?) is UNVERIFIED. The same two templates are shared by every product, so the wording must not name another product. Check this before sale.

## 4. A real test payment, step by step
Do this only after the sale gate is opened on a test or staging copy, or on live with the gate opened by you. Use test mode first.

Smallest safe test: the real price is Rs 299, and the server will not take any other amount for this product. So the smallest real test is one Rs 299 purchase, refunded afterwards.

1. Confirm the server has TEST keys. In the Razorpay test dashboard use a test card or UPI test ID from Razorpay's own test list. Complete one purchase on the site page.
2. Watch the page. After paying it shows "Confirming your payment" and then moves to `/report/<id>`.
3. Check the database (read-only queries):
   - `SELECT id, status FROM reports WHERE id='<report id>'` should show `status = paid`.
   - `SELECT razorpay_order_id, razorpay_payment_id, amount_paise, currency, status FROM payments WHERE report_id='<report id>'` should show exactly ONE row: `razorpay_payment_id` starting `pay_`, `amount_paise = 29900`, `currency = INR`, `status = captured`. (A real customer is counted only by a genuine `pay_*` id, CLAUDE.md section 13.)
   - `SELECT event_name, value_paise, currency FROM events WHERE report_id='<report id>' AND event_name='purchase'` should show exactly ONE row with 29900 and INR. The `events` row comes from the browser, so it appears only if the page was left open until the redirect and no ad blocker stopped it. UNVERIFIED on the live site; `tests/test_rhv_funnel_events.py` checks it in a test browser.
4. Check WhatsApp arrived on the number you typed on the form (not the number used at checkout). UNVERIFIED.
5. Click the unlock button several times quickly before paying once. Only one order should be created. In the `payments` table you should see one row per report for the first two hours (this is the new reuse rule, section 7).
6. Repeat the whole thing once in LIVE mode with one real Rs 299 payment before any ads. Then refund it (below).

Refund (verified in `extensions.py` and `payments.py`):
- Call `POST /api/refund?key=<STATS_KEY value>&payment_id=<the pay_ id>`. Add `&amount_paise=<number>` only for a part refund. Without it, the full amount is refunded.
- A wrong or missing key gives 403 `forbidden`. A missing `payment_id` gives 422.
- A good answer is the Razorpay refund object, for example `{"id": "rfnd_...", "amount": 29900, "status": "processed"}` (the status can be `pending` for a short time; the exact field list is Razorpay's, UNVERIFIED).
- If Razorpay refuses, you get a 502 with `{"error": "..."}`.
- The code writes a row in the `refunds` table (amount and status) linked to the payment. It does NOT change `payments.status` to `refunded`, and it does NOT turn the report back to unpaid. The customer keeps access to the report after a refund. Take this into account when you count revenue. (Verified by reading `payments.refund`; I did not find any other code that sets `refunded`.)

## 5. The sale switch (the sale is OPEN)
**Owner decision, 29 Nov 2026: the report is on sale.** `READY_FOR_SALE` in `relationship_harmony_vastu.py` is now True by default, so `/api/order` takes orders for this product. The Vastu rules and wording are still the working defaults listed in section 11 of the spec; the owner accepted that when opening the sale.

**To close the sale instantly, with no code change:** set the server environment variable `RHV_SALE_CLOSED=1` and restart the app (`eb setenv RHV_SALE_CLOSED=1`). `/api/order` then answers 409 `not_available` before any order is made, a free pass cannot bypass it, and the page says "The complete report is not on sale yet." Remove the variable (and restart) to reopen. Existing paid reports keep working either way.

**Before the first real customer (playbook section 12, what is still open):**
1. Razorpay dashboard and server settings from sections 1 and 2 of this file (live keys, webhook on `payment.captured`, auto-capture ON, `DEMO_MODE` unset).
2. One small real purchase, then refund it (section 4). Confirm: a genuine `pay_*` id in `payments`, `reports.status` paid, one `purchase` row in `events` (29900 paise INR), the PDF and WhatsApp arrive, and the report opens at the private link.
3. Privacy Policy and Terms: the form now collects a PARTNER's name and date of birth. The playbook says to update privacy, terms and consent for any new personal field. The text is the owner's to approve; it has not been changed.
4. Known shared issue: `/api/refund` records a refund but does not mark the payment refunded or lock the report again (section 4).
5. Open owner decision: the private report link is sent to Meta, GA4 and other ad platforms as the event id (Numerology hashes it instead).

Tests may close or open the switch only by monkeypatching `READY_FOR_SALE`. Never edit the constant to make a test pass.
