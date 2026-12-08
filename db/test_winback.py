"""winback.py tests: pure window/link/blocklist checks + the finder and claim against
the real MySQL `conn` fixture (db/conftest.py). Lives in db/ (not tests/) so it does
not import api.py via tests/conftest.py. Phones are unique per test (shared-DB rule)."""
import re
from datetime import datetime
from pathlib import Path

import pytest

import db_v2
import winback

D = datetime
START, END = D(2026, 12, 8, 9, 30), D(2026, 12, 8, 9, 45)
INSIDE = D(2026, 12, 8, 9, 40)


# ------------------------------------------------------------- pure ----------
def test_window_example_from_owner():
    assert winback.window(D(2026, 12, 8, 10, 0)) == (START, END)


def test_window_rerun_same_slot_same_window():
    ref = winback.window(D(2026, 12, 8, 10, 0))
    for t in (D(2026, 12, 8, 10, 0, 1), D(2026, 12, 8, 10, 7, 30), D(2026, 12, 8, 10, 14, 59)):
        assert winback.window(t) == ref
    assert winback.window(D(2026, 12, 8, 10, 15)) == (END, D(2026, 12, 8, 10, 0))


def test_window_windows_are_disjoint_and_contiguous():
    a = winback.window(D(2026, 12, 8, 10, 0))
    b = winback.window(D(2026, 12, 8, 10, 15))
    assert a[1] == b[0]


def test_window_params_tunable():
    # 60-min grid, 30-min delay: 10:20 -> floor(09:50)=09:00 -> [08:00, 09:00)
    assert winback.window(D(2026, 12, 8, 10, 20), 60, 30) == (D(2026, 12, 8, 8), D(2026, 12, 8, 9))


def test_build_link():
    assert winback.build_link("https://x.com/", "blueprint", "/jeevan", "en", "rep_1") == \
        "https://x.com/en/life-blueprint?rid=rep_1"
    assert winback.build_link("https://x.com", "marriage", "/hi/marriage-v3", "hi", "r") == \
        "https://x.com/hi/marriage-v3?rid=r"
    assert winback.build_link("https://x.com", "marriage", "/en/marriage", "en", "r") is None
    assert winback.build_link("https://x.com", "diwali", "/en/diwali", "en", "r") is None


def test_team_blocklist(monkeypatch):
    monkeypatch.delenv("WINBACK_BLOCKLIST", raising=False)
    assert not winback.is_team_or_test_number("+919000000000")
    monkeypatch.setenv("WINBACK_BLOCKLIST", " 9000000000, +91 98765 43210")
    assert winback.is_team_or_test_number("+919000000000")
    assert winback.is_team_or_test_number("9876543210")
    assert winback.is_team_or_test_number("+917777777777", team_phones={"7777777777"})
    assert not winback.is_team_or_test_number("")


# --------------------------------------------------------------- DB ----------
@pytest.fixture()
def wb(conn):
    ddl = re.sub(r"--[^\n]*", "", (Path(__file__).with_name("winback_sent.sql")).read_text())
    with conn.cursor() as c:
        c.execute(ddl)
    return conn


def _mk(conn, mobile, *, product="blueprint", variant="/en/life-blueprint", name="Asha Rao",
        created=INSIDE, n_created=1, status="preview", captured_elsewhere=False):
    """user + report (+ self subject) + n 'created' payments stamped at `created`."""
    uid = db_v2.create_or_get_user(conn, "+91", mobile)
    rid = db_v2.create_report(conn, uid, product, None, variant=variant, status=status)
    if name:
        db_v2.add_subject(conn, rid, "self", name=name)
    for i in range(n_created):
        db_v2.record_payment(conn, rid, uid, 99900 + i, razorpay_order_id=f"o_{rid[-6:]}_{i}")
    if captured_elsewhere:
        db_v2.record_payment(conn, rid, uid, 99900, razorpay_order_id="o_cap_" + rid[-6:],
                             razorpay_payment_id="pay_" + rid[-12:], status="captured")
    with conn.cursor() as c:
        c.execute("UPDATE payments SET created_at=%s WHERE report_id=%s AND status='created'",
                  (created, rid))
    conn.commit()
    return rid


def _ids(conn, **kw):
    return [r["report_id"] for r in winback.find_abandoned(conn, START, END, **kw)]


def test_selects_created_unpaid_in_window(wb):
    rid = _mk(wb, "9100000001")
    (row,) = winback.find_abandoned(wb, START, END)
    assert row["report_id"] == rid and row["product"] == "blueprint"
    assert row["variant"] == "/en/life-blueprint" and row["lang"] == "en"
    assert row["phone"] == "+919100000001" and row["first_name"] == "Asha"
    assert row["amount_paise"] == 99900 and row["created_at"] == INSIDE


def test_no_self_subject_gives_none_name(wb):
    _mk(wb, "9100000002", name=None)
    assert winback.find_abandoned(wb, START, END)[0]["first_name"] is None


def test_paid_report_excluded(wb):
    assert _mk(wb, "9100000003", status="paid") not in _ids(wb)


def test_captured_payment_on_other_order_excluded(wb):
    assert _mk(wb, "9100000004", captured_elsewhere=True) not in _ids(wb)


def test_already_in_winback_sent_excluded(wb):
    rid = _mk(wb, "9100000005")
    assert winback.claim(wb, rid)
    wb.commit()
    assert rid not in _ids(wb)


def test_window_edges_half_open(wb):
    at_start = _mk(wb, "9100000006", created=START)
    at_end = _mk(wb, "9100000007", created=END)
    before = _mk(wb, "9100000008", created=D(2026, 12, 8, 9, 29, 59))
    ids = _ids(wb)
    assert at_start in ids and at_end not in ids and before not in ids


def test_two_created_rows_one_result_latest_amount(wb):
    rid = _mk(wb, "9100000009", n_created=2)
    rows = [r for r in winback.find_abandoned(wb, START, END) if r["report_id"] == rid]
    assert len(rows) == 1


def test_no_phone_excluded(wb):
    assert _mk(wb, "") not in _ids(wb)


def test_out_of_scope_excluded_in_scope_kept(wb):
    bad_prod = _mk(wb, "9100000010", product="diwali", variant="/en/diwali")
    bad_var = _mk(wb, "9100000011", product="marriage", variant="/en/marriage")
    ok = _mk(wb, "9100000012", product="marriage", variant="/en/marriage-v3")
    ok2 = _mk(wb, "9100000013", product="iq_test", variant="direct")
    ids = _ids(wb)
    assert bad_prod not in ids and bad_var not in ids and ok in ids and ok2 in ids


def test_limit(wb):
    for i in range(3):
        _mk(wb, f"92000000{i:02d}")
    assert len(_ids(wb, limit=2)) == 2


NOW = D(2026, 12, 8, 10, 0)     # -> window [09:30, 09:45)


def _status(conn, rid):
    with conn.cursor() as c:
        c.execute("SELECT status FROM winback_sent WHERE report_id=%s", (rid,))
        r = c.fetchone()
    return r[0] if r else None


def test_run_once_sends_once_then_never_again(wb):
    rid = _mk(wb, "9300000001")
    calls = []
    def send(phone, template, params, rid=None):
        calls.append((phone, template, params, rid)); return True
    n = winback.run_once(wb, send, "https://x.com", template="tpl", now=NOW)
    assert n == {"found": 1, "sent": 1, "skipped": 0, "failed": 0, "capped": False}
    assert calls == [("+919300000001", "tpl", ["Asha", f"https://x.com/en/life-blueprint?rid={rid}"], rid)]
    assert _status(wb, rid) == "sent"
    again = winback.run_once(wb, send, "https://x.com", template="tpl", now=NOW)   # same window, rerun
    assert again["found"] == 0 and len(calls) == 1


def test_run_once_team_number_and_unmapped_funnel_skipped_not_claimed(wb):
    team = _mk(wb, "9300000002")
    popup = _mk(wb, "9300000003", product="marriage", variant="/en/marriage")   # out of scope: never even found
    sent = []
    n = winback.run_once(wb, lambda *a, **k: sent.append(a) or True, "https://x.com", template="t",
                         now=NOW, team_phones={"9300000002"})
    assert sent == [] and n["skipped"] == 1
    assert _status(wb, team) is None and _status(wb, popup) is None


def test_run_once_sender_declines_or_crashes_is_recorded(wb):
    a, b = _mk(wb, "9300000004"), _mk(wb, "9300000005")
    def send(phone, template, params, rid=None):
        if rid == b:
            raise RuntimeError("boom")
        return False
    n = winback.run_once(wb, send, "https://x.com", template="t", now=NOW)
    assert n["skipped"] == 1 and n["failed"] == 1 and n["sent"] == 0
    assert _status(wb, a) == "skipped" and _status(wb, b) == "failed"



# ---- audit round 1 fixes: each test below failed (or its mutation survived) before the fix ----
def _usr(conn, mobile, email=None, status=None):
    uid = db_v2.create_or_get_user(conn, "+91", mobile, email=email)
    if status:
        with conn.cursor() as c:
            c.execute("UPDATE users SET status=%s WHERE id=%s", (status, uid))
    return uid


def _rep(conn, uid, *, name="Asha Rao", created=INSIDE, pay_status="created", pay_user=None, rstatus="preview"):
    """report owned by uid + one payment row (stamped at `created`) under pay_user (default uid)."""
    rid = db_v2.create_report(conn, uid, "blueprint", None, variant="/en/life-blueprint", status=rstatus)
    if name:
        db_v2.add_subject(conn, rid, "self", name=name)
    kw = {"razorpay_payment_id": "pay_" + rid[-12:]} if pay_status == "captured" else {}
    db_v2.record_payment(conn, rid, pay_user or uid, 99900, razorpay_order_id="o_" + rid[-8:],
                         status=pay_status, **kw)
    with conn.cursor() as c:
        c.execute("UPDATE payments SET created_at=%s WHERE report_id=%s", (created, rid))
    conn.commit()
    return rid


def _sink():
    sent = []
    return sent, (lambda phone, template, params, rid=None: sent.append((phone, rid)) or True)


def test_person_who_paid_on_another_report_is_not_reminded(wb):
    u = _usr(wb, "9400000001")
    _rep(wb, u)                                           # abandoned
    _rep(wb, u, pay_status="captured", rstatus="paid")    # but paid on another report
    assert _ids(wb) == []


def test_one_person_two_abandoned_reports_gets_one_message_for_the_latest(wb):
    u = _usr(wb, "9400000002")
    _rep(wb, u, created=D(2026, 12, 8, 9, 35))
    later = _rep(wb, u, created=D(2026, 12, 8, 9, 41))
    sent, send = _sink()
    n = winback.run_once(wb, send, "https://x.com", template="t", now=NOW)
    assert sent == [("+919400000002", later)] and n["sent"] == 1


def test_robot_and_test_names_excluded_but_not_lookalikes(wb):
    for i, nm in enumerate(["Smoke Robot", "Test Customer", "Robot Z"]):
        _rep(wb, _usr(wb, f"94000001{i}0"), name=nm)
    ok = _rep(wb, _usr(wb, "9400000150"), name="Testa Rao")     # 'Testa' is not 'Test '
    assert _ids(wb) == [ok]


def test_team_email_is_skipped_and_not_claimed(wb):
    rid = _rep(wb, _usr(wb, "9400000003", email="Boss@Example.com"))
    sent, send = _sink()
    n = winback.run_once(wb, send, "https://x.com", template="t", now=NOW, team_emails={" boss@example.com"})
    assert sent == [] and n["skipped"] == 1 and _status(wb, rid) is None


def test_message_goes_to_the_report_owner_not_the_payment_rows_old_user(wb):
    old, owner = _usr(wb, "9400000004"), _usr(wb, "9400000005")
    _rep(wb, owner, pay_user=old)                         # number was corrected after the first order
    (row,) = winback.find_abandoned(wb, START, END)
    assert row["phone"] == "+919400000005"


def test_blocked_and_deleted_users_excluded(wb):
    _rep(wb, _usr(wb, "9400000006", status="blocked"))
    _rep(wb, _usr(wb, "9400000007", status="deleted"))
    assert _ids(wb) == []


def test_failed_and_refunded_payments_are_not_abandoned_checkouts(wb):
    _rep(wb, _usr(wb, "9400000008"), pay_status="failed")
    _rep(wb, _usr(wb, "9400000009"), pay_status="refunded")
    assert _ids(wb) == []


def test_report_with_newer_payment_activity_is_still_checking_out(wb):
    u = _usr(wb, "9400000010")
    rid = _rep(wb, u)                                     # created 09:40, inside the window
    db_v2.record_payment(wb, rid, u, 99900, razorpay_order_id="o_again_" + rid[-6:], status="created")
    with wb.cursor() as c:
        c.execute("UPDATE payments SET created_at=%s WHERE razorpay_order_id=%s", (D(2026, 12, 8, 9, 50), "o_again_" + rid[-6:]))
    wb.commit()
    assert _ids(wb) == []


def test_person_reminded_before_on_another_report_is_not_reminded_again(wb):
    u = _usr(wb, "9400000011")
    earlier = _rep(wb, u, created=D(2026, 12, 7, 9, 40))
    assert winback.claim(wb, earlier); wb.commit()
    _rep(wb, u)
    assert _ids(wb) == []


def test_run_once_flags_when_the_finder_hit_its_limit(wb):
    for i in range(3):
        _rep(wb, _usr(wb, f"94000002{i}0"))
    sent, send = _sink()
    assert winback.run_once(wb, send, "https://x.com", template="t", now=NOW, limit=2)["capped"] is True
    assert winback.run_once(wb, send, "https://x.com", template="t", now=NOW)["capped"] is False


def test_run_once_does_not_send_when_the_claim_is_lost(wb, monkeypatch):
    rid = _rep(wb, _usr(wb, "9400000012"))
    row = winback.find_abandoned(wb, START, END)[0]
    assert winback.claim(wb, rid); wb.commit()            # someone else claimed it after we listed it
    monkeypatch.setattr(winback, "find_abandoned", lambda *a, **k: [row])
    sent, send = _sink()
    n = winback.run_once(wb, send, "https://x.com", template="t", now=NOW)
    assert sent == [] and n["sent"] == 0


def test_claim_is_committed_before_the_send(wb):
    rid = _rep(wb, _usr(wb, "9400000013"))
    seen = []
    def send(phone, template, params, rid=None):
        other = db_v2.get_conn(wb.db)                     # a second connection sees only COMMITTED rows
        try:
            with other.cursor() as c:
                c.execute("SELECT status FROM winback_sent WHERE report_id=%s", (rid,))
                seen.append(c.fetchone())
        finally:
            other.close()
        return True
    winback.run_once(wb, send, "https://x.com", template="t", now=NOW)
    assert seen == [("claimed",)]


def test_team_match_uses_last_10_digits_not_9():
    assert not winback.is_team_or_test_number("+918000000001", team_phones={"9000000001"})
    assert winback.is_team_or_test_number("+919000000001", team_phones={"9000000001"})


def test_claim_once_and_mark(wb):
    rid = _mk(wb, "9100000014")
    assert winback.claim(wb, rid) is True
    assert winback.claim(wb, rid) is False
    winback.mark(wb, rid, "sent", "ok")
    wb.commit()
    with wb.cursor() as c:
        c.execute("SELECT status, note FROM winback_sent WHERE report_id=%s", (rid,))
        assert c.fetchone() == ("sent", "ok")
