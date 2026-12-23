"""USD payments for the /us/ pages on the international Razorpay account (markets.py, docs/usd-pages-plan.md).

Drives the real routes end to end: /api/kundli (market tag) -> /api/order (USD order on the international
account) -> /api/webhook/intl or /api/verify or the reconcile backstop -> report paid -> delivery. Also the
refusals: a /us/ report is never settled by the India account, the international account never settles an India
report, and a USD payment must be exactly the USD price.

Phone numbers here (+1 415 555 01xx) are unique across the suite (CLAUDE.md §12).
"""
import hashlib
import hmac
import json

import pytest

import api
import db_v2
import markets
import payments
import whatsapp_sender

INTL_KEY, INTL_SECRET, INTL_WH = "rzp_test_intl_key", "intl-key-secret", "intl-webhook-secret"
US_BIRTH = {"name": "Alex Morgan", "dob": "1992-06-14", "tob": "08:30", "time_quality": "T0",
            "place": "New York, United States", "lat": 40.7128, "lon": -74.006, "tz": "America/New_York",
            "gender": "female", "product": "blueprint", "variant": "/us/life-blueprint",
            "email": "alex@example.com"}


class _Orders:
    def __init__(self, log):
        self.log = log

    def create(self, payload):
        self.log.append(payload)
        return {"id": "order_" + payload["receipt"], "amount": payload["amount"], "currency": payload["currency"]}

    def payments(self, order_id):
        return {"items": self.log_payments.get(order_id, [])}


class _Payments:
    def __init__(self, ents):
        self.ents = ents

    def fetch(self, pid):
        return self.ents[pid]


class _Client:
    """A stub Razorpay client that records every order it is asked to create."""
    def __init__(self):
        self.created = []
        self.order = _Orders(self.created)
        self.order.log_payments = {}
        self.payment = _Payments({})


@pytest.fixture
def intl(monkeypatch):
    """International account configured with stub clients; returns (intl_client, india_client)."""
    ic, nc = _Client(), _Client()
    monkeypatch.setattr(api, "RZP_INTL_KEY", INTL_KEY)
    monkeypatch.setattr(api, "RZP_INTL_SECRET", INTL_SECRET)
    monkeypatch.setattr(api, "RZP_INTL_WEBHOOK_SECRET", INTL_WH)
    monkeypatch.setattr(api, "rzp_intl_client", lambda: ic)
    monkeypatch.setattr(api, "rzp_client", lambda: nc)
    monkeypatch.setattr(api, "RZP_SECRET", "india-key-secret")
    monkeypatch.setattr(payments, "_rzp_intl", lambda: ic)
    monkeypatch.setattr(payments, "_rzp", lambda: nc)
    return ic, nc


def _us_report(client, phone):
    r = client.post("/api/kundli", json={**US_BIRTH, "phone": phone})
    assert r.status_code == 200, r.text
    return r.json()["report_id"]


def _order(client, rid):
    r = client.post("/api/order", json={"report_id": rid})
    assert r.status_code == 200, r.text
    return r.json()


def _status(rid):
    conn = db_v2.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT status FROM reports WHERE id=%s", (rid,))
            return cur.fetchone()[0]
    finally:
        conn.close()


def _payment_row(rid):
    conn = db_v2.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT amount_paise, currency, status, razorpay_payment_id FROM payments "
                        "WHERE report_id=%s ORDER BY created_at DESC LIMIT 1", (rid,))
            return cur.fetchone()
    finally:
        conn.close()


def _webhook(client, path, secret, rid, pid, *, order_id, amount=999, currency="USD", status="captured"):
    ent = {"id": pid, "contact": "+14155550000", "email": "alex@example.com", "notes": {"report_id": rid},
           "order_id": order_id, "amount": amount, "currency": currency, "status": status, "method": "card"}
    body = json.dumps({"event": "payment.captured", "payload": {"payment": {"entity": ent}}}).encode()
    sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return client.post(path, content=body, headers={"X-Razorpay-Signature": sig})


# ------------------------------------------------------------------ market tag at /api/kundli
def test_us_report_is_tagged_us_and_india_report_is_not(client):
    rid = _us_report(client, "+1 4155550101")
    conn = db_v2.get_conn()
    try:
        assert markets.market_of(db_v2.get_report(conn, rid)) == markets.US
    finally:
        conn.close()
    r = client.post("/api/kundli", json={**US_BIRTH, "variant": "/en/life-blueprint", "phone": "+14155550102"})
    assert r.status_code == 200, r.text
    conn = db_v2.get_conn()
    try:
        assert markets.market_of(db_v2.get_report(conn, r.json()["report_id"])) == markets.IN
    finally:
        conn.close()


def test_us_report_from_a_typed_us_place(client):
    """No lat/lon/tz sent: the server finds "Austin, Texas" in the US list (never in India's)."""
    body = {k: v for k, v in US_BIRTH.items() if k not in ("lat", "lon", "tz")}
    r = client.post("/api/kundli", json={**body, "place": "Austin, Texas", "phone": "+1 4155550120"})
    assert r.status_code == 200, r.text
    r = client.post("/api/kundli", json={**body, "place": "Austin, Texas", "phone": "+14155550121",
                                         "variant": "/en/life-blueprint"})
    assert r.status_code == 422                             # India page: not an Indian place
    r = client.post("/api/kundli", json={**body, "place": "Pune, Maharashtra, India", "phone": "+1 4155550122"})
    assert r.status_code == 200, r.text                     # US page: Indian birth places too


def test_us_page_refuses_a_product_with_no_usd_price(client):
    r = client.post("/api/kundli", json={**US_BIRTH, "product": "marriage", "phone": "+1 4155550103"})
    assert r.status_code == 422


# ------------------------------------------------------------------ /api/order
def test_us_order_is_usd_on_the_international_account(client, intl):
    ic, nc = intl
    rid = _us_report(client, "+1 4155550104")
    o = _order(client, rid)
    assert o["currency"] == "USD" and o["amount"] == 999 and o["key_id"] == INTL_KEY
    assert ic.created and ic.created[-1]["currency"] == "USD" and ic.created[-1]["amount"] == 999
    assert not nc.created                                   # nothing on the India account
    amt, cur, status, _ = _payment_row(rid)
    assert (amt, cur, status) == (999, "USD", "created")


def test_us_order_without_international_keys_is_503(client, monkeypatch):
    monkeypatch.setattr(api, "RZP_INTL_KEY", "")
    monkeypatch.setattr(api, "RZP_INTL_SECRET", "")
    monkeypatch.setattr(api, "_rzp_intl", None)
    rid = _us_report(client, "+1 4155550105")
    assert client.post("/api/order", json={"report_id": rid}).status_code == 503


def test_india_order_is_unchanged(client, intl):
    ic, nc = intl
    r = client.post("/api/kundli", json={**US_BIRTH, "variant": "/en/life-blueprint", "phone": "+14155550106"})
    rid = r.json()["report_id"]
    o = _order(client, rid)
    assert o["currency"] == "INR" and o["amount"] == api.LIFE_BLUEPRINT_PRICE_PAISE
    assert nc.created and not ic.created


# ------------------------------------------------------------------ webhooks
def test_intl_webhook_settles_a_us_payment(client, intl):
    rid = _us_report(client, "+1 4155550107")
    oid = _order(client, rid)["razorpay_order_id"]
    r = _webhook(client, "/api/webhook/intl", INTL_WH, rid, "pay_us_ok_107", order_id=oid)
    assert r.status_code == 200
    assert _status(rid) == "paid"
    assert _payment_row(rid)[:3] == (999, "USD", "captured")


def test_intl_webhook_rejects_a_wrong_amount(client, intl):
    rid = _us_report(client, "+1 4155550108")
    oid = _order(client, rid)["razorpay_order_id"]
    _webhook(client, "/api/webhook/intl", INTL_WH, rid, "pay_us_low_108", order_id=oid, amount=100)
    assert _status(rid) != "paid"


def test_intl_webhook_rejects_inr(client, intl):
    rid = _us_report(client, "+1 4155550109")
    oid = _order(client, rid)["razorpay_order_id"]
    _webhook(client, "/api/webhook/intl", INTL_WH, rid, "pay_us_inr_109", order_id=oid, currency="INR")
    assert _status(rid) != "paid"


def test_intl_webhook_rejects_a_bad_signature(client, intl):
    rid = _us_report(client, "+1 4155550110")
    oid = _order(client, rid)["razorpay_order_id"]
    r = _webhook(client, "/api/webhook/intl", "not-the-secret", rid, "pay_us_sig_110", order_id=oid)
    assert r.status_code == 400 and _status(rid) != "paid"


def test_india_webhook_never_settles_a_us_report(client, intl):
    import os
    rid = _us_report(client, "+1 4155550111")
    oid = _order(client, rid)["razorpay_order_id"]
    _webhook(client, "/api/webhook", os.environ["RAZORPAY_WEBHOOK_SECRET"], rid, "pay_us_wrong_111", order_id=oid)
    assert _status(rid) != "paid"


def test_intl_webhook_never_settles_an_india_report(client, intl):
    r = client.post("/api/kundli", json={**US_BIRTH, "variant": "/en/life-blueprint", "phone": "+14155550112"})
    rid = r.json()["report_id"]
    oid = _order(client, rid)["razorpay_order_id"]
    _webhook(client, "/api/webhook/intl", INTL_WH, rid, "pay_in_wrong_112", order_id=oid,
             amount=api.LIFE_BLUEPRINT_PRICE_PAISE, currency="INR")
    assert _status(rid) != "paid"


def test_intl_webhook_without_secret_is_503(client, intl, monkeypatch):
    monkeypatch.setattr(api, "RZP_INTL_WEBHOOK_SECRET", "")
    r = _webhook(client, "/api/webhook/intl", INTL_WH, "anything", "pay_x", order_id="order_x")
    assert r.status_code == 503


# ------------------------------------------------------------------ /api/verify
def _verify(client, oid, pid, secret):
    sig = hmac.new(secret.encode(), f"{oid}|{pid}".encode(), hashlib.sha256).hexdigest()
    return client.post("/api/verify", json={"razorpay_order_id": oid, "razorpay_payment_id": pid,
                                            "razorpay_signature": sig})


def test_verify_settles_a_us_payment_with_the_international_secret(client, intl):
    ic, _ = intl
    rid = _us_report(client, "+1 4155550113")
    oid = _order(client, rid)["razorpay_order_id"]
    ic.payment.ents["pay_us_v_113"] = {"id": "pay_us_v_113", "status": "captured", "amount": 999,
                                       "currency": "USD", "order_id": oid, "email": "alex@example.com"}
    r = _verify(client, oid, "pay_us_v_113", INTL_SECRET)
    assert r.status_code == 200, r.text
    assert _status(rid) == "paid"
    assert _payment_row(rid)[:3] == (999, "USD", "captured")


def test_verify_rejects_a_us_order_signed_with_the_india_secret(client, intl):
    rid = _us_report(client, "+1 4155550114")
    oid = _order(client, rid)["razorpay_order_id"]
    assert _verify(client, oid, "pay_us_v_114", "india-key-secret").status_code == 400
    assert _status(rid) != "paid"


def test_verify_holds_a_us_payment_that_is_not_captured_yet(client, intl):
    ic, _ = intl
    rid = _us_report(client, "+1 4155550115")
    oid = _order(client, rid)["razorpay_order_id"]
    ic.payment.ents["pay_us_v_115"] = {"id": "pay_us_v_115", "status": "authorized", "amount": 999,
                                       "currency": "USD", "order_id": oid}
    r = _verify(client, oid, "pay_us_v_115", INTL_SECRET)
    assert r.json() == {"ok": False, "status": "pending"}
    assert _status(rid) != "paid"


# ------------------------------------------------------------------ reconcile backstop
def test_reconcile_recovers_a_us_payment_from_the_international_account(client, intl, monkeypatch):
    ic, nc = intl
    monkeypatch.setattr(api, "_deliver_paid_report", lambda *a, **k: None)
    rid = _us_report(client, "+1 4155550116")
    oid = _order(client, rid)["razorpay_order_id"]
    ic.order.log_payments[oid] = [{"id": "pay_us_rc_116", "status": "captured", "amount": 999, "currency": "USD",
                                   "contact": "+14155550116", "email": "alex@example.com"}]
    asked_india = []
    nc.order.payments = lambda order_id: asked_india.append(order_id) or {"items": []}
    api._reconcile_and_deliver(limit=500)
    assert _status(rid) == "paid"
    assert oid not in asked_india                           # a USD order is never asked about on the India account


def test_reconcile_skips_a_us_payment_with_the_wrong_amount(client, intl, monkeypatch):
    ic, _ = intl
    monkeypatch.setattr(api, "_deliver_paid_report", lambda *a, **k: None)
    rid = _us_report(client, "+1 4155550117")
    oid = _order(client, rid)["razorpay_order_id"]
    ic.order.log_payments[oid] = [{"id": "pay_us_rc_117", "status": "captured", "amount": 2999, "currency": "USD"}]   # the old $29.99, not the price now
    api._reconcile_and_deliver(limit=500)
    assert _status(rid) != "paid"


# ------------------------------------------------------------------ refund + tracking + WhatsApp
def test_refund_of_a_usd_payment_goes_to_the_international_account(client, intl):
    ic, nc = intl
    rid = _us_report(client, "+1 4155550118")
    oid = _order(client, rid)["razorpay_order_id"]
    _webhook(client, "/api/webhook/intl", INTL_WH, rid, "pay_us_rf_118", order_id=oid)
    calls = []
    ic.payment.refund = lambda pid, data: calls.append(("intl", pid)) or {"status": "processed", "amount": 999}
    nc.payment.refund = lambda pid, data: calls.append(("india", pid)) or {"status": "processed"}
    payments.refund("pay_us_rf_118")
    assert calls == [("intl", "pay_us_rf_118")]


def test_tracking_value_is_usd_for_a_us_report():
    rec = {"product": "blueprint", "payload": {"product": "blueprint", "meta": {"market": "us"}}}
    assert api._tracking_price(rec) == (9.99, "USD")
    rec_in = {"product": "blueprint", "payload": {"product": "blueprint", "meta": {"variant": "/en/life-blueprint"}}}
    assert api._tracking_price(rec_in) == (999.0, "INR")


def test_whatsapp_amount_and_template_for_usd(monkeypatch):
    assert api._wa_params("r", "Alex", "v", "p", paid=(999, "USD"))[1] == "$9.99"
    assert api._wa_params("r", "Asha", "v", "p", paid=(99900, "INR"))[1] == "999"
    monkeypatch.setattr(api, "PUBLIC_BASE_URL", "https://example.test")
    monkeypatch.setattr(api, "_paid_amount", lambda rid: (999, "USD"))
    sent = []
    monkeypatch.setattr(whatsapp_sender, "send_whatsapp", lambda to, **kw: sent.append(kw) or False)
    monkeypatch.delenv("AISENSY_CAMPAIGN_INTL", raising=False)
    assert api.send_whatsapp_report("+14155550119", "rid_us", "Alex", "blueprint") is False
    assert sent == []                                       # no USD template yet: never the ₹ one
    monkeypatch.setenv("AISENSY_CAMPAIGN_INTL", "report_message_intl")
    api.send_whatsapp_report("+14155550119", "rid_us", "Alex", "blueprint")
    assert sent and sent[-1]["campaign"] == "report_message_intl" and sent[-1]["params"][1] == "$9.99"


def test_format_amount():
    assert markets.format_amount(999, "USD") == "$9.99"
    assert markets.format_amount(5000, "usd") == "$50.00"
    assert markets.format_amount(99900, "INR") == "999"
