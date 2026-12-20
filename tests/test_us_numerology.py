"""/us/numerology: $49 (struck $99) on the international Razorpay account, email required, WhatsApp optional.

Two parts. The first needs no database: the US form rules, the US pass over every rendered numerology page (no rupee
sign may survive), the page source, and the route switch. The second drives the real routes against the test MySQL:
create -> order -> webhook / verify / recovery -> paid -> email delivery, plus the refusals (wrong account, wrong
amount, India price on a US report). India numerology is checked to be unchanged.

Emails *@us-numerology.example and phones +1 415 555 03xx are unique across the suite (CLAUDE.md §12).
"""
import hashlib
import hmac
import json
import os
import re

import pytest
from fastapi.testclient import TestClient

import api
import markets
import mulank_form
import mulank_payment as mp
import numerology
import numerology_preview
import numerology_teaser
import numerology_us
import numerology_viewer

ROOT = os.path.join(os.path.dirname(__file__), "..")


def _src(name):
    return open(os.path.join(ROOT, "pages", name), encoding="utf-8-sig").read()


# ================================================================== no database
def test_price_and_formatting():
    assert numerology_us.price() == 4900 and numerology_us.list_price() == 9900
    assert numerology_us.usd(4900) == "$49" and numerology_us.usd(9900) == "$99" and numerology_us.usd(4990) == "$49.90"
    assert mp.price_of({"payload": {"meta": {"market": "us"}}}) == (4900, "USD")
    assert mp.price_of({"payload": {"meta": {}}}) == (mp.MULANK_PRICE_PAISE, "INR")       # India unchanged


def _us_form(**kw):
    f = {"name": "Sarah Miller", "dob": "1991-04-17", "email": "Sarah@US-Numerology.example", "phone": "",
         "consent_terms": True}
    f.update(kw)
    return f


def test_us_form_needs_email_and_takes_any_country_whatsapp():
    f = numerology_us.validate(_us_form())
    assert f["email"] == "sarah@us-numerology.example" and f["phone"] is None and f["dob_iso"] == "1991-04-17"
    assert numerology_us.validate(_us_form(phone="+1 (415) 555-0301"))["phone"] == "+14155550301"
    assert numerology_us.validate(_us_form(phone="+447700900301"))["phone"] == "+447700900301"
    for bad, field in [({"email": ""}, "email"), ({"email": "not-an-email"}, "email"), ({"phone": "12345"}, "phone"),
                       ({"phone": "4155550301"}, "phone"), ({"consent_terms": False}, "consent_terms"),
                       ({"dob": "31/02/1990"}, "dob"), ({"name": ""}, "name")]:
        with pytest.raises(mulank_form.FormError) as e:
            numerology_us.validate(_us_form(**bad))
        assert e.value.field == field, bad
    assert "email" in numerology_us.FormError("email", "email_required").detail()["message"].lower()


def _no_rupee(text, where):
    assert "₹" not in text, f"rupee sign left on the US {where}"
    assert not re.search(r"\bRs\.?\s?\d", text), f"Rs price left on the US {where}"


def test_every_rendered_page_a_us_buyer_sees_is_in_dollars():
    d, m, y, name = 17, 4, 1991, "Sarah Miller"
    pv = numerology_preview.build_preview(d, m, y, name)
    assert "₹" in pv["html"]                                   # the India render really does carry rupee prices...
    us_doc = numerology_us.localize(pv["html"])
    _no_rupee(us_doc, "preview")                               # ...and the US pass removes every one
    assert "$49" in us_doc and "$99" in us_doc and "$50" in us_doc
    _no_rupee(numerology_us.localize(numerology_viewer.render_viewer(pv["html"], "rid_us_test", True)), "preview viewer")
    teaser = numerology_teaser.render(numerology.compute_numerology_blueprint(d, m, y, name), name, True)
    _no_rupee(json.dumps(numerology_us.localize(teaser), ensure_ascii=False), "teaser")
    import numerology_landing
    for part in (numerology_landing.hero_offer("sale", {}), numerology_landing.btn_note("sale"),
                 numerology_landing.price_block()):
        _no_rupee(numerology_us.localize(part), "landing")
    offer = numerology_us.offer()["offer"]
    assert offer["price"] == "$49" and offer["list_price"] == "$99" and "₹" not in offer["cta"]


def test_landing_links_go_to_the_us_page_but_report_links_stay():
    out = numerology_us.localize('<a href="/en/numerology">again</a> <a href="/en/numerology/report/abc">r</a>')
    assert 'href="/us/numerology"' in out and "/en/numerology/report/abc" in out


def test_us_page_source():
    s = _src("us-numerology.html")
    assert '<link rel="canonical" href="https://www.axtroshastra.com/en/numerology">' in s
    assert "hreflang" not in s and 'content="https://www.axtroshastra.com/us/numerology"' in s
    assert 'name="robots"' not in s                            # canonical only (owner), not noindex
    assert 'id="f-email"' in s and 'type="email"' in s
    phone = re.search(r'<input id="f-phone"[^>]*>', s).group(0)
    assert "required" not in phone                             # WhatsApp optional
    assert "variant:'/us/numerology'" in s and "SK='mk_rid_us'" in s
    assert "currency:'USD',value:49" in s and "value:49,currency:'USD'" in s
    for bad in ("₹", "INR", "+91'", "Indian mobile", "revsTrack", "average rating", "Loved across India"):
        assert bad not in s, bad


def test_win_back_reminders_never_reach_us_buyers():
    """winback.py sends India-template WhatsApp reminders (Hindi greeting, rupee price): US reports stay out of it."""
    import winback
    assert numerology_us.CONSENT_V not in winback.CONSENT_VERSIONS
    assert not any(v.startswith("/us/") for _, v in winback.LINKS)
    assert "consent_v:'%s'" % numerology_us.CONSENT_V in _src("us-numerology.html")


def test_us_page_is_dark_until_switched_on(monkeypatch):
    c = TestClient(api.app)
    monkeypatch.delenv("US_PAGES_ENABLED", raising=False)
    assert c.get("/us/numerology").status_code == 404
    monkeypatch.setenv("US_PAGES_ENABLED", "1")
    r = c.get("/us/numerology")
    assert r.status_code == 200
    _no_rupee(r.text, "landing page")
    assert "<!--MK_" not in r.text


def test_not_in_the_sitemap():
    assert "/us/numerology" not in TestClient(api.app).get("/sitemap.xml").text


# ================================================================== database (end to end)
INTL_WH, INTL_SECRET = "intl-wh-numerology", "intl-secret-numerology"


class _Orders:
    def __init__(self):
        self.created, self.paid = [], {}

    def create(self, p):
        self.created.append(p)
        return {"id": "order_" + p["receipt"], "amount": p["amount"], "currency": p["currency"]}

    def payments(self, oid):
        return {"items": self.paid.get(oid, [])}


class _Pay:
    def __init__(self):
        self.ents = {}

    def fetch(self, pid):
        return self.ents[pid]


class _Client:
    def __init__(self):
        self.order, self.payment = _Orders(), _Pay()


@pytest.fixture
def accts(monkeypatch):
    ic, nc = _Client(), _Client()
    monkeypatch.setattr(api, "RZP_INTL_KEY", "rzp_test_intl_num")
    monkeypatch.setattr(api, "RZP_INTL_SECRET", INTL_SECRET)
    monkeypatch.setattr(api, "RZP_INTL_WEBHOOK_SECRET", INTL_WH)
    monkeypatch.setattr(api, "rzp_intl_client", lambda: ic)
    monkeypatch.setattr(api, "rzp_client", lambda: nc)
    monkeypatch.setattr(api, "RZP_SECRET", "india-secret-numerology")
    return ic, nc


@pytest.fixture
def no_fulfil(monkeypatch):
    import mulank_routes
    done = []
    monkeypatch.setattr(mulank_routes, "FULFIL", lambda rid, bg: done.append(rid))
    return done


def _create_us(client, n, **kw):
    body = {"name": "Sarah Miller", "dob": "1991-04-17", "email": f"buyer{n}@us-numerology.example",
            "consent_terms": True, "variant": "/us/numerology", **kw}
    r = client.post("/api/mulank", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _rec(rid):
    import db_v2
    import reports_v2
    conn = db_v2.get_conn()
    try:
        return reports_v2.read_report(conn, rid)
    finally:
        conn.close()


def _pay_row(rid):
    import db_v2
    conn = db_v2.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT amount_paise, currency, status FROM payments WHERE report_id=%s "
                        "ORDER BY created_at DESC LIMIT 1", (rid,))
            return cur.fetchone()
    finally:
        conn.close()


def _hook(client, path, secret, ent):
    body = json.dumps({"event": "payment.captured", "payload": {"payment": {"entity": ent}}}).encode()
    sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return client.post(path, content=body, headers={"X-Razorpay-Signature": sig})


def _ent(rid, oid, pid, amount=4900, currency="USD", status="captured"):
    return {"id": pid, "order_id": oid, "amount": amount, "currency": currency, "status": status,
            "method": "card", "email": "x@us-numerology.example", "notes": {"report_id": rid}}


def test_us_create_stores_market_email_and_an_email_only_account(client):
    d = _create_us(client, 1)
    assert d["offer"]["price"] == "$49" and d["offer"]["list_price"] == "$99"
    rec = _rec(d["report_id"])
    meta = rec["payload"]["meta"]
    assert meta["market"] == "us" and meta["variant"] == "/us/numerology" and meta["_email"] == "buyer1@us-numerology.example"
    assert rec["user_phone"] == ""                             # email-only account: no phone


def test_us_create_with_whatsapp_keeps_the_number(client):
    d = _create_us(client, 2, phone="+14155550302")
    assert _rec(d["report_id"])["user_phone"] == "+14155550302"


def test_us_order_is_49_usd_on_the_international_account(client, accts):
    ic, nc = accts
    rid = _create_us(client, 3)["report_id"]
    o = client.post("/api/mulank/order", json={"report_id": rid})
    assert o.status_code == 200, o.text
    assert (o.json()["amount"], o.json()["currency"], o.json()["key_id"]) == (4900, "USD", "rzp_test_intl_num")
    assert ic.order.created and not nc.order.created
    assert _pay_row(rid) == (4900, "USD", "created")


def test_us_order_without_international_keys_is_503(client, monkeypatch):
    monkeypatch.setattr(api, "RZP_INTL_KEY", "")
    rid = _create_us(client, 4)["report_id"]
    assert client.post("/api/mulank/order", json={"report_id": rid}).status_code == 503


def test_intl_webhook_settles_a_us_numerology_payment(client, accts, no_fulfil):
    rid = _create_us(client, 5)["report_id"]
    oid = client.post("/api/mulank/order", json={"report_id": rid}).json()["razorpay_order_id"]
    assert _hook(client, "/api/mulank/webhook/intl", INTL_WH, _ent(rid, oid, "pay_num_us_5")).status_code == 200
    assert _rec(rid)["paid"] and _pay_row(rid) == (4900, "USD", "captured") and no_fulfil == [rid]


@pytest.mark.parametrize("amount,currency", [(999, "USD"), (99900, "INR"), (4900, "INR")])
def test_intl_webhook_refuses_anything_but_exactly_49_usd(client, accts, no_fulfil, amount, currency):
    rid = _create_us(client, f"6{amount}{currency}")["report_id"]
    oid = client.post("/api/mulank/order", json={"report_id": rid}).json()["razorpay_order_id"]
    _hook(client, "/api/mulank/webhook/intl", INTL_WH, _ent(rid, oid, f"pay_num_bad_{amount}{currency}", amount, currency))
    assert not _rec(rid)["paid"] and no_fulfil == []


def test_india_webhook_never_settles_a_us_order(client, accts, no_fulfil):
    rid = _create_us(client, 7)["report_id"]
    oid = client.post("/api/mulank/order", json={"report_id": rid}).json()["razorpay_order_id"]
    _hook(client, "/api/mulank/webhook", os.environ["RAZORPAY_WEBHOOK_SECRET"], _ent(rid, oid, "pay_num_wrong_7"))
    assert not _rec(rid)["paid"]


def test_verify_uses_the_international_secret_and_client(client, accts, no_fulfil):
    ic, _ = accts
    rid = _create_us(client, 8)["report_id"]
    oid = client.post("/api/mulank/order", json={"report_id": rid}).json()["razorpay_order_id"]
    ic.payment.ents["pay_num_v_8"] = _ent(rid, oid, "pay_num_v_8")

    def sig(secret):
        return hmac.new(secret.encode(), f"{oid}|pay_num_v_8".encode(), hashlib.sha256).hexdigest()
    body = {"razorpay_order_id": oid, "razorpay_payment_id": "pay_num_v_8"}
    assert client.post("/api/mulank/verify", json={**body, "razorpay_signature": sig("india-secret-numerology")}).status_code == 400
    r = client.post("/api/mulank/verify", json={**body, "razorpay_signature": sig(INTL_SECRET)})
    assert r.status_code == 200 and r.json()["ok"] and _rec(rid)["paid"]


def test_recovery_asks_each_account_only_about_its_own_orders(client, accts):
    import mulank_recovery
    ic, nc = accts
    rid = _create_us(client, 9)["report_id"]
    oid = client.post("/api/mulank/order", json={"report_id": rid}).json()["razorpay_order_id"]
    ic.order.paid[oid] = [_ent(rid, oid, "pay_num_rc_9")]
    asked = []
    nc.order.payments = lambda o: asked.append(o) or {"items": []}
    assert mulank_recovery.recover(nc, rid=rid)["recovered"] == 0 and asked == []     # India client never sees it
    assert mulank_recovery.recover(ic, rid=rid, currency="USD")["paid"] == [rid]
    assert _rec(rid)["paid"]


def test_paid_us_report_is_emailed_with_no_whatsapp(client, accts, monkeypatch):
    import delivery
    import mulank_fulfilment
    import pdfgen
    import whatsapp_sender
    sent, wa = [], []
    monkeypatch.setattr(api, "PUBLIC_BASE_URL", "https://example.test")
    monkeypatch.setattr(delivery, "email_configured", lambda: True)
    monkeypatch.setattr(delivery, "send_email", lambda to, subj, body, pdf=None, pdf_name="": sent.append((to, subj, body, pdf)) or True)
    monkeypatch.setattr(whatsapp_sender, "send_whatsapp", lambda *a, **k: wa.append(k) or True)
    monkeypatch.setattr(pdfgen, "get_cached", lambda rid: b"%PDF-1.4 test")
    monkeypatch.delenv("AISENSY_CAMPAIGN_INTL", raising=False)
    rid = _create_us(client, 10, phone="+14155550310")["report_id"]
    oid = client.post("/api/mulank/order", json={"report_id": rid}).json()["razorpay_order_id"]
    _hook(client, "/api/mulank/webhook/intl", INTL_WH, _ent(rid, oid, "pay_num_em_10"))
    mulank_fulfilment.run_fulfilment(rid)
    mulank_fulfilment.run_fulfilment(rid)                      # a second run sends nothing again
    assert len(sent) == 1
    to, subj, body, pdf = sent[0]
    assert to == "buyer10@us-numerology.example" and pdf and f"/en/numerology/report/{rid}" in body
    assert "Namaste" not in body and "ji" not in body.split()
    assert wa == []                                            # no international WhatsApp template set: none sent


def test_us_report_pages_show_dollars(client):
    rid = _create_us(client, 11)["report_id"]
    for url in (f"/en/numerology/preview/{rid}", f"/en/numerology/preview/{rid}?fragment=1", f"/api/mulank/state/{rid}"):
        t = client.get(url).text
        assert "₹" not in t and "\\u20b9" not in t, url
    assert "$49" in client.get(f"/en/numerology/preview/{rid}").text


def test_india_numerology_is_unchanged(client, accts):
    _, nc = accts
    r = client.post("/api/mulank", json={"name": "Priya Sharma", "dob": "29/07/1990", "country_code": "+91",
                                         "phone": "9876500399", "consent_terms": True})
    assert r.status_code == 200, r.text
    assert "₹" in r.json()["offer"]["price"]
    rid = r.json()["report_id"]
    assert markets.market_of(_rec(rid)) == "in"
    o = client.post("/api/mulank/order", json={"report_id": rid}).json()
    assert (o["amount"], o["currency"]) == (mp.MULANK_PRICE_PAISE, "INR") and nc.order.created
    assert "₹" in client.get(f"/en/numerology/preview/{rid}").text
