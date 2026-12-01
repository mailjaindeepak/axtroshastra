"""Relationship Harmony Vastu Report: payment readiness (order reuse on the server, closed-popup handling on the page).

Spec: docs/relationship-harmony-vastu-spec.md sections 4, 5 and 9. Companion to tests/test_rhv_payment.py (same simulated Razorpay: no
network, no keys). Covers: (1) /api/order for THIS product reuses the report's own unpaid order for the same amount while it is
fresh (under 2 hours), never across reports, never for another product, never once it is old; (2) the page shows a plain message and
switches the unlock buttons back on when the Razorpay popup is closed or a payment fails, blocks a double click, and keeps polling.
The page checks are source checks (regex on the checkout code); the real-browser run lives in tests/test_rhv_funnel_events.py.
This does NOT prove Razorpay itself is configured. The sale gate is opened ONLY by monkeypatching relationship_harmony_vastu.READY_FOR_SALE.

Phone numbers for this file: 9000400001 to 9000499999 (iterator PHONES). Unique across the whole suite (CLAUDE.md section 12).
"""
import hashlib
import hmac
import itertools
import json
import re
from pathlib import Path

import pytest

import api
import db_v2
import relationship_harmony_vastu as rhv

ROOT = Path(__file__).resolve().parent.parent
PAGE_FILE = ROOT / "pages" / "relationship-harmony-vastu.html"
PHONES = iter(f"90004{n:05d}" for n in range(1, 100000))
_ORDER_SEQ = itertools.count(1)
NOT_DONE = "Payment was not completed. Your free preview is still here, and you can try again."


class _Orders:
    def __init__(self):
        self.calls = []

    def create(self, payload):
        self.calls.append(payload)
        return {"id": f"order_rhvr_stub_{next(_ORDER_SEQ):06d}", "amount": payload["amount"]}


class _Rzp:
    def __init__(self):
        self.order = _Orders()


@pytest.fixture
def rzp(monkeypatch):
    stub = _Rzp()
    monkeypatch.setattr(api, "rzp_client", lambda: stub)
    return stub


@pytest.fixture
def sale(monkeypatch):
    monkeypatch.setattr(rhv, "READY_FOR_SALE", True)


def _create(client):
    body = {"name": "Ready Tester", "partner_name": "Ready Partner", "dob": "1994-03-14", "partner_dob": "1996-08-27",
            "bed_direction": "W", "bed_flexibility": "a_little", "phone": next(PHONES)}
    r = client.post("/api/relationship-harmony", json=body)
    assert r.status_code == 200, r.text
    return r.json()["report_id"], "+91" + body["phone"]


def _create_vastu(client):
    body = {"name": "Ready Tester", "dob": "2003-03-14", "segment": "student", "desk_direction": "W", "desk_flexibility": "a_little",
            "door_direction": "N", "phone": next(PHONES)}
    r = client.post("/api/vastu-career", json=body)
    assert r.status_code == 200, r.text
    return r.json()["report_id"], "+91" + body["phone"]


def _order(client, rid, phone):
    r = client.post("/api/order", json={"report_id": rid, "phone": phone})
    assert r.status_code == 200, r.text
    return r.json()


def _rows(rid):
    conn = db_v2.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT amount_paise, currency, status, razorpay_order_id FROM payments WHERE report_id=%s", (rid,))
            return list(cur.fetchall())
    finally:
        conn.close()


def _sql(sql, args):
    conn = db_v2.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, args)
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------- server: order reuse
def test_repeated_orders_for_one_report_reuse_the_same_razorpay_order(client, rzp, sale):
    rid, phone = _create(client)
    first = _order(client, rid, phone)
    second = _order(client, rid, phone)
    third = _order(client, rid, phone)
    assert first["razorpay_order_id"] == second["razorpay_order_id"] == third["razorpay_order_id"]
    assert second["amount"] == 29900 and second["currency"] == "INR" and "key_id" in second
    assert len(rzp.order.calls) == 1                                           # Razorpay was asked once
    assert _rows(rid) == [(29900, "INR", "created", first["razorpay_order_id"])]   # one payments row, with the real amount


def test_different_reports_never_share_an_order(client, rzp, sale):
    rid_a, phone_a = _create(client)
    rid_b, phone_b = _create(client)
    a = _order(client, rid_a, phone_a)
    b = _order(client, rid_b, phone_b)
    assert a["razorpay_order_id"] != b["razorpay_order_id"] and len(rzp.order.calls) == 2
    assert [r[3] for r in _rows(rid_a)] == [a["razorpay_order_id"]]
    assert [r[3] for r in _rows(rid_b)] == [b["razorpay_order_id"]]


def test_an_old_unpaid_order_is_not_reused(client, rzp, sale):
    rid, phone = _create(client)
    first = _order(client, rid, phone)
    _sql("UPDATE payments SET created_at = NOW() - INTERVAL 3 HOUR WHERE report_id=%s", (rid,))
    second = _order(client, rid, phone)
    assert second["razorpay_order_id"] != first["razorpay_order_id"] and len(rzp.order.calls) == 2


def test_an_order_stored_for_a_different_amount_is_not_reused(client, rzp, sale):
    rid, phone = _create(client)
    first = _order(client, rid, phone)
    _sql("UPDATE payments SET amount_paise=9900 WHERE report_id=%s", (rid,))
    second = _order(client, rid, phone)
    assert second["razorpay_order_id"] != first["razorpay_order_id"] and second["amount"] == 29900


def test_a_reused_order_settles_once_and_a_paid_report_is_not_ordered_again(client, rzp, sale, monkeypatch):
    secret = "test-webhook-secret"
    monkeypatch.setattr(api, "RZP_WEBHOOK_SECRET", secret)
    monkeypatch.setattr(api, "_deliver_paid_report", lambda *a, **k: None)     # delivery is not under test (no renderer yet)
    rid, phone = _create(client)
    oid = _order(client, rid, phone)["razorpay_order_id"]
    assert _order(client, rid, phone)["razorpay_order_id"] == oid
    ent = {"id": "pay_rhvr_00001", "order_id": oid, "status": "captured", "amount": 29900, "currency": "INR",
           "contact": phone, "notes": {"report_id": rid}}
    raw = json.dumps({"event": "payment.captured", "payload": {"payment": {"entity": ent}}}).encode()
    sig = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    assert client.post("/api/webhook", content=raw, headers={"X-Razorpay-Signature": sig}).status_code == 200
    assert _rows(rid) == [(29900, "INR", "captured", oid)]
    assert client.post("/api/order", json={"report_id": rid, "phone": phone}).json() == {"already_paid": True}
    assert len(rzp.order.calls) == 1


def test_the_closed_gate_still_refuses_and_creates_nothing(client, rzp, monkeypatch):
    monkeypatch.setattr(rhv, "READY_FOR_SALE", False)          # the sale is open by default now (29 Nov 2026): close it, like RHV_SALE_CLOSED=1 does
    rid, phone = _create(client)
    assert client.post("/api/order", json={"report_id": rid, "phone": phone}).status_code == 409
    assert rzp.order.calls == [] and _rows(rid) == []


def test_other_products_still_get_a_fresh_order_every_time(client, rzp):
    rid, phone = _create_vastu(client)
    a = _order(client, rid, phone)
    b = _order(client, rid, phone)
    assert a["razorpay_order_id"] != b["razorpay_order_id"] and len(rzp.order.calls) == 2
    assert len(_rows(rid)) == 2


# ---------------------------------------------------------------- page: closed popup, failed payment, double click, polling
@pytest.fixture(scope="module")
def src():
    return PAGE_FILE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def checkout_js(src):
    m = re.search(r"async function checkout\(\)\{.*?\n  \}\n", src, re.S)
    assert m, "checkout() not found"
    return m.group(0)


def test_the_not_completed_message_is_the_agreed_plain_sentence(src):
    assert f"var NOT_DONE='{NOT_DONE}'" in src


def test_closing_the_popup_shows_the_message_and_switches_the_buttons_back_on(checkout_js):
    m = re.search(r"ondismiss:function\(\)\{(.*?)\}\}", checkout_js, re.S)
    assert m, "ondismiss handler missing"
    assert "payEnded(NOT_DONE)" in m.group(1)
    # Razorpay also closes the popup after a SUCCESSFUL payment; that must not show the not-completed message
    assert re.search(r"if\(paidOk\)\s*return", m.group(1)) and "paidOk=true" in checkout_js


def test_a_failed_payment_shows_the_message_and_switches_the_buttons_back_on(checkout_js):
    assert re.search(r"rz\.on\('payment\.failed',function\(\)\{\s*payEnded\(NOT_DONE\);\s*\}\)", checkout_js)


def test_payEnded_hides_the_overlay_enables_the_buttons_and_says_the_message(src):
    m = re.search(r"function payEnded\(msg\)\{(.*?)\}\n", src, re.S)
    assert m and "busy(false)" in m.group(1) and "lockBuy(false)" in m.group(1) and "say(msg)" in m.group(1)
    lock = re.search(r"function lockBuy\(on\)\{(.*?)\}\);? \}", src, re.S)
    assert lock and "paying=on" in lock.group(1)
    assert "[data-buy],#stickyBtn" in src and "b.disabled=on" in src         # both the in-page buttons and the sticky bar


def test_a_double_click_cannot_open_two_checkouts(checkout_js):
    assert re.search(r"if\(paying\|\|!RID", checkout_js)
    assert checkout_js.index("if(paying") < checkout_js.index("lockBuy(true)") < checkout_js.index("/api/order") < checkout_js.index("rz.open()")
    # the lock is NOT released when the popup opens (the old finally block did exactly that); only payEnded or a redirect releases it
    assert "finally" not in checkout_js


def test_a_network_error_on_order_shows_a_plain_retry_message(checkout_js):
    m = re.search(r"catch\(e\)\{\s*payEnded\('([^']*)'\)", checkout_js)
    assert m and "check your connection" in m.group(1) and "try again" in m.group(1)


def test_verify_network_error_is_remembered_and_polling_continues(src):
    m = re.search(r"async function verifyThenWait\(resp\)\{(.*?)\n  \}\n", src, re.S)
    assert m
    body = m.group(1)
    assert "/api/verify" in body and re.search(r"catch\(e\)\{\s*window\.VERIFY_NET_FAIL=true", body)
    assert body.rstrip().endswith("awaitReport();")                          # pending, ok:false or an error all lead to polling
    wait = re.search(r"async function awaitReport\(\)\{(.*?)\n  \}\n", src, re.S).group(1)
    assert "for(var i=0;i<30;i++)" in wait and "d.paid" in wait and "VERIFY_NET_FAIL" in wait and "payEnded(" in wait
    assert "could not reach our server to confirm your payment" in wait and "do not pay again" in wait


def test_no_new_third_party_call_was_added(src):
    razorpay_hosts = set(re.findall(r"https?://([a-z0-9.-]*razorpay[a-z0-9.-]*)", src))
    assert razorpay_hosts == {"checkout.razorpay.com"}


def test_two_simultaneous_orders_for_one_report_create_only_one_razorpay_order(client, rzp, sale):
    """Audit round 1: a double tap or two tabs sent two /api/order calls at once; both missed the reuse and minted two live orders, and a
    buyer who paid both was charged twice. The report row is now locked first, so the second call waits and reuses the first call's order.
    The stub's create() sleeps so the two calls genuinely overlap."""
    import threading
    import time
    from concurrent.futures import ThreadPoolExecutor

    original = rzp.order.create

    def slow_create(payload):
        time.sleep(0.6)                                   # widen the window in which the second call could slip in
        return original(payload)

    rzp.order.create = slow_create
    rid, phone = _create(client)
    gate = threading.Barrier(2)

    def go():
        gate.wait(timeout=10)
        return client.post("/api/order", json={"report_id": rid, "phone": phone})

    with ThreadPoolExecutor(max_workers=2) as ex:
        a, b = [f.result(timeout=60) for f in [ex.submit(go), ex.submit(go)]]
    assert a.status_code == 200 and b.status_code == 200, (a.text, b.text)
    assert a.json()["razorpay_order_id"] == b.json()["razorpay_order_id"], "both taps must get the same order"
    assert len(rzp.order.calls) == 1, f"Razorpay was asked for {len(rzp.order.calls)} orders, expected exactly 1"
    assert len(_rows(rid)) == 1, _rows(rid)


@pytest.mark.parametrize("column, value", [("status", "failed"), ("status", "refunded"), ("status", "captured"), ("currency", "USD")])
def test_an_order_that_is_not_a_fresh_inr_created_one_is_never_reused(client, rzp, sale, column, value):
    """Audit round 2: only status 'created' + INR + the server amount + under 2 hours may be reused. Anything else gets a NEW order."""
    rid, phone = _create(client)
    first = _order(client, rid, phone)
    _sql(f"UPDATE payments SET {column}=%s WHERE report_id=%s", (value, rid))
    second = _order(client, rid, phone)
    assert second["razorpay_order_id"] != first["razorpay_order_id"], (column, value)
    assert len(rzp.order.calls) == 2


def test_a_report_that_became_paid_is_not_given_an_order_even_if_it_was_unpaid_when_the_request_started(client, rzp, sale):
    """Audit round 2: the paid flag is re-checked under the report lock. Here the report is already paid, so the answer is already_paid
    and no Razorpay order is created or reused."""
    rid, phone = _create(client)
    _order(client, rid, phone)
    _sql("UPDATE reports SET status='paid' WHERE id=%s", (rid,))
    r = client.post("/api/order", json={"report_id": rid, "phone": phone})
    assert r.status_code == 200 and r.json() == {"already_paid": True}, r.text
    assert len(rzp.order.calls) == 1
