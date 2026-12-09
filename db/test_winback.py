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
    ddl = re.sub(r"--[^\n]*", "", (Path(__file__).with_name("message_log.sql")).read_text())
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


def test_already_in_message_log_excluded(wb):
    rid = _mk(wb, "9100000005")
    assert winback.claim(wb, rid, "+919100000005")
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
        c.execute("SELECT status FROM message_log WHERE template='checkout_reminder' AND report_id=%s", (rid,))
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
    assert winback.claim(wb, earlier, "+919400000011"); wb.commit()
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
    assert winback.claim(wb, rid, "+919400000012"); wb.commit()   # someone else claimed it after we listed it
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
                c.execute("SELECT status FROM message_log WHERE template='checkout_reminder' AND report_id=%s", (rid,))
                seen.append(c.fetchone())
        finally:
            other.close()
        return True
    winback.run_once(wb, send, "https://x.com", template="t", now=NOW)
    assert seen == [("claimed",)]


def test_team_match_uses_last_10_digits_not_9():
    assert not winback.is_team_or_test_number("+918000000001", team_phones={"9000000001"})
    assert winback.is_team_or_test_number("+919000000001", team_phones={"9000000001"})



# ---- audit round 2 fixes ----
def test_reminder_dedupe_follows_the_person_not_the_reports_current_owner(wb):
    u1, u2 = _usr(wb, "9500000001"), _usr(wb, "9500000002")
    a = _rep(wb, u1, created=D(2026, 12, 7, 9, 40))
    assert winback.claim(wb, a, "+919500000001"); wb.commit()      # u1 was messaged about report A
    with wb.cursor() as c:                                          # report A later moves to u2
        c.execute("UPDATE reports SET user_id=%s WHERE id=%s", (u2, a)); wb.commit()
    rb = _rep(wb, u2)                                               # u2's own abandoned report: NOT suppressed
    rc = _rep(wb, u1, created=D(2026, 12, 8, 9, 42))                # u1 abandons again: already reminded
    assert _ids(wb) == [rb]


def test_same_mobile_with_another_country_code_is_the_same_person(wb):
    a = db_v2.create_or_get_user(wb, "+91", "9500000003")
    b = db_v2.create_or_get_user(wb, "+1", "9500000003")
    _rep(wb, a, created=D(2026, 12, 8, 9, 35))
    later = _rep(wb, b, created=D(2026, 12, 8, 9, 41))
    sent, send = _sink()
    assert winback.run_once(wb, send, "https://x.com", template="t", now=NOW)["sent"] == 1
    assert [r for _, r in sent] == [later]
    paid_u = db_v2.create_or_get_user(wb, "+44", "9500000004")
    _rep(wb, paid_u, pay_status="captured", rstatus="paid")
    other_cc = db_v2.create_or_get_user(wb, "+91", "9500000004")
    abandoned = _rep(wb, other_cc)                                  # same human paid under another cc
    assert abandoned not in [r["report_id"] for r in winback.find_abandoned(wb, START, END)]


def test_checkout_in_progress_on_another_report_blocks_the_reminder(wb):
    u = _usr(wb, "9500000005")
    _rep(wb, u)                                                     # abandoned in the window
    _rep(wb, u, created=END)                                        # another report, payment exactly AT window end
    assert _ids(wb) == []


def test_refunded_person_is_not_reminded(wb):
    u = _usr(wb, "9500000006")
    _rep(wb, u)
    _rep(wb, u, pay_status="refunded", created=D(2026, 12, 1, 9, 0))
    assert _ids(wb) == []


def test_partner_robot_name_does_not_hide_a_real_person_and_name_comes_from_self(wb):
    u = _usr(wb, "9500000007")
    rid = _rep(wb, u, name="Meera Shah")
    db_v2.add_subject(wb, rid, "partner", name="Test Case")        # compatibility partner
    wb.commit()
    (row,) = winback.find_abandoned(wb, START, END)
    assert row["report_id"] == rid and row["first_name"] == "Meera"


def test_robot_names_with_spaces_and_bare_words_are_excluded(wb):
    for i, nm in enumerate([" Test Raj", "Test", "Robot", "smoke", "TEST x"]):
        _rep(wb, _usr(wb, f"95000008{i}0"), name=nm)
    assert _ids(wb) == []


def test_cap_counts_people_after_dedupe_and_never_cuts_a_persons_newest_report(wb):
    a = _usr(wb, "9500000009")
    _rep(wb, a, created=D(2026, 12, 8, 9, 31)); _rep(wb, a, created=D(2026, 12, 8, 9, 32))
    newest = _rep(wb, a, created=D(2026, 12, 8, 9, 33))
    b = _rep(wb, _usr(wb, "9500000010"), created=D(2026, 12, 8, 9, 34))
    rows = winback.find_abandoned(wb, START, END, limit=2)
    assert [r["report_id"] for r in rows] == [newest, b] and not rows[0]["_capped"]   # exactly at the limit
    one = winback.find_abandoned(wb, START, END, limit=1)
    assert [r["report_id"] for r in one] == [newest] and one[0]["_capped"]


def test_a_person_who_pays_while_the_batch_is_sending_is_not_messaged(wb):
    first, second = _usr(wb, "9500000011"), _usr(wb, "9500000012")
    _rep(wb, first, created=D(2026, 12, 8, 9, 31))
    r2 = _rep(wb, second, created=D(2026, 12, 8, 9, 32))
    sent = []
    def send(phone, template, params, rid=None):
        sent.append(rid)
        with wb.cursor() as c:                                      # second person pays during the first send
            c.execute("UPDATE reports SET status='paid' WHERE id=%s", (r2,)); wb.commit()
        return True
    winback.run_once(wb, send, "https://x.com", template="t", now=NOW)
    assert r2 not in sent and _status(wb, r2) == "skipped"


def test_every_link_entry_builds_its_canonical_page_and_iq_default_works():
    for (product, variant), path in winback.LINKS.items():
        assert winback.build_link("https://x.com", product, variant, "en", "r1") == f"https://x.com{path}?rid=r1"
    assert winback.build_link("https://x.com", "iq_test", "direct", "en", "r1") == "https://x.com/en/iq-test?rid=r1"
    assert winback.build_link("https://x.com", "blueprint", "direct", "en", "r1") is None


def test_unmapped_funnel_is_skipped_not_claimed(wb, monkeypatch):
    rid = _rep(wb, _usr(wb, "9500000013"))
    row = dict(winback.find_abandoned(wb, START, END)[0], variant="/somewhere-else")
    monkeypatch.setattr(winback, "find_abandoned", lambda *a, **k: [row])
    sent, send = _sink()
    n = winback.run_once(wb, send, "https://x.com", template="t", now=NOW)
    assert sent == [] and n["skipped"] == 1 and _status(wb, rid) is None


def test_outcome_is_committed_and_a_long_error_does_not_break_the_log(wb):
    rid = _rep(wb, _usr(wb, "9500000014"))
    def send(phone, template, params, rid=None):
        raise RuntimeError("x" * 500)
    winback.run_once(wb, send, "https://x.com", template="t", now=NOW)
    other = db_v2.get_conn(wb.db)                                   # a second connection sees only committed rows
    try:
        with other.cursor() as c:
            c.execute("SELECT status, CHAR_LENGTH(note) FROM message_log WHERE template='checkout_reminder' AND report_id=%s", (rid,))
            status, n = c.fetchone()
    finally:
        other.close()
    assert status == "failed" and 0 < n <= 200


def test_missing_name_falls_back_to_ji(wb):
    _rep(wb, _usr(wb, "9500000015"), name=None)
    sent, params = [], []
    winback.run_once(wb, lambda phone, t, p, rid=None: params.append(p) or True, "https://x.com", template="t", now=NOW)
    assert params[0][0] == "ji"



# ---- generic message_log: other templates share the table without blocking the reminder ----
def test_a_different_template_for_the_same_person_does_not_block_the_reminder(wb):
    u = _usr(wb, "9600000001")
    rid = _rep(wb, u)
    with wb.cursor() as c:      # e.g. a 'report_delivered' row written later by another job
        c.execute("INSERT INTO message_log(dedupe_key, template, phone10, report_id, status) "
                  "VALUES('report_delivered:rep_x','report_delivered','9600000001','rep_x','sent')")
    wb.commit()
    assert _ids(wb) == [rid]


def test_the_lock_is_per_person_and_the_row_records_what_was_sent(wb):
    r1, r2 = _rep(wb, _usr(wb, "9600000002")), _rep(wb, _usr(wb, "9600000003"))
    assert winback.claim(wb, r1, "+919600000002") is True
    assert winback.claim(wb, r2, "+91 96000 00002") is False          # same person, other report/format
    wb.commit()
    with wb.cursor() as c:
        c.execute("SELECT dedupe_key, template, phone10, report_id, status FROM message_log")
        assert c.fetchall() == (("checkout_reminder:9600000002", "checkout_reminder", "9600000002", r1, "claimed"),)



# ---- audit round 3 ----
def test_mark_changes_only_the_row_of_the_person_it_was_claimed_for(wb):
    a_id = _rep(wb, _usr(wb, "9700000001"), created=D(2026, 12, 7, 9, 40))
    assert winback.claim(wb, a_id, "+919700000001"); winback.mark(wb, "+919700000001", "sent", "ok"); wb.commit()
    with wb.cursor() as c:                                   # the same report is later re-owned by someone else
        c.execute("UPDATE reports SET user_id=%s WHERE id=%s", (_usr(wb, "9700000002"), a_id)); wb.commit()
    assert winback.claim(wb, a_id, "+919700000002")          # B abandons it again and is reminded
    winback.mark(wb, "+919700000002", "skipped", "sender declined"); wb.commit()
    with wb.cursor() as c:
        c.execute("SELECT dedupe_key, status, note FROM message_log WHERE report_id=%s ORDER BY dedupe_key", (a_id,))
        assert c.fetchall() == (("checkout_reminder:9700000001", "sent", "ok"),
                                ("checkout_reminder:9700000002", "skipped", "sender declined"))


def test_a_number_with_no_digits_is_never_claimed(wb):
    rid = _rep(wb, _usr(wb, "9700000003"))
    assert winback.claim(wb, rid, "") is False and winback.claim(wb, rid, "n/a") is False
    with wb.cursor() as c:
        c.execute("SELECT COUNT(*) FROM message_log"); assert c.fetchone()[0] == 0



# ---- audit round 3: collation safety ----
def test_finder_still_runs_when_message_log_has_a_different_collation_than_users(wb):
    """The owner's CREATE TABLE takes the database default collation; if that differs from the one
    users was built with, an equality between the two text columns raises MySQL error 1267."""
    with wb.cursor() as c:
        c.execute("SELECT COLLATION_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() "
                  "AND TABLE_NAME='users' AND COLUMN_NAME='mobile'")
        users_coll = c.fetchone()[0]
        other = "utf8mb4_unicode_ci" if users_coll != "utf8mb4_unicode_ci" else "utf8mb4_general_ci"
        c.execute(f"ALTER TABLE message_log CONVERT TO CHARACTER SET utf8mb4 COLLATE {other}")
    rid = _rep(wb, _usr(wb, "9800000001"))
    assert _ids(wb) == [rid]



# ---- audit round 3: test gaps found by mutation ----
@pytest.mark.parametrize("paid_status", ["captured", "refunded"])
def test_paid_check_before_send_sees_a_payment_on_ANOTHER_report(wb, paid_status):
    first, second = _usr(wb, "9800000020"), _usr(wb, "9800000021")
    _rep(wb, first, created=D(2026, 12, 8, 9, 31))
    r2 = _rep(wb, second, created=D(2026, 12, 8, 9, 32))
    sent = []
    def send(phone, template, params, rid=None):
        sent.append(rid)
        other_report = _rep(wb, second, pay_status=paid_status, created=D(2026, 12, 8, 9, 59))  # pays elsewhere meanwhile
        return True
    n = winback.run_once(wb, send, "https://x.com", template="t", now=NOW)
    assert r2 not in sent and n["skipped"] == 1 and n["sent"] == 1
    assert _status(wb, r2) == "skipped"


def test_paid_check_matches_the_last_10_digits_not_9(wb):
    a, b = _usr(wb, "9800000030"), _usr(wb, "8800000030")        # same last 9 digits, different person
    _rep(wb, a, created=D(2026, 12, 8, 9, 31))
    rb = _rep(wb, b, created=D(2026, 12, 8, 9, 32))
    sent = []
    def send(phone, template, params, rid=None):
        sent.append(rid)
        _rep(wb, a, pay_status="captured", created=D(2026, 12, 8, 9, 59))   # a pays; b is someone else
        return True
    winback.run_once(wb, send, "https://x.com", template="t", now=NOW)
    assert rb in sent


def test_paid_skip_is_durable_counted_and_noted(wb):
    first, second = _usr(wb, "9800000040"), _usr(wb, "9800000041")
    _rep(wb, first, created=D(2026, 12, 8, 9, 31))
    r2 = _rep(wb, second, created=D(2026, 12, 8, 9, 32))
    def send(phone, template, params, rid=None):
        with wb.cursor() as c:
            c.execute("UPDATE reports SET status='paid' WHERE id=%s", (r2,)); wb.commit()
        return True
    n = winback.run_once(wb, send, "https://x.com", template="t", now=NOW)
    other = db_v2.get_conn(wb.db)                                   # only COMMITTED rows are visible here
    try:
        with other.cursor() as c:
            c.execute("SELECT status, note FROM message_log WHERE report_id=%s", (r2,))
            assert c.fetchone() == ("skipped", "paid")
    finally:
        other.close()
    assert n["skipped"] == 1


def test_declined_send_records_why(wb):
    rid = _rep(wb, _usr(wb, "9800000050"))
    winback.run_once(wb, lambda *a, **k: False, "https://x.com", template="t", now=NOW)
    with wb.cursor() as c:
        c.execute("SELECT status, note FROM message_log WHERE report_id=%s", (rid,))
        assert c.fetchone() == ("skipped", "sender declined")


def test_capped_flag_is_on_every_returned_person_and_ties_pick_a_fixed_report(wb):
    for i in range(3):
        _rep(wb, _usr(wb, f"98000006{i}0"))
    rows = winback.find_abandoned(wb, START, END, limit=2)
    assert len(rows) == 2 and all(r["_capped"] for r in rows)
    u = _usr(wb, "9800000070")
    ids = [_rep(wb, u, created=D(2026, 12, 8, 9, 40)) for _ in range(2)]   # identical created_at
    (row,) = [r for r in winback.find_abandoned(wb, START, END) if r["phone"] == "+919800000070"]
    with wb.cursor() as c:                                          # the DB's own id order (case-insensitive)
        c.execute("SELECT id FROM reports WHERE id IN (%s,%s) ORDER BY id DESC LIMIT 1", ids)
        assert row["report_id"] == c.fetchone()[0]


def test_first_name_comes_from_self_even_if_the_partner_sorts_first(wb):
    rid = _rep(wb, _usr(wb, "9800000080"), name="Zoya Khan")
    db_v2.add_subject(wb, rid, "partner", name="Anil Kumar"); wb.commit()
    (row,) = winback.find_abandoned(wb, START, END)
    assert row["first_name"] == "Zoya"


def test_robot_name_with_surrounding_spaces_is_excluded(wb):
    _rep(wb, _usr(wb, "9800000090"), name="  Test  ")
    _rep(wb, _usr(wb, "9800000091"), name="  Smoke Robot ")
    assert _ids(wb) == []


def test_links_point_at_real_routes_and_the_js_product_map_agrees():
    root = Path(__file__).resolve().parent.parent
    api_src = (root / "api.py").read_text()
    for path in set(winback.LINKS.values()) | set(winback.DEFAULT_PATH.values()):
        assert re.search(r'@app\.get\(\s*"%s"' % re.escape(path), api_src), f"no route for {path}"
    js = (root / "static" / "ax-restore.js").read_text()
    block = js[js.index("var PRODUCT"):js.index("};", js.index("var PRODUCT"))]
    in_js = dict(re.findall(r"'(/[a-z0-9/-]+)'\s*:\s*'([a-z_0-9]+)'", block))
    expected = {path: product for (product, _), path in winback.LINKS.items()}
    assert in_js == expected


def test_claim_once_and_mark(wb):
    rid = _mk(wb, "9100000014")
    assert winback.claim(wb, rid, "+919100000014") is True
    assert winback.claim(wb, rid, "+919100000014") is False
    winback.mark(wb, "+919100000014", "sent", "ok")
    wb.commit()
    with wb.cursor() as c:
        c.execute("SELECT status, note FROM message_log WHERE template='checkout_reminder' AND report_id=%s", (rid,))
        assert c.fetchone() == ("sent", "ok")
