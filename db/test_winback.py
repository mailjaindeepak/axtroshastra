"""winback.py: abandoned-checkout and abandoned-lead messages. Pure tests run anywhere; tests that
take `wb` need the MySQL schema from db/conftest.py. Phone numbers are unique across the whole suite."""
import re
from datetime import datetime as D, timedelta
from pathlib import Path

import pytest

import db_v2
import winback
from winback import CHECKOUT, LEAD, SendError

NOW = D(2026, 12, 8, 10, 0)               # the DB clock; the newest slot is [9:30, 9:45)
DAY = D(2026, 12, 8, 6, 0)                # UTC = 11:30 am IST, not quiet
INSIDE = D(2026, 12, 8, 9, 40)
OK_CONSENT = winback.CONSENT_VERSIONS[0]
BP = "/en/life-blueprint"


# ---------------------------------------------------------------- pure -----
def test_a_ten_oclock_run_covers_events_up_to_quarter_to():
    assert winback.window(NOW) == (D(2026, 12, 7, 10, 0), D(2026, 12, 8, 9, 45))
    assert winback.window_end(D(2026, 12, 8, 10, 14, 59)) == D(2026, 12, 8, 9, 45)
    assert winback.window_end(D(2026, 12, 8, 10, 15)) == D(2026, 12, 8, 10, 0)
    assert winback.window_end(D(2026, 12, 9, 0, 5)) == D(2026, 12, 8, 23, 45)


@pytest.mark.parametrize("utc,quiet", [
    (D(2026, 12, 8, 15, 29), False), (D(2026, 12, 8, 15, 30), True),     # 8:59 pm / 9:00 pm IST
    (D(2026, 12, 8, 20, 0), True),                                       # 1:30 am IST
    (D(2026, 12, 8, 3, 29), True), (D(2026, 12, 8, 3, 30), False)])      # 8:59 am / 9:00 am IST
def test_quiet_hours_are_9pm_to_9am_ist(utc, quiet):
    assert winback.is_quiet(utc) is quiet


def test_links():
    for (product, variant), path in winback.LINKS.items():
        got = winback.build_path(product, variant, "r1")
        assert got == (path.format(rid="r1") if "{rid}" in path else path + "?rid=r1")
        assert product in winback.PRODUCT_NAMES
    assert winback.build_path("numerology_mulank", "/en/numerology", "r1") == "/en/numerology/preview/r1"
    assert winback.build_path("iq_test", "direct", "r1") == "/en/iq-test?rid=r1"
    assert winback.build_path("blueprint", "direct", "r1") is None


def test_links_point_at_real_routes_restorable_pages_and_the_js_product_map_agrees():
    root = Path(__file__).resolve().parent.parent
    routes = (root / "api.py").read_text(encoding="utf-8") + (root / "mulank_routes.py").read_text(encoding="utf-8")
    for path in set(winback.LINKS.values()) | set(winback.DEFAULT_PATH.values()):
        assert re.search(r'\.get\(\s*"%s"' % re.escape(path), routes), f"no route for {path}"
    js = (root / "static" / "ax-restore.js").read_text(encoding="utf-8")
    block = js[js.index("var PRODUCT"):js.index("};", js.index("var PRODUCT"))]
    in_js = dict(re.findall(r"'(/[a-z0-9/-]+)'\s*:\s*'([a-z_0-9]+)'", block))
    assert in_js == {path: product for (product, _), path in winback.LINKS.items() if "{rid}" not in path}


def test_consent_versions_match_what_the_forms_store():
    root = Path(__file__).resolve().parent.parent
    read = lambda f: (root / f).read_text(encoding="utf-8")
    assert 'b.consent_v="%s"' % winback.CONSENT_VERSIONS[0] in read("api.py")
    assert "consent_v: '%s'" % winback.CONSENT_VERSIONS[0] in read("pages/iq-test.html")
    assert "consent_v:'%s'" % winback.CONSENT_VERSIONS[1] in read("pages/numerology.html")
    assert 'CONSENT_V_WA = "%s"' % winback.CONSENT_VERSIONS[1] in read("mulank_routes.py")


def test_team_numbers_match_on_the_last_10_digits(monkeypatch):
    monkeypatch.setenv("WINBACK_BLOCKLIST", "+91 98000 00001, ")
    assert winback.is_team_or_test_number("+919800000001")
    assert winback.is_team_or_test_number("+919000000001", team_phones={"9000000001"})
    assert not winback.is_team_or_test_number("+918000000001", team_phones={"9000000001"})
    assert not winback.is_team_or_test_number("")


def test_mask():
    assert winback.mask("+919812345678") == "******5678"


@pytest.mark.parametrize("typed,shown", [
    ("Asha", "Asha"), ("आशीष", "आशीष"), ("D'Souza", "D'Souza"), ("A. Rao", "A"), ("Anne-Marie", "Anne-Marie"),
    (None, "there"), ("", "there"), ("...", "there"), ("'", "there"), ("http://evil.example/x", "there"),
    ("evil.com", "there"), ("9876543210", "there"), ("x" * 26, "there")])
def test_only_a_plain_name_is_ever_put_in_a_message(typed, shown):
    assert winback.greeting(typed) == shown


# --------------------------------------------------------------- helpers ---
@pytest.fixture()
def wb(conn):
    winback.ensure_table(conn)
    return conn


def _usr(conn, mobile, *, cc="+91", email=None, status=None):
    uid = db_v2.create_or_get_user(conn, cc, mobile, email=email)
    if status:
        with conn.cursor() as c:
            c.execute("UPDATE users SET status=%s WHERE id=%s", (status, uid))
    return uid


def _rep(conn, uid, *, at=INSIDE, name="Asha Rao", pay=None, pay_at=None, rstatus="preview",
         product="blueprint", variant=BP, consent=OK_CONSENT):
    """A report made at `at`; pay = status of one payment row stamped `pay_at` (default `at`)."""
    rid = db_v2.create_report(conn, uid, product, {"meta": {"consent_v": consent}}, variant=variant, status=rstatus)
    if name:
        db_v2.add_subject(conn, rid, "self", name=name)
    with conn.cursor() as c:
        c.execute("UPDATE reports SET created_at=%s WHERE id=%s", (at, rid))
    if pay:
        _pay(conn, rid, uid, pay, pay_at or at)
    conn.commit()
    return rid


def _pay(conn, rid, uid, status="created", at=INSIDE):
    with conn.cursor() as c:
        c.execute("SELECT COUNT(*) FROM payments WHERE report_id=%s", (rid,))
        n = c.fetchone()[0]
        kw = {"razorpay_payment_id": f"pay_{rid[-12:]}_{n}"} if status == "captured" else {}
        pid = db_v2.record_payment(conn, rid, uid, 99900, razorpay_order_id=f"o_{rid[-8:]}_{n}", status=status, **kw)
        c.execute("UPDATE payments SET created_at=%s WHERE id=%s", (at, pid))
    conn.commit()


def _lead(conn, mobile, **kw):
    return _rep(conn, _usr(conn, mobile), **kw)


def _checkout(conn, mobile, **kw):
    return _rep(conn, _usr(conn, mobile), pay="created", **kw)


def _ids(conn, flow, now=NOW, limit=100):
    return [r["report_id"] for r in winback.find(conn, flow, *winback.window(now), now, limit=limit)]


def _run(conn, flow, send=None, now=NOW, utc=DAY, **kw):
    sent = []
    def ok(phone, params, path, rid=None):
        sent.append((phone, params, path, rid)); return "msg1"
    return winback.run_once(conn, flow, send or ok, now=now, utc_now=utc, **kw), sent


def _row(conn, rid, flow):
    with conn.cursor() as c:
        c.execute("SELECT status, attempts, note FROM message_log WHERE template=%s AND report_id=%s", (flow, rid))
        return c.fetchone()


BOTH = pytest.mark.parametrize("flow,make", [(CHECKOUT, _checkout), (LEAD, _lead)], ids=["checkout", "lead"])


# ----------------------------------------------------- who is in each flow ---
def test_checkout_and_lead_never_pick_the_same_person(wb):
    c, l = _checkout(wb, "9100000001"), _lead(wb, "9100000002")
    assert _ids(wb, CHECKOUT) == [c] and _ids(wb, LEAD) == [l]


def test_person_with_a_checkout_on_another_report_gets_only_the_checkout_message(wb):
    u = _usr(wb, "9100000003")
    _rep(wb, u)
    c = _rep(wb, u, pay="created")
    assert _ids(wb, CHECKOUT) == [c] and _ids(wb, LEAD) == []


def test_a_checkout_too_new_to_message_still_blocks_the_lead_message(wb):
    u = _usr(wb, "9100000004")
    _rep(wb, u, at=D(2026, 12, 8, 9, 35), pay="created", pay_at=D(2026, 12, 8, 9, 58))
    assert _ids(wb, CHECKOUT) == [] and _ids(wb, LEAD) == []


@BOTH
def test_window_edges(wb, flow, make):
    too_new = make(wb, "9100000010", at=D(2026, 12, 8, 9, 45))
    newest = make(wb, "9100000011", at=D(2026, 12, 8, 9, 44, 59))
    oldest = make(wb, "9100000012", at=D(2026, 12, 7, 10, 0))
    too_old = make(wb, "9100000013", at=D(2026, 12, 7, 9, 59, 59))
    assert _ids(wb, flow) == [oldest, newest]
    assert too_new not in _ids(wb, flow) and too_old not in _ids(wb, flow)


@BOTH
@pytest.mark.parametrize("status", ["captured", "refunded"])
def test_anyone_who_ever_bought_is_excluded_even_under_another_country_code(wb, flow, make, status):
    make(wb, "9100000020")
    _rep(wb, _usr(wb, "9100000020", cc="+44"), pay=status, at=D(2026, 11, 1, 9, 0), rstatus="paid")
    assert _ids(wb, flow) == []


@BOTH
def test_a_buyer_who_gave_this_number_only_to_razorpay_is_excluded(wb, flow, make):
    make(wb, "9100000022")
    rid = _rep(wb, _usr(wb, "9100000023"), pay="captured", at=D(2026, 11, 1, 9, 0), rstatus="paid")
    with wb.cursor() as c:
        c.execute("UPDATE payments SET payment_contact='+919100000022' WHERE report_id=%s", (rid,))
    wb.commit()
    assert _ids(wb, flow) == []


@BOTH
def test_paid_report_without_a_payment_row_is_excluded(wb, flow, make):
    make(wb, "9100000021")
    _lead(wb, "9100000021", rstatus="paid", at=D(2026, 11, 1, 9, 0))      # free pass / demo unlock
    assert _ids(wb, flow) == []


@BOTH
def test_no_phone_blocked_deleted_and_test_names_are_excluded(wb, flow, make):
    make(wb, "")
    for i, st in enumerate(("blocked", "deleted")):
        make(wb, f"91000000{30 + i}")
        _usr(wb, f"91000000{30 + i}", status=st)
    for i, nm in enumerate(["Smoke Robot", " Test Raj", "Test", "robot", "TEST x"]):
        make(wb, f"91000000{40 + i}", name=nm)
    wb.commit()
    ok = make(wb, "9100000050", name="Testa Rao")
    assert _ids(wb, flow) == [ok]


def test_report_without_a_user_is_never_a_lead(wb):
    _rep(wb, None)
    assert _ids(wb, LEAD) == []


@BOTH
@pytest.mark.parametrize("consent", [None, "2026-09", "2026-11-mulank"])
def test_people_who_saw_an_older_consent_text_are_excluded(wb, flow, make, consent):
    make(wb, "9100000051", consent=consent)
    assert _ids(wb, flow) == []


def test_main_products_are_in_scope_and_others_are_not(wb):
    ok = [_lead(wb, f"91000000{60 + i}", product=p, variant=v) for i, (p, v) in enumerate([
        ("marriage", "/en/marriage-v2"), ("career_intelligence", "/en/career-intelligence"), ("blueprint", BP),
        ("annual_report", "/en/annual-report"), ("numerology_mulank", "/en/numerology"), ("iq_test", "direct")])]
    _lead(wb, "9100000070", product="diwali", variant="/en/diwali")
    _lead(wb, "9100000071", product="marriage", variant="/en/marriage-v4")
    assert sorted(_ids(wb, LEAD)) == sorted(ok)


def test_failed_payment_is_not_an_open_checkout(wb):
    _rep(wb, _usr(wb, "9100000072"), pay="failed")
    assert _ids(wb, CHECKOUT) == [] and _ids(wb, LEAD) == []


@pytest.mark.parametrize("same_report", [True, False])
def test_someone_still_checking_out_is_left_alone(wb, same_report):
    u = _usr(wb, "9100000073")
    rid = _rep(wb, u, pay="created")
    if same_report:
        _pay(wb, rid, u, at=D(2026, 12, 8, 9, 50))
    else:
        _rep(wb, u, pay="created", at=D(2026, 12, 8, 9, 45))
    assert _ids(wb, CHECKOUT) == []


def test_a_newer_form_postpones_the_lead_message(wb):
    u = _usr(wb, "9100000074")
    _rep(wb, u)
    newer = _rep(wb, u, at=D(2026, 12, 8, 9, 50))
    assert _ids(wb, LEAD) == []
    assert _ids(wb, LEAD, now=NOW + timedelta(minutes=15)) == [newer]


@BOTH
def test_one_person_one_message_for_their_latest_report(wb, flow, make):
    make(wb, "9100000075", at=D(2026, 12, 8, 9, 31))
    later = make(wb, "9100000075", at=D(2026, 12, 8, 9, 33))
    n, sent = _run(wb, flow)
    assert n["sent"] == 1 and [s[3] for s in sent] == [later]


def test_number_and_name_come_from_the_report_owner(wb):
    old, owner = _usr(wb, "9100000076"), _usr(wb, "9100000077")
    rid = _rep(wb, owner, name="Zoya Khan")
    db_v2.add_subject(wb, rid, "partner", name="Anil Kumar")
    _pay(wb, rid, old)
    (r,) = winback.find(wb, CHECKOUT, *winback.window(NOW), NOW)
    assert r["phone"] == "+919100000077" and r["first_name"] == "Zoya"


# ------------------------------------------------------------- run_once ----
@BOTH
def test_sends_once_and_never_again(wb, flow, make):
    rid = make(wb, "9200000001")
    n, sent = _run(wb, flow)
    assert (n["found"], n["sent"], n["failed"]) == (1, 1, 0)
    assert sent == [("+919200000001", ["Asha", "Life Blueprint"], f"en/life-blueprint?rid={rid}", rid)]
    assert _row(wb, rid, flow)[0] == "sent"
    assert _run(wb, flow)[1] == []
    make(wb, "9200000001", at=NOW + timedelta(days=20, minutes=-20))     # a new report weeks later
    assert _run(wb, flow, now=NOW + timedelta(days=20))[1] == []


@BOTH
def test_quiet_hours_hold_the_message_until_morning(wb, flow, make):
    rid = make(wb, "9200000002", at=D(2026, 12, 8, 2, 0))
    n, sent = _run(wb, flow, now=D(2026, 12, 8, 3, 0), utc=D(2026, 12, 8, 18, 0))      # 11:30 pm IST
    assert n["quiet"] and sent == [] and _row(wb, rid, flow) is None
    assert [s[3] for s in _run(wb, flow, now=D(2026, 12, 8, 13, 0))[1]] == [rid]


@BOTH
def test_a_slot_missed_by_a_restart_is_still_handled(wb, flow, make):
    rid = make(wb, "9200000003", at=D(2026, 12, 8, 5, 0))
    assert [s[3] for s in _run(wb, flow)[1]] == [rid]


@BOTH
def test_team_phone_email_and_blocklist_are_skipped_and_do_not_use_up_the_cap(wb, flow, make, monkeypatch):
    monkeypatch.setenv("WINBACK_BLOCKLIST", "9200000006")
    _usr(wb, "9200000005", email="Boss@Example.com")
    early = D(2026, 12, 8, 9, 30)
    for m in ("9200000004", "9200000005", "9200000006"):
        make(wb, m, at=early)
    ok = make(wb, "9200000007")
    n, sent = _run(wb, flow, team_phones={"9200000004"}, team_emails={" boss@example.com"}, limit=1)
    assert [s[3] for s in sent] == [ok] and n["skipped"] == 3 and n["capped"] is False


@BOTH
def test_cap_leaves_the_rest_for_the_next_run(wb, flow, make):
    ids = [make(wb, f"92000001{i:02d}", at=D(2026, 12, 8, 9, 30 + i)) for i in range(3)]
    n, sent = _run(wb, flow, limit=2)
    assert [s[3] for s in sent] == ids[:2] and n["capped"] is True
    n, sent = _run(wb, flow, limit=2)
    assert [s[3] for s in sent] == ids[2:] and n["capped"] is False


@BOTH
@pytest.mark.parametrize("how", ["captured", "refunded", "report_paid"])
def test_a_person_who_pays_while_the_batch_is_sending_is_not_messaged(wb, flow, make, how):
    make(wb, "9200000201", at=D(2026, 12, 8, 9, 31))
    r2 = make(wb, "9200000202", at=D(2026, 12, 8, 9, 32))
    sent = []
    def send(phone, params, path, rid=None):
        sent.append(rid)
        if how == "report_paid":
            with wb.cursor() as c:
                c.execute("UPDATE reports SET status='paid' WHERE id=%s", (r2,))
            wb.commit()
        else:
            _rep(wb, _usr(wb, "9200000202"), pay=how, at=D(2026, 12, 8, 9, 59))      # pays on another report
        return "m"
    n, _ = _run(wb, flow, send)
    assert r2 not in sent and (n["sent"], n["skipped"]) == (1, 1)
    assert _row(wb, r2, flow) == ("skipped", 3, "paid")


def test_a_lead_who_starts_checkout_while_the_batch_is_sending_is_left_to_the_checkout_message(wb):
    _lead(wb, "9200000203", at=D(2026, 12, 8, 9, 31))
    r2 = _lead(wb, "9200000204", at=D(2026, 12, 8, 9, 32))
    sent = []
    def send(phone, params, path, rid=None):
        sent.append(rid)
        _pay(wb, r2, _usr(wb, "9200000204"), at=D(2026, 12, 8, 10, 0))
        return "m"
    _run(wb, LEAD, send)
    assert r2 not in sent and _row(wb, r2, LEAD)[2] == "checkout started"
    later = NOW + timedelta(minutes=30)
    assert _ids(wb, CHECKOUT, now=later) == [r2]          # nothing was sent, so no 24-hour wait


def test_checkout_message_waits_24_hours_after_a_lead_message(wb):
    u = _usr(wb, "9200000205")
    rid = _rep(wb, u)
    assert _run(wb, LEAD)[0]["sent"] == 1
    _pay(wb, rid, u, at=NOW + timedelta(hours=1))
    assert _ids(wb, CHECKOUT, now=NOW + timedelta(hours=23)) == []
    assert _ids(wb, CHECKOUT, now=NOW + timedelta(hours=24)) == [rid]


@pytest.mark.parametrize("lead_outcome", ["sent", "unknown"])
@pytest.mark.parametrize("lead_at,checkout_at,first_free_run,utc", [
    # tapped Pay 5 minutes after the message: both clocks run out together
    (D(2026, 12, 8, 10, 0, 20), D(2026, 12, 8, 10, 5), D(2026, 12, 9, 10, 15, 10), D(2026, 12, 9, 6, 0)),
    # the wait ends inside quiet hours, so it goes out the morning after
    (D(2026, 12, 8, 20, 45, 20), D(2026, 12, 8, 21, 0), D(2026, 12, 10, 9, 0, 5), D(2026, 12, 10, 3, 30))])
def test_checkout_soon_after_a_lead_message_is_still_reminded(wb, lead_outcome, lead_at, checkout_at, first_free_run, utc):
    u = _usr(wb, "9200000207")
    rid = _rep(wb, u, at=lead_at - timedelta(minutes=20))
    def unknown(*a, **k):
        raise TimeoutError()
    _run(wb, LEAD, unknown if lead_outcome == "unknown" else None, now=lead_at)
    assert _row(wb, rid, LEAD)[:2] == (("sent", 3) if lead_outcome == "sent" else ("failed", 3))
    _pay(wb, rid, u, at=checkout_at)
    assert _ids(wb, CHECKOUT, now=lead_at + timedelta(hours=23, minutes=59)) == []
    n, sent = _run(wb, CHECKOUT, now=first_free_run, utc=utc)
    assert [s[3] for s in sent] == [rid]
    assert _run(wb, CHECKOUT, now=first_free_run + timedelta(minutes=15), utc=utc)[1] == []


def test_the_longer_age_limit_is_only_for_people_who_had_to_wait(wb):
    _checkout(wb, "9200000208", at=NOW - timedelta(hours=30))
    u = _usr(wb, "9200000209")                                    # message came AFTER this checkout
    _rep(wb, u, pay="created", at=NOW - timedelta(hours=40))
    assert winback.claim(wb, LEAD, "r", "+919200000209", NOW - timedelta(hours=26)); wb.commit()
    v = _usr(wb, "9200000210")                                    # waited, but that was over a day ago
    assert winback.claim(wb, LEAD, "r", "+919200000210", NOW - timedelta(hours=49)); wb.commit()
    _rep(wb, v, pay="created", at=NOW - timedelta(hours=47))
    assert _ids(wb, CHECKOUT) == []


def test_compatibility_uses_no_name(wb):
    _lead(wb, "9200000211", product="milan", variant="/en/compatibility", name="Priya Shah")
    assert _run(wb, LEAD)[1][0][1] == ["there", "Kundli Milan"]


def test_missing_name_becomes_there(wb):
    _lead(wb, "9200000206", name=None)
    assert _run(wb, LEAD)[1][0][1][0] == "there"


# -------------------------------------------------- claims and failures ----
def test_only_one_of_two_runs_can_claim_a_person(wb):
    rid = _lead(wb, "9300000001")
    other = db_v2.get_conn(wb.db)
    try:
        assert winback.claim(wb, LEAD, rid, "+919300000001", NOW)
        wb.commit()
        assert not winback.claim(other, LEAD, rid, "+91 93000 00001", NOW)
        assert winback.claim(other, CHECKOUT, rid, "+919300000001", NOW)      # the two messages are separate
        other.commit()
    finally:
        other.close()


def test_number_without_digits_is_never_claimed(wb):
    assert winback.claim(wb, LEAD, "r", "", NOW) is False and winback.claim(wb, LEAD, "r", "n/a", NOW) is False


def test_lost_claim_means_no_send(wb, monkeypatch):
    rid = _lead(wb, "9300000002")
    people = winback.targets(wb, LEAD, NOW)
    assert winback.claim(wb, LEAD, rid, "+919300000002", NOW); wb.commit()
    monkeypatch.setattr(winback, "targets", lambda *a, **k: people)
    n, sent = _run(wb, LEAD)
    assert sent == [] and n["sent"] == 0


def test_claim_is_saved_before_the_send(wb):
    rid = _lead(wb, "9300000003")
    seen = []
    def send(phone, params, path, rid=None):
        other = db_v2.get_conn(wb.db)                     # sees only committed rows
        try:
            seen.append(_row(other, rid, LEAD)[0])
        finally:
            other.close()
        return "m"
    _run(wb, LEAD, send)
    assert seen == ["claimed"]


def test_clear_rejection_is_retried_at_most_three_times(wb):
    rid = _lead(wb, "9300000004")
    tries = []
    def send(*a, **k):
        tries.append(1)
        raise SendError("http_500", retry=True)
    _run(wb, LEAD, send)
    assert _row(wb, rid, LEAD) == ("failed", 1, "http_500")
    _run(wb, LEAD, send, now=NOW + timedelta(minutes=5))          # too soon
    assert len(tries) == 1
    for i in range(1, 6):
        _run(wb, LEAD, send, now=NOW + timedelta(minutes=15 * i))
    assert len(tries) == 3 and _row(wb, rid, LEAD)[:2] == ("failed", 3)


def test_a_retry_that_works_is_recorded_as_sent(wb):
    rid = _lead(wb, "9300000005")
    def bad(*a, **k):
        raise SendError("http_500", retry=True)
    _run(wb, LEAD, bad)
    assert _run(wb, LEAD, now=NOW + timedelta(minutes=15))[0]["sent"] == 1
    assert _row(wb, rid, LEAD)[0] == "sent"


@pytest.mark.parametrize("exc", [SendError("opted out"), RuntimeError("boom"), TimeoutError()])
def test_final_and_unknown_failures_are_never_retried(wb, exc):
    rid = _lead(wb, "9300000006")
    def send(*a, **k):
        raise exc
    assert _run(wb, LEAD, send)[0]["failed"] == 1
    assert _row(wb, rid, LEAD)[0] == "failed"
    assert _run(wb, LEAD, now=NOW + timedelta(hours=1))[1] == []


def test_an_account_problem_stops_the_run_after_one_person(wb):
    _lead(wb, "9300000007", at=D(2026, 12, 8, 9, 31))
    r2 = _lead(wb, "9300000008", at=D(2026, 12, 8, 9, 32))
    def send(*a, **k):
        raise SendError("http_402", retry=True, stop=True)
    n, _ = _run(wb, LEAD, send)
    assert n["failed"] == 1 and n["stopped"] and _row(wb, r2, LEAD) is None


def test_running_out_of_credits_does_not_use_up_anyones_tries(wb):
    rid = _lead(wb, "9300000014")
    def send(*a, **k):
        raise SendError("http_402", retry=True, stop=True, free=True)
    for i in range(5):
        assert _run(wb, LEAD, send, now=NOW + timedelta(minutes=15 * i))[0]["failed"] == 1
    assert _run(wb, LEAD, now=NOW + timedelta(hours=2))[0]["sent"] == 1 and _row(wb, rid, LEAD)[0] == "sent"


def test_an_outage_stops_the_run_so_only_one_person_is_lost(wb):
    _lead(wb, "9300000015", at=D(2026, 12, 8, 9, 31))
    r2 = _lead(wb, "9300000016", at=D(2026, 12, 8, 9, 32))
    def send(*a, **k):
        raise TimeoutError()
    assert _run(wb, LEAD, send)[0]["failed"] == 1 and _row(wb, r2, LEAD) is None


def test_a_claim_left_by_a_crash_is_never_resent_and_is_listed_as_a_problem(wb):
    rid = _lead(wb, "9300000009")
    assert winback.claim(wb, LEAD, rid, "+919300000009", NOW); wb.commit()
    assert _run(wb, LEAD, now=NOW + timedelta(hours=2))[1] == []
    (p,) = winback.recent_problems(wb)
    assert p["status"] == "claimed" and p["phone"] == "******0009" and "9300000009" not in str(p)
    assert winback.totals(wb) == {"lead_reminder:claimed": 1}


def test_long_error_text_fits_the_column(wb):
    rid = _lead(wb, "9300000010")
    def send(*a, **k):
        raise SendError("x" * 500)
    _run(wb, LEAD, send)
    assert len(_row(wb, rid, LEAD)[2]) == 200


def test_dry_run_writes_nothing(wb):
    _lead(wb, "9300000011")
    assert len(winback.targets(wb, LEAD, NOW)[0]) == 1 and winback.totals(wb) == {}


# ---------------------------------------------------------------- table ----
def test_ensure_table_upgrades_a_table_made_from_the_older_file(wb):
    with wb.cursor() as c:
        c.execute("ALTER TABLE message_log DROP COLUMN attempts")
    winback.ensure_table(wb)
    winback.ensure_table(wb)
    rid = _lead(wb, "9300000012")
    assert _run(wb, LEAD)[0]["sent"] == 1 and _row(wb, rid, LEAD)[0] == "sent"


def test_finder_runs_when_message_log_has_another_collation(wb):
    with wb.cursor() as c:
        c.execute("ALTER TABLE message_log CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
    rid = _lead(wb, "9300000013")
    assert _ids(wb, LEAD) == [rid]


def test_database_clock_is_read_from_the_database(wb):
    now, utc = winback.db_times(wb)
    assert isinstance(now, D) and abs((utc - D.utcnow()).total_seconds()) < 300


# ------------------------------------------------------------------- speed ---
@BOTH
def test_the_number_of_queries_does_not_grow_with_the_number_of_people(wb, flow, make):
    """Production timed out when every candidate ran its own whole-table checks. find() must read the
    candidates once and check all their numbers together: a fixed number of queries, however many people."""
    def queries(n, first):
        for i in range(n):
            make(wb, "93500%05d" % (first + i))
        seen = []
        class Count:
            def __init__(self, conn): self.conn = conn
            def cursor(self):
                cur = self.conn.cursor()
                class C:
                    def __enter__(s): cur.__enter__(); return s
                    def __exit__(s, *a): return cur.__exit__(*a)
                    def execute(s, q, p=()): seen.append(q); return cur.execute(q, p)
                    def fetchall(s): return cur.fetchall()
                    def fetchone(s): return cur.fetchone()
                return C()
        found = winback.find(Count(wb), flow, *winback.window(NOW), NOW, limit=10**9)
        # an EXISTS sub-query here runs once per candidate row: that is what timed out
        assert not [q for q in seen if "EXISTS" in q.upper()]
        return len(seen), len(found)
    few, n_few = queries(2, 0 if flow == CHECKOUT else 100)
    many, n_many = queries(25, 200 if flow == CHECKOUT else 300)
    assert n_few >= 2 and n_many >= n_few + 25
    assert many == few and many <= 8
