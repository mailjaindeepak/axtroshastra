"""Relationship Harmony Vastu funnel events: fired by the REAL page in REAL Chromium, accepted by the REAL /api/event, and SAVED in the
real `events` table. Modelled on test_mulank_funnel_events (same live server, same faked Razorpay popup, same route interception).

What is real: the page (served by api.app through uvicorn on a real port), /api/relationship-harmony, /api/order, /api/verify,
/api/make_pass, /api/report, /api/event, the database. What is faked: only the Razorpay checkout popup in the browser and the Razorpay
client the server calls (the same simulated Razorpay as tests/test_vastu_payment.py and test_mulank_browser: payment.fetch returns a
captured entity, and the browser hands /api/verify a genuine HMAC signature made with the server's secret). The server's own checks
(signature, captured, exactly 29900 paise INR, an order WE created for that report) are NOT stubbed.

The sale gate (relationship_harmony_vastu.READY_FOR_SALE) is False in production. The live server runs in THIS process (a uvicorn thread),
so the tests open or close the gate with monkeypatch on the very module object the server reads; the module itself is never edited.

Events are read per visitor (the ax_vid cookie the browser was given), so no other test or traffic can leak into the assertions.
Known facts about the beacon that these tests assert as the code really behaves: it sends no `product` (stored NULL) and only the
purchase carries a report id (gtag transaction_id)."""
import hashlib
import hmac
import json
import re
import time
import urllib.request

import pytest

import api
import db_v2
from test_mulank_report import SECRET

PATH = "/en/relationship-harmony-vastu"
FIVE = ["page_view", "form_start", "generate_lead", "begin_checkout", "purchase"]

try:
    import playwright.sync_api as pw
except ImportError:           # no Playwright: the browser tests skip
    pw = None
if pw:                        # a renamed helper must fail loudly here, never turn into a silent skip
    from test_mulank_browser import CHROME, RAZORPAY_STUB, _route, live  # noqa: E402,F401
else:
    CHROME = ""

    @pytest.fixture
    def live():
        pytest.skip("Playwright for Python is not installed")

browser_only = pytest.mark.skipif(not CHROME, reason="no Chrome / Playwright available (set CHROME_BIN)")


def _gate(monkeypatch, open_):
    import relationship_harmony_vastu as rhv
    monkeypatch.setattr(rhv, "READY_FOR_SALE", open_)       # same module object the in-process server reads; the module is untouched


def _events(visitor_id, want=(), timeout=10.0):
    """Beacons are fire-and-forget: poll until every wanted event name has arrived (or time runs out), return all of this visitor's rows."""
    end = time.time() + timeout
    rows = []
    while True:
        conn = db_v2.get_conn()
        try:
            with conn.cursor() as c:
                c.execute("SELECT event_name, report_id, page_url, value_paise, currency, product FROM events "
                          "WHERE visitor_id=%s ORDER BY id", (visitor_id,))
                rows = list(c.fetchall())
        finally:
            conn.close()
        if set(want) <= {r[0] for r in rows} or time.time() > end:
            return rows
        time.sleep(0.3)


def _on_page(rows):
    """Rows recorded while the visitor was on the product page (the redirect to /report/<id> adds its own page_view, which is not ours)."""
    return [r for r in rows if (r[2] or "").startswith(PATH)]


def _db_one(sql, args):
    conn = db_v2.get_conn()
    try:
        with conn.cursor() as c:
            c.execute(sql, args)
            return list(c.fetchall())
    finally:
        conn.close()


def _fill_and_submit(page, phone):
    page.fill("#f-name", "Funnel Asha")
    page.fill("#f-pname", "Funnel Rohan")
    page.fill("#f-dd", "14")
    page.select_option("#f-mm", "3")
    page.fill("#f-yy", "1992")
    page.fill("#f-pdd", "9")
    page.select_option("#f-pmm", "11")
    page.fill("#f-pyy", "1990")
    page.select_option("#f-bed", "N")
    page.select_option("#f-flex", "can_move")
    page.fill("#f-phone", phone)
    page.check("#f-consent")
    page.click("#mkGo")                                    # the real submit button of #mkForm
    page.wait_for_selector("#mkResult", state="visible", timeout=30000)
    page.wait_for_selector("#rhPreview .rh-pg", state="attached", timeout=30000)


def _to_locked_page(page):
    # the four preview pages are stacked on one page (no pager): bring the locked page with the unlock button into view
    page.locator("#rhPreview [data-buy]").scroll_into_view_if_needed()


def _rid(page):
    return json.loads(page.evaluate("sessionStorage.getItem('rh_state')"))["rid"]


def _journey(live, *, phone, pass_token=None, pay_it=True):
    """Drive the real page. Returns dict(rows, rid, verify, order). pay_it: click unlock if the page offers it."""
    base, rz = live["base"], live["rz"]
    out = {"verify": [], "order": [], "rid": None}

    def pay(order_id):
        pid = "pay_" + order_id[-30:]
        rz.entity = {"id": pid, "order_id": order_id, "amount": 29900, "currency": "INR", "status": "captured", "method": "upi"}
        sig = hmac.new(SECRET.encode(), f"{order_id}|{pid}".encode(), hashlib.sha256).hexdigest()
        return {"razorpay_order_id": order_id, "razorpay_payment_id": pid, "razorpay_signature": sig}

    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, headless=True)
        ctx = browser.new_context(viewport={"width": 390, "height": 844})
        page = ctx.new_page()
        page.expose_function("__mkPay", pay)
        _route(page, base)
        page.on("response", lambda r: out["verify"].append(r.status) if r.url.endswith("/api/verify") else None)
        page.on("response", lambda r: out["order"].append(r.status) if r.url.endswith("/api/order") else None)
        page.goto(base + PATH + (f"?pass={pass_token}" if pass_token else ""))
        # A real visitor needs seconds to fill this form, so the first beacon (page_view) has always finished and set the visitor cookie by
        # then. The test robot fills it in milliseconds: on a slow runner form_start could go out BEFORE the cookie exists, the server then
        # creates a second visitor and the page_view row ends up under a different id (the CI failure of 29 Nov 2026, reproduced locally by
        # delaying page_view). Wait for the cookie like a person would; nothing is asserted less.
        for _ in range(150):
            if any(c["name"] == "ax_vid" for c in ctx.cookies()):
                break
            page.wait_for_timeout(100)
        _fill_and_submit(page, phone)
        out["rid"] = _rid(page)
        _to_locked_page(page)
        out["page"] = page
        if pay_it:
            page.locator("#rhPreview .rh-cta[data-buy]").click()
            page.wait_for_url(re.compile(r"/report/"), wait_until="commit", timeout=60000)      # paid (or free-unlocked): the page moves to the report
        else:
            out["buy_buttons"] = page.locator("#rhPreview [data-buy]").count()
            out["sticky_text"] = page.inner_text("#stickyBtn").strip()
            out["sticky_bar_text"] = page.inner_text("#stickyBar").strip()
            page.locator("#rhPreview [data-buy]").click()                      # the owner wants the unlock button always shown: the server must still refuse
            page.wait_for_timeout(2500)
            out["msg"] = page.inner_text("#mkMsg")
            out["order_after_click"] = list(out["order"])                       # only the click's order call, before the direct call below
            out["direct_order"] = page.evaluate("""(ph) => fetch('/api/order', {method:'POST', headers:{'Content-Type':'application/json'},
                body: JSON.stringify({report_id: JSON.parse(sessionStorage.getItem('rh_state')).rid, phone: '+91' + ph})}).then(r => r.status)""", phone)
        vid = next(c["value"] for c in ctx.cookies() if c["name"] == "ax_vid")
        browser.close()
    out["vid"] = vid
    return out


def _phone(prefix):
    return "%s%06d" % (prefix, int(time.time() * 1000) % 1000000)      # 9594-9597 prefixes appear nowhere else in tests/


@browser_only
def test_every_funnel_event_reaches_the_events_table_for_a_real_sale(live, monkeypatch):
    _gate(monkeypatch, True)
    o = _journey(live, phone=_phone("9594"))
    rows = _events(o["vid"], want=FIVE)
    mine = _on_page(rows)
    names = [r[0] for r in mine]
    assert names == FIVE, f"expected exactly the five funnel events once each, in order: {names}"       # one sale = one purchase, nothing duplicated
    assert o["order"] == [200] and o["verify"] == [200], (o["order"], o["verify"])                       # the real routes accepted order and payment
    assert [r[2] for r in mine][1:] == [PATH] * 4 and mine[0][2] == PATH
    by = {r[0]: r for r in mine}
    assert by["begin_checkout"][3:5] == (29900, "INR"), by["begin_checkout"]                             # Rs 299 in paise, same as the server price
    assert by["purchase"][3:5] == (29900, "INR"), by["purchase"]
    assert by["purchase"][1] == o["rid"], (by["purchase"][1], o["rid"])                                  # the purchase carries the report id
    assert all(r[5] is None for r in mine), [r[5] for r in mine]                                         # the beacon never sends `product`; stored NULL
    # the money side: one captured payment of exactly 29900 INR, the report is paid
    pays = _db_one("SELECT status, amount_paise, currency, method FROM payments WHERE report_id=%s", (o["rid"],))
    # status, amount and currency are what matter. payments.method is NOT stored by the browser /api/verify path (only the webhook sets it),
    # so it is not asserted here (the first run of this test wrongly expected 'upi').
    assert [p[:3] for p in pays if p[0] == "captured"] == [("captured", 29900, "INR")], pays
    assert _db_one("SELECT status FROM reports WHERE id=%s", (o["rid"],)) == [("paid",)]
    assert _db_one("SELECT COUNT(*) FROM events WHERE report_id=%s AND event_name='purchase'", (o["rid"],)) == [(1,)]


@browser_only
def test_free_pass_unlock_is_not_a_sale(live, monkeypatch):
    from dashboard.routes import _classify_exclusion
    _gate(monkeypatch, True)
    assert api.STATS_KEY, "the suite sets STATS_KEY"
    with urllib.request.urlopen(f"{live['base']}/api/make_pass?key={api.STATS_KEY}&n=1", timeout=30) as r:
        token = json.loads(r.read())["passes"][0]
    o = _journey(live, phone=_phone("9595"), pass_token=token)
    time.sleep(3)                                                      # a wrongly fired purchase would have arrived by now
    rows = _events(o["vid"], want=["page_view", "form_start", "generate_lead"])
    mine = _on_page(rows)
    names = [r[0] for r in mine]
    # the page returns before trackCheckout() when the order is free, so the pass journey has no begin_checkout either (api.py /api/order -> {free:true})
    assert names == ["page_view", "form_start", "generate_lead"], names
    assert "purchase" not in [r[0] for r in rows] and "begin_checkout" not in [r[0] for r in rows], [r[0] for r in rows]
    assert _db_one("SELECT COUNT(*) FROM events WHERE report_id=%s AND event_name='purchase'", (o["rid"],)) == [(0,)]
    assert o["order"] == [200] and o["verify"] == [], (o["order"], o["verify"])                   # unlocked by the pass: no Razorpay verify at all
    pays = _db_one("SELECT id, status, amount_paise, method FROM payments WHERE report_id=%s", (o["rid"],))
    assert len(pays) == 1 and pays[0][1:] == ("captured", 0, "free_pass"), pays                     # the sale row is a Rs 0 free pass
    assert _db_one("SELECT status FROM reports WHERE id=%s", (o["rid"],)) == [("paid",)]
    # the dashboard excludes it from revenue (payment_id is 'free_pass:<id>' there)
    assert _classify_exclusion("2099-01-01 00:00:00", "", "", "", set(), set(), "free_pass:" + pays[0][0]) == "pass"


@browser_only
def test_pass_token_is_not_stored_in_the_events_table(live, monkeypatch):
    """The page strips ?pass= from the address bar so the one-time token is not left in history or shared. The first-party beacon must not
    store it either: page_view fires on load, BEFORE the page removes it, and records location.search (api.py _BEACON_SCRIPT page_url)."""
    _gate(monkeypatch, True)
    with urllib.request.urlopen(f"{live['base']}/api/make_pass?key={api.STATS_KEY}&n=1", timeout=30) as r:
        token = json.loads(r.read())["passes"][0]
    o = _journey(live, phone=_phone("9596"), pass_token=token)
    rows = _events(o["vid"], want=["page_view", "generate_lead"])
    assert rows and not any(token in (r[2] or "") or "pass=" in (r[2] or "") for r in rows), [r[2] for r in rows]


@browser_only
def test_gate_closed_unlock_is_refused_by_the_server_and_fires_no_checkout_or_purchase(live, monkeypatch):
    """Owner decision (28 Nov 2026): the unlock button is always shown (no 'Opening soon' note, no pager). While the sale gate is closed the
    server still refuses the order (409), the page says so, no checkout or purchase event fires and no order is created."""
    _gate(monkeypatch, False)
    o = _journey(live, phone=_phone("9597"), pay_it=False)
    assert o["buy_buttons"] == 1, "the unlock button is always shown"
    assert o["sticky_text"] == "Check My Bedroom Vastu", o["sticky_text"]      # owner, 2 Dec 2026: the floating bar reads this after the preview too
    assert o["sticky_bar_text"] == o["sticky_text"], o["sticky_bar_text"]    # the sticky bar shows only the button, no other visible text
    assert o["order_after_click"] == [409], o["order_after_click"]       # the click made exactly one order call and the real server refused it (sale gate)
    assert "not on sale yet" in o["msg"], o["msg"]                       # and the page tells the buyer plainly
    assert o["direct_order"] == 409
    rows = _events(o["vid"], want=["page_view", "form_start", "generate_lead"])
    time.sleep(2)
    rows = _events(o["vid"])
    assert [r[0] for r in _on_page(rows)] == ["page_view", "form_start", "generate_lead"], [r[0] for r in rows]
    assert not {"begin_checkout", "purchase"} & {r[0] for r in rows}
    assert _db_one("SELECT COUNT(*) FROM payments WHERE report_id=%s", (o["rid"],)) == [(0,)]       # no order was ever created
