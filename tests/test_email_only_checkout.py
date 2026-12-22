"""Email-only checkout on the /us/ pages: a buyer who gives an email and no WhatsApp number can pay.

Their account is email-only (users.country_code / users.mobile NULL). It is never merged into a phone account,
never replaces a phone account already on a report, and delivery sends the email with no WhatsApp. India pages
are unchanged: no phone still means contact_required.

Emails here are unique across the suite (*@us-email-only.example); phones +1 415 555 02xx (CLAUDE.md §12).
"""
import hashlib
import hmac
import json
import os

import pymysql
import pytest

import api
import db_v2
import payments
import reports_v2

INTL_WH = "intl-webhook-secret-eo"
BIRTH = {"name": "Sam Rivera", "dob": "1988-03-02", "tob": "21:15", "time_quality": "T0",
         "place": "Austin, Texas", "lat": 30.2672, "lon": -97.7431, "tz": "America/Chicago",
         "gender": "male", "product": "blueprint", "variant": "/us/life-blueprint"}


class _Orders:
    def create(self, payload):
        return {"id": "order_" + payload["receipt"], "amount": payload["amount"], "currency": payload["currency"]}


class _Client:
    order = _Orders()


@pytest.fixture
def intl(monkeypatch):
    c = _Client()
    monkeypatch.setattr(api, "RZP_INTL_KEY", "rzp_test_eo")
    monkeypatch.setattr(api, "RZP_INTL_SECRET", "eo-secret")
    monkeypatch.setattr(api, "RZP_INTL_WEBHOOK_SECRET", INTL_WH)
    monkeypatch.setattr(api, "rzp_intl_client", lambda: c)
    monkeypatch.setattr(payments, "_rzp_intl", lambda: c)
    return c


def _user_row(rid):
    conn = db_v2.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT u.id, u.country_code, u.mobile, u.email FROM reports r JOIN users u ON u.id=r.user_id "
                        "WHERE r.id=%s", (rid,))
            return cur.fetchone()
    finally:
        conn.close()


def _status(rid):
    conn = db_v2.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT status FROM reports WHERE id=%s", (rid,))
            return cur.fetchone()[0]
    finally:
        conn.close()


def _kundli(client, **kw):
    r = client.post("/api/kundli", json={**BIRTH, **kw})
    assert r.status_code == 200, r.text
    return r.json()["report_id"]


# ------------------------------------------------------------------ the account
def test_us_report_with_email_only_gets_an_email_only_account(client):
    rid = _kundli(client, email="A.Buyer@US-email-only.example", phone=None)
    uid, cc, mobile, email = _user_row(rid)
    assert (cc, mobile, email) == (None, None, "a.buyer@us-email-only.example")


def test_same_email_twice_is_one_account(client):
    a = _kundli(client, email="twice@us-email-only.example")
    b = _kundli(client, email="twice@us-email-only.example")
    assert _user_row(a)[0] == _user_row(b)[0]


def test_email_only_never_joins_a_phone_account(client):
    phone_rid = _kundli(client, email="shared@us-email-only.example", phone="+1 4155550201")
    email_rid = _kundli(client, email="shared@us-email-only.example")
    assert _user_row(phone_rid)[2] is not None
    assert _user_row(email_rid)[0] != _user_row(phone_rid)[0]          # a stranger's email never reaches their login
    assert _user_row(email_rid)[2] is None


def test_a_phone_given_at_kundli_still_wins(client):
    rid = _kundli(client, email="withphone@us-email-only.example", phone="+1 4155550202")
    _, cc, mobile, _ = _user_row(rid)
    assert (cc, mobile) == ("+1", "4155550202")


def test_email_only_attach_never_replaces_a_phone_account(client):
    rid = _kundli(client, email="keep@us-email-only.example", phone="+1 4155550203")
    before = _user_row(rid)[0]
    conn = db_v2.get_conn()
    try:
        assert reports_v2.attach_user(conn, rid, None, "other@us-email-only.example", email_only=True) == ""
        conn.commit()
    finally:
        conn.close()
    assert _user_row(rid)[0] == before


def test_india_report_without_a_phone_has_no_account_and_cannot_check_out(client):
    rid = _kundli(client, email="india@us-email-only.example", variant="/en/life-blueprint")
    assert _user_row(rid) is None
    r = client.post("/api/order", json={"report_id": rid, "email": "india@us-email-only.example"})
    assert r.status_code == 400 and "contact_required" in r.text


# ------------------------------------------------------------------ checkout + delivery
def test_email_only_buyer_pays_and_gets_the_email_not_whatsapp(client, intl, monkeypatch):
    sent = {"wa": [], "email": []}
    monkeypatch.setattr(api, "send_whatsapp_report", lambda *a, **k: sent["wa"].append(a))
    monkeypatch.setattr(api, "email_report", lambda to, rid, payload: sent["email"].append((to, rid)))
    monkeypatch.setattr(api, "_pregenerate_pdf_task", lambda rid: None)
    monkeypatch.setattr(api, "_generate_narrative_task", lambda rid: None)
    rid = _kundli(client, email="payer@us-email-only.example")
    o = client.post("/api/order", json={"report_id": rid, "phone": None, "email": "payer@us-email-only.example"})
    assert o.status_code == 200, o.text
    assert o.json()["currency"] == "USD" and o.json()["amount"] == 2999
    ent = {"id": "pay_eo_0204", "contact": "+14155550204", "email": "payer@us-email-only.example",
           "notes": {"report_id": rid}, "order_id": o.json()["razorpay_order_id"], "amount": o.json()["amount"],
           "currency": "USD", "status": "captured", "method": "card"}
    body = json.dumps({"event": "payment.captured", "payload": {"payment": {"entity": ent}}}).encode()
    sig = hmac.new(INTL_WH.encode(), body, hashlib.sha256).hexdigest()
    assert client.post("/api/webhook/intl", content=body, headers={"X-Razorpay-Signature": sig}).status_code == 200
    assert _status(rid) == "paid"
    assert sent["email"] == [("payer@us-email-only.example", rid)]
    assert sent["wa"] == []                       # no popup number: never Razorpay's contact (§1)
    assert _user_row(rid)[2] is None              # the Razorpay contact did not become the account phone


def test_order_attaches_an_email_only_account_when_kundli_had_none(client, intl):
    """E.g. a report created before this change: the email at checkout makes the account."""
    rid = _kundli(client)                         # no email, no phone
    assert _user_row(rid) is None
    o = client.post("/api/order", json={"report_id": rid, "email": "late@us-email-only.example"})
    assert o.status_code == 200, o.text
    assert _user_row(rid)[3] == "late@us-email-only.example"


def test_no_email_and_no_phone_still_cannot_check_out(client, intl):
    rid = _kundli(client)
    r = client.post("/api/order", json={"report_id": rid})
    assert r.status_code == 400 and "contact_required" in r.text


# ------------------------------------------------------------------ the schema change
def test_schema_change_makes_phone_columns_optional_once():
    """Runs db_v2.allow_email_only_users on a scratch database holding the OLD users table (NOT NULL phone)."""
    name = "axtroshastra_v2_tests_email_only_mig"
    kw = dict(host=os.environ["DB_HOST"], port=int(os.environ["DB_PORT"]), user=os.environ["DB_USER"],
              password=os.environ["DB_PASSWORD"], charset="utf8mb4")
    admin = pymysql.connect(autocommit=True, **kw)
    with admin.cursor() as c:
        c.execute(f"DROP DATABASE IF EXISTS {name}")
        c.execute(f"CREATE DATABASE {name}")
    try:
        conn = pymysql.connect(database=name, autocommit=False, **kw)
        with conn.cursor() as c:
            c.execute("CREATE TABLE users (id VARCHAR(32) NOT NULL, country_code VARCHAR(6) NOT NULL DEFAULT '+91', "
                      "mobile VARCHAR(20) NOT NULL, email VARCHAR(255) NULL, name VARCHAR(120) NULL, "
                      "mobile_verified TINYINT(1) NOT NULL DEFAULT 0, email_verified TINYINT(1) NOT NULL DEFAULT 0, "
                      "status ENUM('active','blocked','deleted') NOT NULL DEFAULT 'active', "
                      "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY (id), "
                      "UNIQUE KEY uq_users_phone (country_code, mobile))")
            c.execute("INSERT INTO users(id, country_code, mobile) VALUES('u_old', '+91', '9876500299')")
        conn.commit()
        with pytest.raises(pymysql.err.IntegrityError):
            db_v2.create_or_get_email_user(conn, "before@us-email-only.example")
        conn.rollback()
        assert db_v2.allow_email_only_users(conn) is True
        assert db_v2.allow_email_only_users(conn) is False            # idempotent
        a = db_v2.create_or_get_email_user(conn, "one@us-email-only.example")
        b = db_v2.create_or_get_email_user(conn, "two@us-email-only.example")
        conn.commit()
        assert a and b and a != b                                      # many NULL phones under the unique key
        with conn.cursor() as c:
            c.execute("SELECT country_code, mobile FROM users WHERE id='u_old'")
            assert c.fetchone() == ("+91", "9876500299")                # existing rows untouched
        conn.close()
    finally:
        with admin.cursor() as c:
            c.execute(f"DROP DATABASE IF EXISTS {name}")
        admin.close()


def test_schema_change_only_runs_when_us_pages_are_on(monkeypatch):
    calls = []
    monkeypatch.setattr(db_v2, "allow_email_only_users", lambda conn: calls.append(1) or False)
    monkeypatch.delenv("US_PAGES_ENABLED", raising=False)
    api._allow_email_only_users()
    assert calls == []
    monkeypatch.setenv("US_PAGES_ENABLED", "1")
    api._allow_email_only_users()
    assert calls == [1]
