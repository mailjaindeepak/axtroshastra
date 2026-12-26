"""Relationship Harmony Vastu Report: the Rs 499 payment path, with a SIMULATED Razorpay (no network, no keys).

Modelled on tests/test_vastu_payment.py. Spec: docs/relationship-harmony-vastu-spec.md sections 1, 4 and 9. The shared /api/verify and
/api/webhook routes trust notes.report_id, so for this product (as for Vastu Career) a payment unlocks a report only if it is captured,
exactly 49900 paise in INR, and belongs to an order WE created for that report (`_paid_product_problem`).

The sale gate (relationship_harmony_vastu.READY_FOR_SALE) is False in the module: there is no renderer yet. Every test that needs an order
opens the gate by monkeypatching the module constant (the module itself is never edited). The report renderer does not exist either, so
the background delivery tasks (PDF, narrative, WhatsApp) are stubbed; "paid" is read from the database, not from /report/{id}.

This proves the SERVER side only. It does NOT prove Razorpay itself is configured.

Phone numbers for this file: 9000200001 to 9000299999 (iterator PHONES). Unique across the whole suite (CLAUDE.md section 12).
"""
import hashlib
import hmac
import itertools
import json
import os

import pytest

import api
import db_v2
import relationship_harmony_vastu as rhv
import reports_v2

PHONES = iter(f"90002{n:05d}" for n in range(1, 100000))
SECRET = "test-key-secret"
_ORDER_SEQ = itertools.count(1)               # Razorpay order ids are unique; so are the stub's, across the whole test session
_PAY_SEQ = itertools.count(1)


def _pid():
    return f"pay_rhv_{next(_PAY_SEQ):05d}"


class _Orders:
    def __init__(self):
        self.calls = []

    def create(self, payload):
        self.calls.append(payload)
        return {"id": f"order_rhv_stub_{next(_ORDER_SEQ):06d}", "amount": payload["amount"]}


class _Payments:
    def __init__(self):
        self.entity = None            # what payment.fetch returns; an Exception instance is raised

    def fetch(self, pid):
        if isinstance(self.entity, Exception):
            raise self.entity
        return dict(self.entity)


class _Rzp:
    def __init__(self):
        self.order = _Orders()
        self.payment = _Payments()


@pytest.fixture
def rzp(monkeypatch):
    stub = _Rzp()
    monkeypatch.setattr(api, "rzp_client", lambda: stub)
    monkeypatch.setattr(api, "RZP_SECRET", SECRET)
    return stub


@pytest.fixture
def sale(monkeypatch):
    """Open the sale gate for this test only, and stub the delivery side (the 16-card renderer does not exist yet, so a real PDF
    render would raise NotImplementedError). Returns the recorders so a test can count deliveries and server-side Purchase events."""
    monkeypatch.setattr(rhv, "READY_FOR_SALE", True)
    rec = {"pdf": [], "whatsapp": [], "purchase": []}
    monkeypatch.setattr(api, "_pregenerate_pdf_task", lambda rid: rec["pdf"].append(rid))
    monkeypatch.setattr(api, "_generate_narrative_task", lambda rid: None)
    monkeypatch.setattr(api, "send_whatsapp_report", lambda *a, **k: rec["whatsapp"].append(a))
    monkeypatch.setattr(api.tracking, "track_purchase", lambda *a, **k: rec["purchase"].append(a))
    return rec


# ---------------------------------------------------------------- helpers
def _create(client, **kw):
    body = {"name": "Pay Tester", "partner_name": "Pay Partner", "dob": "1994-03-14", "partner_dob": "1996-08-27",
            "bed_direction": "W", "bed_flexibility": "a_little", "phone": next(PHONES)}
    body.update(kw)
    r = client.post("/api/relationship-harmony", json=body)
    assert r.status_code == 200, r.text
    return r.json()["report_id"], "+91" + body["phone"]


def _create_vastu(client):
    body = {"name": "Pay Tester", "dob": "2003-03-14", "segment": "student", "desk_direction": "W", "desk_flexibility": "a_little",
            "door_direction": "N", "phone": next(PHONES)}
    r = client.post("/api/vastu-career", json=body)
    assert r.status_code == 200, r.text
    return r.json()["report_id"], "+91" + body["phone"]


def _order(client, rid, phone):
    r = client.post("/api/order", json={"report_id": rid, "phone": phone})
    assert r.status_code == 200, r.text
    return r.json()["razorpay_order_id"]


def _payments(rid):
    conn = db_v2.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT amount_paise, currency, status, razorpay_order_id, razorpay_payment_id, method FROM payments "
                        "WHERE report_id=%s", (rid,))
            return cur.fetchall()
    finally:
        conn.close()


def _paid(rid):
    conn = db_v2.get_conn()
    try:
        return reports_v2.read_report(conn, rid)["paid"]
    finally:
        conn.close()


def _pass_used(token):
    conn = db_v2.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT used FROM passes WHERE token=%s", (token,))
            return bool(cur.fetchone()[0])
    finally:
        conn.close()


def _make_pass(client):
    return client.get("/api/make_pass?key=test-stats-key&n=1").json()["passes"][0]


def _hook(client, rid, payment_id, order_id, *, amount=49900, currency="INR", status="captured", secret=None, event="payment.captured",
          signed=True, contact="+919000200000"):
    ent = {"id": payment_id, "order_id": order_id, "amount": amount, "currency": currency, "status": status, "method": "upi",
           "contact": contact, "email": "buyer@example.com", "notes": {"report_id": rid}}
    body = json.dumps({"event": event, "payload": {"payment": {"entity": ent}}}).encode()
    headers = {}
    if signed:
        key = (secret or os.environ["RAZORPAY_WEBHOOK_SECRET"]).encode()
        headers["X-Razorpay-Signature"] = hmac.new(key, body, hashlib.sha256).hexdigest()
    return client.post("/api/webhook", content=body, headers=headers)


def _verify(client, order_id, payment_id, *, secret=SECRET, extra=None):
    sig = hmac.new(secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()
    body = {"razorpay_order_id": order_id, "razorpay_payment_id": payment_id, "razorpay_signature": sig}
    body.update(extra or {})
    return client.post("/api/verify", json=body)


def _ok_entity(**kw):
    e = {"status": "captured", "amount": 49900, "currency": "INR", "contact": "+919000200001", "email": "buyer@example.com",
         "method": "card"}
    e.update(kw)
    return e


# ---------------------------------------------------------------- the price constant and the gate
def test_the_server_price_is_499_rupees_by_product():
    assert api.RELATIONSHIP_HARMONY_PRICE_PAISE == 49900
    assert api._order_amount_paise({"product": "relationship_harmony"}) == 49900
    assert api._order_amount_paise({"product": "relationship_harmony", "payload": {"meta": {"variant": "/en/marriage-v4"}}}) == 49900
    assert api._PAYMENT_GUARDED_PRICES["relationship_harmony"] == 49900
    assert api._PAYMENT_GUARDED_PRICES["vastu_career"] == 49900                          # Vastu Career: the same price since 26 Dec 2026
    assert api.PRODUCT_LABEL["relationship_harmony"] == "Relationship Harmony Vastu Report"


def test_while_the_gate_is_closed_nothing_reaches_razorpay(client, rzp, monkeypatch):
    monkeypatch.setattr(rhv, "READY_FOR_SALE", False)
    rid, phone = _create(client)
    r = client.post("/api/order", json={"report_id": rid, "phone": phone})
    assert r.status_code == 409 and r.json()["detail"] == "not_available"
    assert rzp.order.calls == [] and not _payments(rid) and not _paid(rid)


# ---------------------------------------------------------------- the order (gate open)
def test_the_server_asks_razorpay_for_exactly_299_rupees(client, rzp, sale):
    rid, phone = _create(client)
    r = client.post("/api/order", json={"report_id": rid, "phone": phone})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["amount"] == 49900 and d["currency"] == "INR" and d["razorpay_order_id"].startswith("order_rhv_stub_")
    (call,) = rzp.order.calls
    assert call["amount"] == 49900 and call["currency"] == "INR" and call["receipt"] == rid and call["notes"] == {"report_id": rid}
    rows = _payments(rid)
    assert len(rows) == 1 and rows[0][0] == 49900 and rows[0][2] == "created"            # the actual amount is stored when the order is made


@pytest.mark.parametrize("direction,flex", [("N", "cannot"), ("S", "can_move"), ("not_sure", "a_little")])
def test_the_price_does_not_depend_on_the_answers(client, rzp, sale, direction, flex):
    rid, phone = _create(client, bed_direction=direction, bed_flexibility=flex)
    assert client.post("/api/order", json={"report_id": rid, "phone": phone}).json()["amount"] == 49900


def test_the_browser_cannot_change_the_price(client, rzp, sale):
    rid, phone = _create(client)
    r = client.post("/api/order", json={"report_id": rid, "phone": phone, "amount": 1, "amount_paise": 1, "price": 1, "currency": "USD"})
    assert r.status_code == 200 and r.json()["amount"] == 49900
    assert rzp.order.calls[0]["amount"] == 49900 and rzp.order.calls[0]["currency"] == "INR"


def test_an_order_for_a_report_that_does_not_exist_is_refused(client, rzp, sale):
    r = client.post("/api/order", json={"report_id": "doesnotexist1234", "phone": "+919000200099"})
    assert r.status_code == 404 and rzp.order.calls == []


# ---------------------------------------------------------------- webhook (the main path)
def test_a_correct_signed_captured_webhook_unlocks_the_report_and_records_299(client, rzp, sale):
    rid, phone = _create(client)
    oid = _order(client, rid, phone)
    assert not _paid(rid)                                                                # nothing is unlocked before payment
    pid = _pid()
    assert _hook(client, rid, pid, oid, contact=phone).status_code == 200
    assert _paid(rid)
    rows = _payments(rid)
    assert len(rows) == 1 and rows[0][0] == 49900 and rows[0][1] == "INR" and rows[0][2] == "captured" and rows[0][4] == pid
    assert sale["pdf"] == [rid]                                                          # delivered once, to the popup number only


@pytest.mark.parametrize("what,kw", [
    ("wrong amount", dict(amount=100)), ("amount of zero", dict(amount=0)), ("higher amount", dict(amount=59900)),
    ("one paisa short", dict(amount=49899)), ("the old Rs 99 price", dict(amount=9900)),
    ("wrong currency", dict(currency="USD")), ("not captured", dict(status="authorized")), ("created only", dict(status="created")),
    ("refunded", dict(status="refunded")), ("failed", dict(status="failed")), ("no status", dict(status=None)),
])
def test_a_webhook_that_does_not_match_unlocks_nothing(client, rzp, sale, what, kw):
    rid, phone = _create(client)
    oid = _order(client, rid, phone)
    assert _hook(client, rid, _pid(), oid, **kw).status_code == 200                      # 200 so Razorpay does not retry forever
    assert not _paid(rid), what
    assert [r[2] for r in _payments(rid)] == ["created"] and sale["pdf"] == []


def test_a_payment_on_someone_elses_order_cannot_unlock_this_report(client, rzp, sale):
    rid, phone = _create(client)
    _order(client, rid, phone)
    other_rid, other_phone = _create(client)
    other_oid = _order(client, other_rid, other_phone)
    assert _hook(client, rid, _pid(), other_oid).status_code == 200                      # right amount, but an order that is not this report's
    assert not _paid(rid)
    assert _hook(client, rid, _pid(), "order_not_in_our_database").status_code == 200
    assert not _paid(rid)


def test_a_webhook_with_no_order_id_unlocks_nothing(client, rzp, sale):
    rid, phone = _create(client)
    _order(client, rid, phone)
    assert _hook(client, rid, _pid(), None).status_code == 200 and not _paid(rid)


def test_a_repeated_webhook_is_idempotent(client, rzp, sale):
    rid, phone = _create(client)
    oid = _order(client, rid, phone)
    pid = _pid()
    for _ in range(3):
        assert _hook(client, rid, pid, oid, contact=phone).status_code == 200
    assert len(_payments(rid)) == 1 and _paid(rid)
    assert sale["pdf"] == [rid]                                                          # delivered exactly once, not three times


def test_a_forged_webhook_is_refused_and_unlocks_nothing(client, rzp, sale):
    rid, phone = _create(client)
    oid = _order(client, rid, phone)
    assert _hook(client, rid, _pid(), oid, secret="not-the-secret").status_code == 400
    assert _hook(client, rid, _pid(), oid, signed=False).status_code == 400
    assert not _paid(rid)


def test_other_webhook_events_do_not_unlock(client, rzp, sale):
    rid, phone = _create(client)
    oid = _order(client, rid, phone)
    assert _hook(client, rid, _pid(), oid, event="payment.failed").status_code == 200
    assert not _paid(rid)


def test_an_already_paid_report_is_not_charged_again(client, rzp, sale):
    rid, phone = _create(client)
    oid = _order(client, rid, phone)
    _hook(client, rid, _pid(), oid, contact=phone)
    again = client.post("/api/order", json={"report_id": rid, "phone": phone})
    assert again.json() == {"already_paid": True} and len(rzp.order.calls) == 1


# ---------------------------------------------------------------- /api/verify (the browser fallback)
def test_verify_unlocks_a_correct_captured_payment(client, rzp, sale):
    rid, phone = _create(client)
    oid = _order(client, rid, phone)
    rzp.payment.entity = _ok_entity()
    r = _verify(client, oid, _pid())
    assert r.status_code == 200 and r.json() == {"ok": True, "report_id": rid}
    assert _paid(rid) and _payments(rid)[0][0] == 49900 and _payments(rid)[0][2] == "captured"


def test_verify_never_guesses_when_razorpay_cannot_be_reached(client, rzp, sale):
    rid, phone = _create(client)
    oid = _order(client, rid, phone)
    rzp.payment.entity = RuntimeError("razorpay unreachable")
    assert _verify(client, oid, _pid()).status_code == 502
    assert not _paid(rid) and [r[2] for r in _payments(rid)] == ["created"]


@pytest.mark.parametrize("what,kw,code", [
    ("authorized only", dict(status="authorized"), 200), ("created only", dict(status="created"), 200),
    ("refunded", dict(status="refunded"), 409), ("failed", dict(status="failed"), 409),
    ("wrong amount", dict(amount=100), 409), ("higher amount", dict(amount=59900), 409), ("the old Rs 99 price", dict(amount=9900), 409), ("wrong currency", dict(currency="USD"), 409),
])
def test_verify_refuses_a_payment_that_does_not_match(client, rzp, sale, what, kw, code):
    rid, phone = _create(client)
    oid = _order(client, rid, phone)
    rzp.payment.entity = _ok_entity(**kw)
    r = _verify(client, oid, _pid())
    assert r.status_code == code, (what, r.status_code)
    if code == 200:
        assert r.json() == {"ok": False, "status": "pending"}                            # not captured yet: the webhook or a retry settles it
    assert not _paid(rid)


def test_verify_ignores_an_amount_sent_by_the_browser(client, rzp, sale):
    rid, phone = _create(client)
    oid = _order(client, rid, phone)
    rzp.payment.entity = _ok_entity(amount=100)                                          # what Razorpay really captured
    r = _verify(client, oid, _pid(), extra={"amount": 49900, "amount_paise": 49900, "currency": "INR", "status": "captured"})
    assert r.status_code == 409 and not _paid(rid)


def test_verify_refuses_a_bad_signature_and_an_unknown_order(client, rzp, sale):
    rid, phone = _create(client)
    oid = _order(client, rid, phone)
    rzp.payment.entity = _ok_entity()
    assert _verify(client, oid, _pid(), secret="wrong-secret").status_code == 400
    assert _verify(client, "order_nobody_knows", _pid()).status_code == 404
    assert not _paid(rid)


def test_the_webhook_then_verify_race_delivers_once(client, rzp, sale):
    rid, phone = _create(client)
    oid = _order(client, rid, phone)
    rzp.payment.entity = _ok_entity()
    pid = _pid()
    _hook(client, rid, pid, oid, contact=phone)
    assert _verify(client, oid, pid).status_code == 200
    assert len(_payments(rid)) == 1 and _paid(rid) and sale["pdf"] == [rid]


# ---------------------------------------------------------------- free passes
def test_a_free_pass_unlocks_without_counting_as_a_sale(client, rzp, sale):
    rid, phone = _create(client)
    tok = _make_pass(client)
    r = client.post("/api/order", json={"report_id": rid, "phone": phone, "pass": tok})
    assert r.status_code == 200 and r.json() == {"free": True}
    assert _paid(rid) and _pass_used(tok)
    assert rzp.order.calls == []                                                         # Razorpay is never asked for money
    (row,) = _payments(rid)
    assert row[0] == 0 and row[2] == "captured" and row[5] == "free_pass" and row[4] is None   # Rs 0, no pay_ id: dashboard is_test, not revenue


def test_a_free_pass_unlock_sends_no_server_side_purchase_event(client, rzp, sale):
    # tracking.track_purchase says: "Do NOT call for free-pass unlocks (no real revenue; the browser skips them too)."
    rid, phone = _create(client)
    assert client.post("/api/order", json={"report_id": rid, "phone": phone, "pass": _make_pass(client)}).json() == {"free": True}
    assert sale["purchase"] == [], "a free-pass unlock fired the server-side Purchase (Meta CAPI / GA4) as if it were a Rs 499 sale"


def test_a_real_payment_does_send_the_server_side_purchase_for_299(client, rzp, sale):
    rid, phone = _create(client)
    oid = _order(client, rid, phone)
    _hook(client, rid, _pid(), oid, contact=phone)
    assert len(sale["purchase"]) == 1 and sale["purchase"][0][0] == rid and sale["purchase"][0][1] == 299.0


def test_a_free_pass_cannot_bypass_the_closed_gate_and_is_not_used_up(client, rzp, sale, monkeypatch):
    rid, phone = _create(client)
    tok = _make_pass(client)
    monkeypatch.setattr(rhv, "READY_FOR_SALE", False)
    r = client.post("/api/order", json={"report_id": rid, "phone": phone, "pass": tok})
    assert r.status_code == 409 and r.json()["detail"] == "not_available"
    assert not _paid(rid) and not _payments(rid)
    assert not _pass_used(tok)                                                           # still valid for when the sale opens
    monkeypatch.setattr(rhv, "READY_FOR_SALE", True)
    assert client.post("/api/order", json={"report_id": rid, "phone": phone, "pass": tok}).json() == {"free": True}
    assert _paid(rid) and _pass_used(tok)


def test_an_invalid_pass_unlocks_nothing_and_does_not_fall_through_to_a_free_report(client, rzp, sale):
    rid, phone = _create(client)
    r = client.post("/api/order", json={"report_id": rid, "phone": phone, "pass": "not-a-real-pass"})
    assert r.status_code == 200 and r.json() == {"error": "invalid_pass"}
    assert not _paid(rid) and rzp.order.calls == []


# ---------------------------------------------------------------- Vastu Career is unaffected
def test_vastu_career_still_settles_a_captured_499_payment(client, rzp):
    rid, phone = _create_vastu(client)
    oid = _order(client, rid, phone)                                                     # the Vastu gate (segment) is its own, untouched
    assert rzp.order.calls[0]["amount"] == 49900
    assert _hook(client, rid, _pid(), oid, contact=phone, amount=49900).status_code == 200
    assert _paid(rid) and _payments(rid)[0][0] == 49900 and _payments(rid)[0][2] == "captured"


@pytest.mark.parametrize("kw", [dict(amount=100), dict(amount=59900), dict(amount=9900), dict(currency="USD"), dict(status="authorized")])
def test_vastu_career_still_refuses_a_payment_that_does_not_match(client, rzp, kw):
    rid, phone = _create_vastu(client)
    oid = _order(client, rid, phone)
    assert _hook(client, rid, _pid(), oid, **{"amount": 49900, **kw}).status_code == 200
    assert not _paid(rid) and [r[2] for r in _payments(rid)] == ["created"]


def test_vastu_career_verify_still_refuses_the_wrong_amount_and_accepts_the_right_one(client, rzp):
    rid, phone = _create_vastu(client)
    oid = _order(client, rid, phone)
    rzp.payment.entity = _ok_entity(amount=100)
    assert _verify(client, oid, _pid()).status_code == 409 and not _paid(rid)
    rzp.payment.entity = _ok_entity(amount=9900)                                         # the old Rs 99 price no longer settles a new order
    assert _verify(client, oid, _pid()).status_code == 409 and not _paid(rid)
    rzp.payment.entity = _ok_entity(amount=49900)
    assert _verify(client, oid, _pid()).status_code == 200 and _paid(rid)


def test_each_product_uses_its_own_report_and_orders_cannot_cross(client, rzp, sale):
    rh_rid, rh_phone = _create(client)
    rh_oid = _order(client, rh_rid, rh_phone)
    v_rid, v_phone = _create_vastu(client)
    v_oid = _order(client, v_rid, v_phone)
    # a capture at the right price for its own product (49900 for both) that names one product's report but carries the OTHER
    # product's order unlocks neither
    assert _hook(client, rh_rid, _pid(), v_oid, amount=49900).status_code == 200
    assert _hook(client, v_rid, _pid(), rh_oid, amount=49900).status_code == 200
    assert not _paid(rh_rid) and not _paid(v_rid)
    # and each settles only through its own order
    assert _hook(client, rh_rid, _pid(), rh_oid, contact=rh_phone, amount=49900).status_code == 200
    assert _paid(rh_rid) and not _paid(v_rid)
    assert _hook(client, v_rid, _pid(), v_oid, contact=v_phone, amount=49900).status_code == 200
    assert _paid(v_rid)
    assert len(_payments(rh_rid)) == 1 and len(_payments(v_rid)) == 1


def test_other_products_keep_the_shared_behaviour(client, rzp):
    """The stricter rules are for the guarded products only: the IQ test still settles through the shared verify path even when the
    payment fetch fails."""
    from tests.test_iq_test_api import _base_body
    ph = next(PHONES)
    rid = client.post("/api/iq-test", json=_base_body(phone=ph)).json()["report_id"]
    oid = client.post("/api/order", json={"report_id": rid, "phone": ph}).json()["razorpay_order_id"]
    rzp.payment.entity = RuntimeError("razorpay unreachable")
    assert _verify(client, oid, _pid()).status_code == 200
    assert _paid(rid)


@pytest.mark.parametrize("create,old", [(_create, 29900), (_create_vastu, 9900)])
def test_an_order_made_before_a_price_change_still_unlocks_at_its_own_amount(client, rzp, sale, monkeypatch, create, old):
    # the customer opened checkout at the old price, we deployed the new one, then they paid: the order's own amount is what counts
    product = "relationship_harmony" if create is _create else "vastu_career"
    const = "RELATIONSHIP_HARMONY_PRICE_PAISE" if create is _create else "VASTU_CAREER_PRICE_PAISE"
    rid, phone = create(client)
    with monkeypatch.context() as m:
        m.setattr(api, const, old)
        oid = _order(client, rid, phone)
    assert _payments(rid)[0][0] == old and api._order_amount_paise({"product": product}) == 49900
    assert _hook(client, rid, _pid(), oid, contact=phone, amount=49900).status_code == 200
    assert not _paid(rid)                                                                # not the amount of this order
    assert _hook(client, rid, _pid(), oid, contact=phone, amount=old).status_code == 200
    assert _paid(rid) and _payments(rid)[0][0] == old and _payments(rid)[0][2] == "captured"
