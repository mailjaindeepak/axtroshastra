"""PR 9 dashboard API tests: paging, search, caps, validation, gate.

Each test seeds its own rows in the shared sandbox DB (bulk executemany, padded
report_data) under a unique tag and removes them in a finally. Phones are unique
98xxxxxxxx numbers. Assertions are on rows returned / body size, never wall time.
"""
import json
import threading
import urllib.parse
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

import api
from dashboard import routes

KEY = "test-stats-key"
_PHONE_SALT = uuid.uuid4().int % 9_000_000
_seq = [0]


def _phone():
    _seq[0] += 1
    return f"98{(_PHONE_SALT + _seq[0]):08d}"


def _reset():
    fn = getattr(routes, "_clear_cache", None)
    if fn:
        fn()


def _get(client, path):
    sep = "&" if "?" in path else "?"
    return client.get(f"{path}{sep}key={KEY}")


@contextmanager
def seeded(specs, pad=20000):
    """specs: dicts with optional keys phone, name, email, paid, pay, contact,
    created, method, amount, paid_at, pemail, no_user, same_as, vcol (reports.variant
    column; defaults to `variant`, None leaves it empty) (index of an earlier spec
    whose account this report shares). Yields [(rid, phone, pay_id)]."""
    import db_v2
    tag = "p9" + uuid.uuid4().hex[:8]
    conn = db_v2.get_conn()
    out, users, reports, pays, uids = [], [], [], [], []
    now = datetime.utcnow().replace(microsecond=0)
    dummy_uid = f"u_{tag}_dummy"
    users.append((dummy_uid, "+91", _phone(), None, None))
    try:
        for i, s in enumerate(specs):
            rid = tag + s["rid"] if "rid" in s else f"rep_{tag}_{i:04d}"
            phone = out[s["same_as"]][1] if "same_as" in s else s.get("phone", _phone())
            uid = None
            if "same_as" in s:
                uid = uids[s["same_as"]]
            elif not s.get("no_user"):
                uid = f"u_{tag}_{i:04d}"
                users.append((uid, s.get("cc", "+91"), phone, s.get("email"), s.get("name")))
            uids.append(uid)
            data = {"name": s.get("rname", "Report Person"),
                    "meta": {"variant": s.get("variant", "/milan"),
                             "_email": s.get("email") or ""},
                    "pad": "x" * pad}
            created = s.get("created") or (now - timedelta(seconds=i))
            paid = s.get("paid", True)
            reports.append((rid, uid, "milan", s.get("vcol", s.get("variant", "/milan")),
                            "paid" if paid else "preview", json.dumps(data), created))
            pid = None
            if paid and s.get("pay", True):
                pid = f"pay_{tag}{i:04d}ABCDEFGH"
                if s.get("method") == "free_pass":
                    pid = None
                pays.append((f"pm_{tag}_{i:04d}", rid, uid or dummy_uid, pid,
                             s.get("amount", 49900), "captured",
                             s.get("method", "upi"),
                             s.get("contact", s.get("cc", "+91") + phone),
                             s.get("paid_at") or created, created, s.get("pemail")))
            out.append((rid, phone, pid))
        with conn.cursor() as c:
            c.executemany("INSERT INTO users(id,country_code,mobile,email,name) "
                          "VALUES(%s,%s,%s,%s,%s)", users)
            c.executemany("INSERT INTO reports(id,user_id,product,variant,status,"
                          "report_data,created_at) VALUES(%s,%s,%s,%s,%s,%s,%s)", reports)
            if pays:
                c.executemany(
                    "INSERT INTO payments(id,report_id,user_id,razorpay_payment_id,"
                    "amount_paise,status,method,payment_contact,paid_at,created_at,"
                    "payment_email) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", pays)
        conn.commit()
        _reset()
        yield out
    finally:
        with conn.cursor() as c:
            c.execute("DELETE FROM payments WHERE report_id LIKE %s OR report_id LIKE %s",
                      (f"rep_{tag}%", f"{tag}%"))
            c.execute("DELETE FROM reports WHERE id LIKE %s OR id LIKE %s", (f"rep_{tag}%", f"{tag}%"))
            c.execute("DELETE FROM users WHERE id LIKE %s", (f"u_{tag}%",))
            try:
                c.execute("DELETE FROM dash_delivery WHERE rid LIKE %s OR rid LIKE %s",
                          (f"rep_{tag}%", f"{tag}%"))
            except Exception:
                pass
        conn.commit()
        conn.close()
        _reset()


# ---- customers -------------------------------------------------------------
def test_customers_page_is_capped_and_small(client):
    with seeded([{} for _ in range(120)]):
        r = _get(client, "/api/admin/customers?cat=customers&page=1")
        assert r.status_code == 200
        d = r.json()
        assert len(d["rows"]) <= 50
        assert d["has_next"] is True and d["page"] == 1
        assert len(r.content) < 100_000
        r2 = _get(client, "/api/admin/customers?cat=customers&page=2").json()
        assert not ({x["phone"] for x in d["rows"]} & {x["phone"] for x in r2["rows"]})


def test_customers_row_fields(client):
    with seeded([{"name": "Field Check"}]) as s:
        d = _get(client, f"/api/admin/customers?cat=customers&q={s[0][1]}").json()
        row = d["rows"][0]
        for k in ("phone", "name", "reports", "paid", "spend_inr", "last_at", "team_tag"):
            assert k in row
        assert row["name"] == "Field Check" and row["spend_inr"] == 499


def test_search_formatted_phone_finds_customer(client):
    with seeded([{}]) as s:
        p = s[0][1]
        for q in (f"+91 {p[:5]} {p[5:]}", f"0{p}", f"{p[:5]}-{p[5:]}", p):
            d = _get(client, "/api/admin/customers?cat=customers&q=" + q.replace("+", "%2B")).json()
            assert any(x["phone"].endswith(p) for x in d["rows"]), q


def test_search_fragment_with_leading_zero_is_searched_as_given(client):
    _seq[0] += 1
    phone = f"901492{_seq[0]:04d}"
    with seeded([{"phone": phone}]):
        for q, hit in (("0149", True), ("01492", True), ("01499", False), ("1499", False)):
            d = _get(client, "/api/admin/customers?cat=customers&q=" + q).json()
            assert any(x["phone"].endswith(phone) for x in d["rows"]) is hit, q


def _one(client, q, cat):
    rows = _get(client, f"/api/admin/customers?cat={cat}&q=" + urllib.parse.quote(q)).json()["rows"]
    return rows


def test_search_by_any_id_shows_the_customers_true_totals(client):
    em = f"pr9.{uuid.uuid4().hex[:6]}@example.com"
    with seeded([{"email": em, "name": "Two Reports"}, {"same_as": 0, "paid": False, "email": em}]) as s:
        (paid_rid, phone, pay_id), (prev_rid, _, _) = s
        for q in (phone, em, paid_rid, prev_rid, pay_id):
            rows = [x for x in _one(client, q, "customers") if x["phone"].endswith(phone)]
            assert len(rows) == 1, q
            r = rows[0]
            assert (r["reports"], r["paid"], r["spend_inr"]) == (2, 1, 499), q
            assert r["last_at"], q
            assert not [x for x in _one(client, q, "testers") if x["phone"].endswith(phone)], q


def test_search_by_preview_report_id_of_a_tester_stays_a_tester(client):
    with seeded([{"paid": False}, {"same_as": 0, "paid": False}]) as s:
        rows = [x for x in _one(client, s[1][0], "testers") if x["phone"].endswith(s[0][1])]
        assert len(rows) == 1 and (rows[0]["reports"], rows[0]["paid"]) == (2, 0)
        assert not [x for x in _one(client, s[1][0], "customers") if x["phone"].endswith(s[0][1])]


def test_email_search_matches_the_start_of_the_address(client):
    tagx = uuid.uuid4().hex[:6]
    em = f"Rohan.{tagx}@Example.com"
    with seeded([{"email": em}, {"email": f"rohan.{tagx}x@other.org", "pay": False}]) as s:
        phone = s[0][1]
        for q in (f"rohan.{tagx}@", f"ROHAN.{tagx}@EXAM", em, em.lower(), f"rohan.{tagx}@example.com"):
            assert [x for x in _one(client, q, "customers") if x["phone"].endswith(phone)], q
        for q in (f"ohan.{tagx}@", f"rohan.{tagx}@z", f"zz{tagx}@"):   # not a start / no such start
            assert not [x for x in _one(client, q, "customers") if x["phone"].endswith(phone)], q
        # '%' and '_' are plain characters; 2 chars is too short
        assert _one(client, "%%@", "customers") == []
        assert _one(client, "_@", "customers") == []
        assert _get(client, "/api/admin/customers?q=r@").json()["rows"] == []


def test_email_prefix_does_not_loosen_the_detail_lookup(client):
    tagx = uuid.uuid4().hex[:6]
    with seeded([{"email": f"det.{tagx}@example.com"}]) as s:
        assert _get(client, f"/api/admin/customer?phone=det.{tagx}@").json()["history"] == []
        assert len(_get(client, f"/api/admin/customer?phone=det.{tagx}@example.com").json()["history"]) == 1


def test_name_search_with_no_match_says_it_is_account_names_only(client):
    d = _get(client, "/api/admin/customers?cat=customers&q=Nobodyhasthisname").json()
    assert d["rows"] == [] and "account name" in d["note"].lower()


def test_search_email_report_id_payment_id(client):
    em = f"pr9.{uuid.uuid4().hex[:6]}@example.com"
    with seeded([{"email": em}]) as s:
        rid, phone, pid = s[0]
        for q in (em.upper(), rid, pid):
            d = _get(client, "/api/admin/customers?cat=customers&q=" + q).json()
            assert [x for x in d["rows"] if x["phone"].endswith(phone)], q


def test_search_razorpay_number_without_account_number(client):
    pay = _phone()
    with seeded([{"no_user": True, "contact": "+91" + pay}]):
        d = _get(client, "/api/admin/customers?cat=customers&q=" + pay).json()
        rows = [x for x in d["rows"] if pay in x["phone"] or pay in x.get("pay_phone", "")]
        assert rows and rows[0]["no_account_number"] is True
        assert pay in rows[0]["pay_phone"]


def test_too_short_search_gives_note(client):
    d = _get(client, "/api/admin/customers?cat=customers&q=12").json()
    assert d["rows"] == [] and "4 digits" in d["note"]


def test_name_search_escapes_wildcards(client):
    with seeded([{"name": "Zq_pr9x"}, {"name": "ZqApr9x"}]):
        d = _get(client, "/api/admin/customers?cat=customers&q=Zq_pr9x").json()
        assert [x["name"] for x in d["rows"]] == ["Zq_pr9x"]
        d = _get(client, "/api/admin/customers?cat=customers&q=%25%25%25").json()
        assert d["rows"] == []   # a bare wildcard must not match everyone


def test_developers_endpoint_has_no_customer_rows(client):
    d = _get(client, "/api/admin/developers").json()
    assert "developers" in d and "customers" not in d


# ---- team rows are skipped on every customers request ------------------------
def _team(client, kind, value, add=True):
    if add:
        r = client.post(f"/api/admin/team?key={KEY}&pass={KEY}",
                        json={"kind": kind, "value": value, "label": "t"})
    else:
        r = client.post(f"/api/admin/team/remove?key={KEY}&pass={KEY}", json={"value": value})
    assert r.status_code == 200


def test_customers_skips_team_phone_and_team_email_rows(client):
    tagx = uuid.uuid4().hex[:6]
    t_email, p_email, c_email = (f"{n}.{tagx}@example.com" for n in ("tm", "pm", "ok"))
    pay_only = _phone()
    with seeded([{"email": t_email}, {"no_user": True, "contact": "+91" + pay_only},
                 {"pemail": p_email, "name": "Pay Email"}, {"email": c_email}, {}]) as s:
        team_phone_row, payonly_row, pemail_row, control = s[1], s[2], s[3], s[4]
        queries = {"pay-contact": pay_only, "pay-email": p_email, "acct-phone": s[4][1]}
        _team(client, "email", t_email)
        _team(client, "phone", pay_only)
        _team(client, "email", p_email)
        _team(client, "phone", s[4][1])
        try:
            for what, q in queries.items():
                assert _one(client, q, "customers") == [], what
            assert _one(client, t_email, "customers"), "account email is not a team source"
            assert [x for x in _one(client, c_email, "customers") if x["phone"].endswith(s[3][1])]
        finally:
            for kind, v in (("email", t_email), ("phone", pay_only), ("email", p_email), ("phone", s[4][1])):
                _team(client, kind, v, add=False)
        for q in queries.values():
            assert _one(client, q, "customers"), q


# ---- every admin endpoint is locked without the key -------------------------
ADMIN_GETS = ["developers", "payments_list", "payments_list?range=today&who=real&page=2",
              "customers?q=9811111111", "customers?page=99999999999", "customer?phone=9811111111",
              "customer?phone=%2B447911123456", "overview", "overview?page=3", "deliveries",
              "deliveries?before=x%7Cy&limit=5", "config", "ledger", "team", "otp_logins", "payments"]


@pytest.mark.parametrize("path", ADMIN_GETS)
def test_admin_get_is_403_without_a_valid_key(client, path):
    url = "/api/admin/" + path
    sep = "&" if "?" in url else "?"
    assert client.get(url).status_code == 403
    assert client.get(url + sep + "key=wrong").status_code == 403


def test_admin_delivery_status_post_is_403_without_a_valid_key(client):
    for q in ("", "?key=wrong"):
        assert client.post("/api/admin/delivery_status" + q,
                           json={"rid": "x", "status": "delivered"}).status_code == 403


# ---- customer detail --------------------------------------------------------
def test_detail_rejects_loose_lookup(client):
    assert _get(client, "/api/admin/customer?phone=9").status_code == 422
    assert _get(client, "/api/admin/customer?phone=98765").status_code == 422
    assert _get(client, "/api/admin/customer?phone=Rohan").status_code == 422


def test_detail_exact_phone_and_keys(client):
    with seeded([{}, {}]) as s:
        p = s[0][1]
        r = _get(client, f"/api/admin/customer?phone={p}")
        assert r.status_code == 200
        d = r.json()
        assert d["phone"] == p and len(d["history"]) == 1
        for k in ("rid", "created_at", "product", "amount_inr", "paid", "is_test",
                  "payment_id", "pay_phone", "deliver_phone", "status",
                  "report_url", "pdf_url", "forward_message"):
            assert k in d["history"][0]
        assert len(r.content) < 20_000   # no whole report_data


def test_detail_finds_non_indian_and_long_numbers(client):
    uk, us = f"7{_PHONE_SALT + 1:09d}", f"4{_PHONE_SALT + 2:09d}"
    with seeded([{"phone": uk, "cc": "+44"}, {"phone": us, "cc": "+1"}]) as s:
        for q, rid in ((f"%2B44{uk}", s[0][0]), (f"44{uk}", s[0][0]),
                       (f"%2B44%20{uk[:4]}%20{uk[4:]}", s[0][0]),
                       (f"%2B1%20{us[:3]}%20{us[3:6]}%20{us[6:]}", s[1][0])):
            r = _get(client, f"/api/admin/customer?phone={q}")
            assert r.status_code == 200, (q, r.status_code)
            assert [h["rid"] for h in r.json()["history"]] == [rid], q


def test_detail_eleven_digit_91_number_is_not_422(client):
    r = _get(client, "/api/admin/customer?phone=91900011149")
    assert r.status_code == 200 and r.json()["history"] == []


def test_detail_long_number_matches_exactly_not_by_substring(client):
    uk = f"7{_PHONE_SALT + 3:09d}"
    with seeded([{"phone": uk, "cc": "+44"}]):
        r = _get(client, f"/api/admin/customer?phone=%2B44{uk[:-1]}")   # one digit short
        assert r.status_code == 200 and r.json()["history"] == []
    for bad in ("%25", "Rohan", "98765", "9", "1" * 17):
        assert _get(client, f"/api/admin/customer?phone={bad}").status_code == 422, bad


def test_detail_history_capped_at_200(client):
    with seeded([{"phone": "9811100001"} for _ in range(0)]):
        pass
    import db_v2
    tag = "p9cap" + uuid.uuid4().hex[:6]
    phone = _phone()
    conn = db_v2.get_conn()
    try:
        with conn.cursor() as c:
            c.execute("INSERT INTO users(id,country_code,mobile) VALUES(%s,'+91',%s)",
                      (f"u_{tag}", phone))
            c.executemany("INSERT INTO reports(id,user_id,product,status,report_data) "
                          "VALUES(%s,%s,'milan','preview','{}')",
                          [(f"rep_{tag}_{i}", f"u_{tag}") for i in range(230)])
        conn.commit()
        d = _get(client, f"/api/admin/customer?phone={phone}").json()
        assert len(d["history"]) == 200
    finally:
        with conn.cursor() as c:
            c.execute("DELETE FROM reports WHERE id LIKE %s", (f"rep_{tag}%",))
            c.execute("DELETE FROM users WHERE id=%s", (f"u_{tag}",))
        conn.commit()
        conn.close()


@pytest.mark.parametrize("path", ["customers?cat=customers", "customers?cat=testers&q=9811111111",
                                  "overview", "payments_list?who=all"])
def test_huge_page_number_is_422_not_500(client, path):
    for page in ("9223372036854775807", "18446744073709551616", "10001"):
        r = _get(client, f"/api/admin/{path}&page={page}" if "?" in path
                 else f"/api/admin/{path}?page={page}")
        assert r.status_code == 422, (page, r.status_code)
    assert _get(client, "/api/admin/" + path + ("&" if "?" in path else "?") + "page=10000").status_code == 200


# ---- overview ---------------------------------------------------------------
def test_overview_undelivered_is_one_page(client):
    with seeded([{} for _ in range(120)]):
        r = _get(client, "/api/admin/overview")
        d = r.json()
        assert "reports" not in d
        assert len(d["undelivered"]) <= 50
        assert d["undelivered_total"] >= 120 and d["undelivered_has_next"] is True
        assert d["totals"]["paid_count"] >= 120
        assert len(r.content) < 100_000
        p2 = _get(client, "/api/admin/overview?page=2").json()
        assert not ({x["rid"] for x in d["undelivered"]} & {x["rid"] for x in p2["undelivered"]})


# ---- deliveries -------------------------------------------------------------
def test_deliveries_paging_and_cap(client):
    with seeded([{} for _ in range(130)]):
        r = _get(client, "/api/admin/deliveries?limit=50")
        d = r.json()
        assert len(d["deliveries"]) == 50 and d["next"]
        assert "counts" in d and len(r.content) < 100_000
        d2 = _get(client, "/api/admin/deliveries?limit=50&before=" + d["next"].replace("|", "%7C")).json()
        assert d2["deliveries"]
        assert not ({x["rid"] for x in d["deliveries"]} & {x["rid"] for x in d2["deliveries"]})
        assert len(_get(client, "/api/admin/deliveries?limit=5000").json()["deliveries"]) <= 100


def _walk(client, limit, extra=""):
    """Every deliveries page in order -> (rids, last `next`)."""
    rids, before, nxt = [], "", None
    for _ in range(300):
        d = _get(client, f"/api/admin/deliveries?limit={limit}{extra}" + (
            "&before=" + urllib.parse.quote(before) if before else "")).json()
        rids += [x["rid"] for x in d["deliveries"]]
        nxt = d["next"]
        if not nxt:
            return rids, nxt
        before = nxt
    raise AssertionError("paging never ended")


@pytest.mark.parametrize("n", [50, 51, 100, 101, 205])
@pytest.mark.parametrize("limit", [50, 100])
def test_deliveries_walk_has_no_repeats_or_gaps_with_ties(client, n, limit):
    t1 = datetime.utcnow().replace(microsecond=0) + timedelta(days=1)
    specs = [{"rid": ("a" if (i // 2) % 2 else "B") + f"{i:04d}", "created": t1 - timedelta(seconds=i % 2)}
             for i in range(n)]
    with seeded(specs, pad=10) as s:
        mine = {x[0] for x in s}
        rids, nxt = _walk(client, limit)
        assert nxt is None
        assert len(rids) == len(set(rids)), "a row was repeated"
        assert mine <= set(rids), f"{len(mine - set(rids))} rows missing"


def test_deliveries_cursor_row_gone_never_skips_rows(client):
    t1 = datetime(3001, 1, 1)           # newer than every other test's rows: page 1 is ours
    specs = [{"rid": ("a" if i % 2 else "B") + f"{i:04d}", "created": t1} for i in range(8)]
    with seeded(specs, pad=10) as s:
        mine = {x[0] for x in s}
        first = _get(client, "/api/admin/deliveries?limit=3").json()
        assert first["next"]
        cursor_rid = first["next"].split("|")[1]
        team_phone = [x[1] for x in s if x[0] == cursor_rid][0]
        client.post(f"/api/admin/team?key={KEY}&pass={KEY}",
                    json={"kind": "phone", "value": team_phone, "label": "t"})
        try:
            rest = [x["rid"] for x in _get(
                client, "/api/admin/deliveries?limit=100&before=" + urllib.parse.quote(first["next"])).json()["deliveries"]]
        finally:
            client.post(f"/api/admin/team/remove?key={KEY}&pass={KEY}", json={"value": team_phone})
        assert cursor_rid not in rest        # the cursor row really is gone
        seen = {x["rid"] for x in first["deliveries"]} | set(rest)
        assert (mine - {cursor_rid}) <= seen


def test_deliveries_never_shows_payment_number(client):
    pay = _phone()
    with seeded([{"no_user": True, "contact": "+91" + pay}]) as s:
        rows = _get(client, "/api/admin/deliveries?limit=100").json()["deliveries"]
        row = [x for x in rows if x["rid"] == s[0][0]][0]
        assert row["deliver_phone"] is None and row["no_account_number"] is True
        assert pay in row["pay_phone"]


def _sql_seen(monkeypatch):
    seen, real = [], routes._query

    def spy(sql, params=()):
        seen.append(sql)
        return real(sql, params)

    monkeypatch.setattr(routes, "_query", spy)
    return seen


def test_summary_and_detail_lists_do_not_read_report_text(client, monkeypatch):
    with seeded([{}]) as s:
        seen = _sql_seen(monkeypatch)
        _reset()
        assert _get(client, "/api/admin/payments_list?who=all").status_code == 200
        assert _get(client, f"/api/admin/customer?phone={s[0][1]}").status_code == 200
        summary = [q for q in seen if "WHERE r.status = 'paid'" in q]
        detail = [q for q in seen if "LIMIT 200" in q]
        assert len(summary) == 1 and len(detail) == 1
        assert "report_data" not in summary[0] and "report_data" not in detail[0]


def test_product_label_comes_from_the_variant_column(client):
    with seeded([{"variant": "/career", "vcol": "/shaadi"}, {"vcol": None, "variant": "/career"}]) as s:
        labels = [_get(client, f"/api/admin/customer?phone={x[0]}").json()["history"][0]["product"] for x in s]
        assert labels == ["Marriage (Shaadi)", "Report"]


def test_team_email_on_the_payment_excludes_the_report_the_account_email_does_not(client):
    tagx = uuid.uuid4().hex[:6]
    acct, pay = f"acct.{tagx}@example.com", f"pay.{tagx}@example.com"
    with seeded([{"email": acct.upper()}, {"pemail": pay}, {}]) as s:
        for kind, v in (("email", acct), ("email", pay)):
            _team(client, kind, v)
        try:
            hist = [_get(client, f"/api/admin/customer?phone={x[0]}").json()["history"][0] for x in s]
            assert [h["exclude_reason"] for h in hist] == ["", "team", ""]
            rows = {x["report_id"]: x for x in _get(client, "/api/admin/payments_list?who=team").json()["rows"]}
            assert s[1][0] in rows and s[0][0] not in rows and s[2][0] not in rows
        finally:
            for v in (acct, pay):
                _team(client, "email", v, add=False)


def test_detail_greets_by_report_name_then_account_name(client):
    with seeded([{"rname": "Json Name", "name": "Acct A"}, {"rname": "", "name": "Acct B"}, {"rname": ""}]) as s:
        msgs = [_get(client, f"/api/admin/customer?phone={x[0]}").json()["history"][0]["forward_message"] for x in s]
        assert [m.split("\n")[0] for m in msgs] == [
            "Namaste Json Name \U0001f64f", "Namaste Acct B \U0001f64f", "Namaste there \U0001f64f"]


def test_status_click_shows_at_once(client):
    with seeded([{}]) as s:
        rid = s[0][0]
        client.post(f"/api/admin/delivery_status?key={KEY}",
                    json={"rid": rid, "status": "delivered"})
        rows = _get(client, "/api/admin/deliveries?limit=100").json()["deliveries"]
        assert [x for x in rows if x["rid"] == rid][0]["status"] == "delivered"


@pytest.mark.parametrize("body", [
    b'{"rid": 5, "status": "delivered"}', b'{"rid": ["a"], "status": "delivered"}',
    b'{"rid": {"a": 1}, "status": "delivered"}', b'{"rid": true, "status": "delivered"}',
    b'{"rid": 1e999, "status": "delivered"}', b'{"rid": "rep_x", "status": 5}',
    b'{"rid": "rep_x", "status": ["delivered"]}', b'{"rid": "rep_x", "status": {"a": 1}}',
    b'{"rid": "rep_x", "status": true}', b'{"rid": "rep_x", "status": 1e999}',
    b'{"rid": "rep_x", "status": "delivered", "note": 5}',
    b'{"rid": "rep_x", "status": "delivered", "note": ["n"]}',
    b'{"rid": "rep_x", "status": "delivered", "note": {"a": 1}}',
    b'{"rid": "rep_x", "status": "delivered", "note": true}',
    b'{"rid": "rep_x", "status": "delivered", "note": 1e999}',
])
def test_delivery_status_non_string_fields_are_422_not_500(body):
    quiet = TestClient(api.app, raise_server_exceptions=False)
    r = quiet.post(f"/api/admin/delivery_status?key={KEY}", content=body,
                   headers={"content-type": "application/json"})
    assert r.status_code == 422, r.text


def test_delivery_status_validation(client):
    with seeded([{}, {"paid": False}]) as s:
        paid_rid, unpaid_rid = s[0][0], s[1][0]
        post = lambda body: client.post(f"/api/admin/delivery_status?key={KEY}", json=body)
        assert post({"rid": paid_rid, "status": "bogus"}).status_code == 422
        assert post({"rid": paid_rid, "status": "delivered", "note": "n" * 201}).status_code == 422
        assert post({"rid": unpaid_rid, "status": "delivered"}).status_code == 422
        assert post({"rid": "rep_nope_none", "status": "delivered"}).status_code == 404
        ok = post({"rid": paid_rid, "status": "delivered", "note": "ok"})
        assert ok.status_code == 200 and ok.json()["ok"] is True


# ---- payments_list ----------------------------------------------------------
def test_payments_list_real_amount_and_method(client):
    with seeded([{"pay": False}, {"method": "card", "amount": 12300}]) as s:
        rows = _get(client, "/api/admin/payments_list?who=all").json()["rows"]
        by = {x["report_id"]: x for x in rows}
        assert by[s[0][0]]["amount_paise"] == 0           # never an invented price
        assert by[s[1][0]]["amount_paise"] == 12300 and by[s[1][0]]["method"] == "card"
        assert by[s[1][0]]["payment_id"] == s[1][2]


def test_payments_list_pages_of_50_with_cards(client):
    with seeded([{} for _ in range(130)]):
        r = _get(client, "/api/admin/payments_list?who=all")
        d = r.json()
        assert len(d["rows"]) == 50 and d["has_next"] is True
        assert d["cards"]["total_count"] >= 130 and isinstance(d["funnel"], list)
        assert len(r.content) < 100_000


def test_payments_today_starts_at_ist_midnight(client):
    now_ist = datetime.utcnow() + timedelta(hours=5, minutes=30)
    start_utc = now_ist.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=5, minutes=30)
    before = start_utc - timedelta(minutes=1)
    after = start_utc + timedelta(minutes=1)
    with seeded([{"paid_at": before}, {"paid_at": after}]) as s:
        # the suite shares one DB, so other tests' rows can fill page 1: walk every page
        ids, page = set(), 1
        while True:
            d = _get(client, f"/api/admin/payments_list?who=all&range=today&page={page}").json()
            ids |= {x["report_id"] for x in d["rows"]}
            if not d["has_next"] or page >= 40:
                break
            page += 1
        assert s[1][0] in ids and s[0][0] not in ids


# ---- 2-slot gate ------------------------------------------------------------
def test_gate_returns_503_when_two_slots_busy(client, monkeypatch):
    release, entered = threading.Event(), threading.Semaphore(0)
    real = routes._query

    def slow(sql, params=()):
        entered.release()
        release.wait(10)
        return real(sql, params)

    monkeypatch.setattr(routes, "_query", slow)
    results = []

    def call(q):
        c = TestClient(api.app)
        results.append(c.get(f"/api/admin/customers?cat=customers&q={q}&key={KEY}").status_code)

    ts = [threading.Thread(target=call, args=(q,)) for q in ("9811111111", "9822222222")]
    try:
        for t in ts:
            t.start()
        assert entered.acquire(timeout=5) and entered.acquire(timeout=5)
        t0 = time.time()
        r = _get(client, "/api/admin/customers?cat=customers&q=9833333333")
        assert r.status_code == 503 and r.json() == {"error": "busy"}
        assert r.headers["Retry-After"] == "2"
        assert time.time() - t0 < 1.0
        assert client.get("/healthz").status_code == 200
    finally:
        release.set()
        for t in ts:
            t.join(timeout=10)
    assert results == [200, 200]


@contextmanager
def _slots_held():
    got = 0
    try:
        while got < 2 and routes._SEM.acquire(blocking=False):
            got += 1
        assert got == 2, "a slot was already taken"
        yield
    finally:
        for _ in range(got):
            routes._SEM.release()


def _summary_calls(monkeypatch, gate=None, entered=None):
    """Count (and optionally hold) the paid-summary query."""
    calls, real = [], routes._query

    def spy(sql, params=()):
        if "WHERE r.status = 'paid'" in sql:
            calls.append(1)
            if entered is not None:
                entered.set()
            if gate is not None:
                gate.wait(10)
        return real(sql, params)

    monkeypatch.setattr(routes, "_query", spy)
    return calls


CACHED_TABS = ["payments_list?who=all", "overview", "deliveries?limit=10"]


@pytest.mark.parametrize("tab", CACHED_TABS)
def test_fresh_cache_read_takes_no_slot(client, tab):
    with seeded([{}]):
        assert _get(client, "/api/admin/" + tab).status_code == 200      # fills the cache
        with _slots_held():
            r = _get(client, "/api/admin/" + tab)
            assert r.status_code == 200, r.text


def test_expired_cache_with_busy_slots_serves_the_stale_copy(client):
    with seeded([{}]) as s:
        assert _get(client, "/api/admin/payments_list?who=all").status_code == 200
        routes._CACHE["t"] = 0.0                                          # expired, copy kept
        with _slots_held():
            r = _get(client, "/api/admin/payments_list?who=all")
            assert r.status_code == 200
            assert any(x["report_id"] == s[0][0] for x in r.json()["rows"])


def test_expired_cache_while_a_refresh_is_in_flight_serves_the_stale_copy(client):
    with seeded([{}]):
        assert _get(client, "/api/admin/payments_list?who=all").status_code == 200
        routes._CACHE["t"] = 0.0
        assert routes._LOCK.acquire(blocking=False)                       # the refresh "in flight"
        try:
            assert _get(client, "/api/admin/payments_list?who=all").status_code == 200
        finally:
            routes._LOCK.release()


def test_empty_cache_with_busy_slots_is_still_503(client):
    with _slots_held():
        _reset()
        r = _get(client, "/api/admin/payments_list?who=all")
        assert r.status_code == 503 and r.json() == {"error": "busy"}


def test_slot_is_released_and_nothing_cached_when_the_query_fails(client, monkeypatch):
    def boom(sql, params=()):
        raise RuntimeError("db down")

    _reset()
    monkeypatch.setattr(routes, "_query", boom)
    quiet = TestClient(api.app, raise_server_exceptions=False)
    assert quiet.get(f"/api/admin/payments_list?key={KEY}").status_code == 500
    assert routes._SEM._value == 2 and not routes._LOCK.locked()
    assert routes._CACHE["rows"] is None


def test_twenty_callers_on_an_empty_cache_cause_one_refresh(client, monkeypatch):
    with seeded([{}]):
        gate = threading.Event()
        calls = _summary_calls(monkeypatch, gate=gate)
        _reset()
        codes = []

        def call():
            codes.append(TestClient(api.app).get(
                f"/api/admin/payments_list?key={KEY}").status_code)

        ts = [threading.Thread(target=call) for _ in range(20)]
        for t in ts:
            t.start()
        deadline = time.time() + 5
        while time.time() < deadline and len(codes) < 19:
            time.sleep(0.02)
        gate.set()
        for t in ts:
            t.join(timeout=15)
        assert len(calls) == 1
        assert sorted(set(codes)) == [200, 503] and codes.count(200) == 1


def test_clear_during_a_refresh_is_not_overwritten_by_it(client, monkeypatch):
    with seeded([{}]):
        gate, entered = threading.Event(), threading.Event()
        _summary_calls(monkeypatch, gate=gate, entered=entered)
        _reset()
        out = []
        t = threading.Thread(target=lambda: out.append(TestClient(api.app).get(
            f"/api/admin/payments_list?key={KEY}").status_code))
        t.start()
        assert entered.wait(10)          # the refresh is now waiting inside its query
        routes._clear_cache()            # a team change lands meanwhile
        gate.set()
        t.join(timeout=15)
        assert out == [200]
        assert routes._CACHE["rows"] is None   # the pre-change copy was not stored


def test_cache_expires_after_ttl_then_refreshes_once(client, monkeypatch):
    with seeded([{}]):
        calls = _summary_calls(monkeypatch)
        _reset()
        for _ in range(3):
            assert _get(client, "/api/admin/payments_list?who=all").status_code == 200
        assert len(calls) == 1                                  # fresh: served from memory
        routes._CACHE["t"] = time.monotonic() - routes._TTL - 1
        assert _get(client, "/api/admin/payments_list?who=all").status_code == 200
        assert len(calls) == 2                                  # expired: one refresh


def test_team_change_clears_the_cache(client):
    with seeded([{}]) as s:
        phone = s[0][1]
        rows = _get(client, "/api/admin/payments_list?who=real").json()["rows"]
        assert s[0][0] in {x["report_id"] for x in rows}
        client.post(f"/api/admin/team?key={KEY}&pass={KEY}",
                    json={"kind": "phone", "value": phone, "label": "t"})
        try:
            rows = _get(client, "/api/admin/payments_list?who=real").json()["rows"]
            assert s[0][0] not in {x["report_id"] for x in rows}
        finally:
            client.post(f"/api/admin/team/remove?key={KEY}&pass={KEY}", json={"value": phone})
        rows = _get(client, "/api/admin/payments_list?who=real").json()["rows"]
        assert s[0][0] in {x["report_id"] for x in rows}


def test_setting_a_status_clears_the_summary_cache_and_shows_at_once(client):
    with seeded([{}]) as s:
        rid = s[0][0]
        before = _get(client, "/api/admin/deliveries?limit=100").json()["counts"]["pending"]
        assert routes._CACHE["rows"] is not None
        assert client.post(f"/api/admin/delivery_status?key={KEY}",
                           json={"rid": rid, "status": "delivered"}).status_code == 200
        assert routes._CACHE["rows"] is None
        assert _get(client, "/api/admin/deliveries?limit=100").json()["counts"]["pending"] == before - 1


def test_report_without_any_phone_found_by_report_id(client):
    with seeded([{"no_user": True, "paid": False}]) as s:
        rid = s[0][0]
        found = 0
        for cat in ("customers", "testers"):
            d = _get(client, f"/api/admin/customers?cat={cat}&q={rid}").json()
            rows = [x for x in d["rows"] if x.get("rid") == rid]
            found += len(rows)
            for x in rows:
                assert x["phone"] == "" and x["no_account_number"] is True
        assert found == 1
        browse = _get(client, "/api/admin/customers?cat=testers").json()["rows"]
        assert not [x for x in browse if x.get("rid") == rid]
