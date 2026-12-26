"""Relationship Harmony Vastu Report: landing page, homepage card, observer bot registration and the create route.

Spec: docs/relationship-harmony-vastu-spec.md sections 2 to 9 (the spec wins). The page is checked against the repo rules (CLAUDE.md
sections 2, 3, 5, 5b, 5c, 6): head block, sitemap, no dead links, no Meta Health and Wellness words, only the owner's two reviews, no
Vastu Career wording and no invented authority claims. The paid report renderer is NOT built yet, so nothing here covers it; the order
route must refuse payment (409 not_available) whenever the sale is closed (RHV_SALE_CLOSED=1, which the tests simulate by setting READY_FOR_SALE False).

Phone numbers for this file: 9000100001 to 9000199999 (iterator PHONES). Unique across the whole suite (CLAUDE.md section 12).
"""
import html as _html
import re
from pathlib import Path

import pytest

import api
import db_v2
import relationship_harmony_vastu as rhv
import reports_v2

ROOT = Path(__file__).resolve().parent.parent
PAGE_FILE = ROOT / "pages" / "relationship-harmony-vastu.html"
HOME_FILE = ROOT / "pages" / "home.html"
ROBOT = (ROOT / "ops" / "robot_customer" / "robot.spec.js").read_text(encoding="utf-8")

PHONES = iter(f"90001{n:05d}" for n in range(1, 100000))      # 9000100001 ...; the only user of this range in the suite
URL = "https://www.axtroshastra.com/en/relationship-harmony-vastu"
FLAGGED = (r"anxi", r"stress", r"depress", r"panic", r"trauma", r"therap", r"counsel", r"mental", r"well-?being", r"wellness",
           r"burn-?out", r"overwhelm", r"healing", r"\bheal\b", r"diagnos", r"symptom", r"disorder", r"treatment", r"\bcure\b",
           r"remedy", r"disease", r"illness", r"patient", r"clinical", r"medic", r"doctor", r"health", r"weight", r"\bdiet\b",
           r"\bcalm", r"relief", r"peace of mind", r"\bcope\b", r"\bcoping", r"\bfat\b", r"nutrition", r"detox", r"tension",
           r"worr", r"breathe", r"pressure", r"exhaust", r"chronic")


def _text(h):
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", h, flags=re.S)
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", t)))


def _body(**kw):
    b = {"name": "Page Tester", "partner_name": "Partner Tester", "dob": "1994-03-14", "partner_dob": "1996-08-27",
         "bed_direction": "W", "bed_flexibility": "a_little", "phone": next(PHONES),
         "consent_ts": "2026-11-28T00:00:00Z", "consent_v": "2026-11"}
    b.update(kw)
    return b


def _row(rid):
    conn = db_v2.get_conn()
    try:
        return reports_v2.read_report(conn, rid)
    finally:
        conn.close()


@pytest.fixture(scope="module")
def page(client):
    return client.get("/en/relationship-harmony-vastu").text


@pytest.fixture(scope="module")
def own_page():
    # The served page also carries the site-wide legal disclaimer injected by the shared footer chain. That
    # sentence is not this page's copy, so the vocabulary scans read the page's own file.
    return PAGE_FILE.read_text(encoding="utf-8")


# ---------------------------------------------------------------- the page
def test_page_is_served_and_bare_url_redirects_keeping_the_query(client):
    assert client.get("/en/relationship-harmony-vastu").status_code == 200
    r = client.get("/relationship-harmony-vastu?x=1&pass=abc", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "/en/relationship-harmony-vastu?x=1&pass=abc"
    r = client.get("/relationship-harmony-vastu", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "/en/relationship-harmony-vastu"


def test_head_block_matches_the_repo_rule(page):
    for needle in (f'rel="canonical" href="{URL}"',
                   f'hreflang="en" href="{URL}"',
                   f'hreflang="x-default" href="{URL}"',
                   'property="og:title"', 'property="og:description"', 'property="og:image"',
                   f'property="og:url" content="{URL}"',
                   'property="og:type"', 'name="description"'):
        assert needle in page, needle
    desc = re.search(r'<meta name="description" content="([^"]+)"', page)
    assert desc and len(desc.group(1)) > 50
    assert 'hreflang="hi"' not in page                      # Hindi twin ships after English is approved (owner)
    assert 'name="robots"' not in page and "noindex" not in page.lower()          # indexable (spec section 1)


def test_page_is_in_the_sitemap_and_has_no_dead_internal_link(client, page):
    assert "/en/relationship-harmony-vastu</loc>" in client.get("/sitemap.xml").text
    hrefs = set(re.findall(r'href="(/[^"#]*)"', page))
    assert hrefs, "the page should link somewhere internal (nav, privacy, terms)"
    for href in hrefs:
        if href.startswith("//"):
            continue
        assert client.get(href, follow_redirects=False).status_code in (200, 301, 302), href


def test_tracking_contract(page):
    assert "fbq('init'" in page and "fbq('track','Lead'" in page
    for ev in ("form_start", "generate_lead", "begin_checkout", "purchase"):
        assert f"gtag('event','{ev}'" in page, ev
    for ev in ("'InitiateCheckout'", "'Purchase'"):
        assert ev in page
    assert "fbq('trackCustom','FormStart'" in page
    assert "eventID:RID" in page and "transaction_id:RID" in page       # the report id is the event id (spec section 5)


def test_form_fields_and_options_match_the_engine(page):
    def opts(select_id):
        blk = re.search(r'<select id="%s".*?</select>' % select_id, page, re.S).group(0)
        return set(re.findall(r'<option value="([^"]+)"', blk))
    bed = opts("f-bed")
    for d in rhv.DIRECTIONS:
        assert d in bed, d
    assert bed == set(rhv.DIR_OR_UNSURE)                                 # the eight directions and "not_sure", nothing else
    flex = opts("f-flex")
    for f in rhv.FLEXIBILITY:
        assert f in flex, f
    assert flex == set(rhv.FLEXIBILITY)
    for fid in ("f-name", "f-pname", "f-dd", "f-mm", "f-yy", "f-pdd", "f-pmm", "f-pyy", "f-phone", "f-consent", "f-website"):
        assert f'id="{fid}"' in page, fid
    assert 'name="bed_direction"' in page and 'name="bed_flexibility"' in page and 'name="partner_name"' in page


def test_price_in_the_page_equals_the_server_constant(page):
    m = re.search(r"\bvar PRICE\s*=\s*(\d+)\s*;", page)
    assert m, "the page must declare its price once, as `var PRICE=...;`"
    assert int(m.group(1)) * 100 == api.RELATIONSHIP_HARMONY_PRICE_PAISE == 49900
    assert re.search(r"\bvar MRP\s*=\s*999\s*;", page) and "'Rs. '+MRP" in page   # struck through, never charged


def test_the_owners_copy_changes_of_the_landing_page(page):
    h1 = _text(re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S).group(1))
    assert "What does your bedroom" in h1 and "Vastu reveal about your" in h1 and "relationship" in h1, h1
    tag = re.search(r'<p class="tag1">(.*?)</p>', page, re.S)
    assert tag and _text(tag.group(1)).strip() == "Start with a 1-minute bedroom Vastu check"
    go = re.search(r'<button[^>]*id="mkGo"[^>]*>(.*?)</button>', page, re.S)
    assert go and _text(go.group(1)).strip() == "Check My Bedroom Vastu"          # no arrow
    after_go = page[page.index('id="mkGo"'):]
    after_go = after_go[:after_go.index("</form>")]
    assert "btn-note" not in after_go, "nothing may sit under the submit button"
    assert "Free Preview | Delivered on screen" not in page and "Delivered on screen" not in _text(page)
    assert "Is the preview really free" not in page
    assert "stL1" not in page and "stL2" not in page                           # the sticky bar is a single button now
    sticky = re.search(r'<div class="sticky" id="stickyBar"[^>]*>(.*?)</div>', page, re.S)
    assert sticky and re.findall(r"<button\b", sticky.group(1)) == ["<button"] and _text(re.sub(r"<button.*?</button>", "", sticky.group(1), flags=re.S)).strip() == ""
    assert page.count("'Unlock my Full Report for Rs. '+PRICE") == 1          # only page four's button names the price; PRICE is 499 (checked above)
    assert 'id="finalCta">Check My Bedroom Vastu</a>' in page                 # the page-end button (owner, 2 Dec 2026)
    assert "Check my Relationship Vastu" not in page
    assert ".sticky .btn{width:100%;max-width:420px;" in page                 # a normal-sized button on wide screens


def test_the_page_reads_a_pass_link_and_sends_it_with_the_order(page):
    assert "pass=([^&#]*)" in page and "history.replaceState" in page      # kept out of the address bar and history
    assert "rh_state" in page                                              # sessionStorage key (spec section 5)


def test_reviews_are_exactly_the_owners_two_and_follow_the_review_rules(page):
    # Spec section 6: only these two are shown. Nothing is invented; a further review is added the same way, with the owner's text.
    revs = re.findall(r'<div class="rev">(.*?)</div></div>', page, re.S)
    assert len(revs) == 2
    who = re.findall(r'<div class="who">(.*?)</div>', page)
    assert who == ["Mannat Kohli, 29", "Raghav Saxena, 33"]
    quotes = re.findall(r'<p>"(.*?)"</p>', page, re.S)
    assert quotes == [
        "We had a rough patch. Fights happen, but getting back to normal was taking us too long. I found this report by chance "
        "and tried a few of the changes it listed, and it really helped us.",
        "Good report. It gives the reasoning behind every suggestion, so it doesn't feel like random rules."]
    assert page.count('<div class="tag">Relationship Harmony Vastu</div>') == 2
    body = " ".join(quotes) + " " + " ".join(who)
    assert not re.search("[—–]", body), "CLAUDE.md section 5c: no em or en dashes in reviews"
    for pat in FLAGGED:
        assert not re.search(pat, body, re.I), pat


def test_no_em_or_en_dash_anywhere_in_the_visible_text(own_page):
    t = _text(own_page)
    assert len(t) > 3000
    assert not re.search("[—–]", t)


def test_no_flagged_vocabulary_in_visible_text(own_page):
    t = _text(own_page)
    for pat in FLAGGED:
        assert not re.search(pat, t, re.I), pat


def test_no_vastu_career_wording_and_no_invented_authority(own_page):
    t = _text(own_page)
    for word in ("career", "desk", "student"):
        assert not re.search(word, t, re.I), word                         # that is the other product's wording
    assert not re.search(r"\bNASA\b", t) and not re.search(r"\bIIT\b", t) and not re.search("planetary", t, re.I)
    for other in ("Career Intelligence", "Business Growth", "Numerology Report", "Vastu Career"):
        assert other not in t, other


# ---------------------------------------------------------------- the homepage card
def test_homepage_has_the_new_card_and_both_reviews_and_nothing_else_changed():
    h = HOME_FILE.read_text(encoding="utf-8")
    assert h.count('href="/en/relationship-harmony-vastu"') == 1
    card = re.search(r'<a class="card" href="/en/relationship-harmony-vastu">(.*?)</a>', h, re.S)
    assert card and "Relationship Harmony Vastu Report" in card.group(1)
    assert "Relationship Harmony Vastu Report · <s>₹999</s> ₹499" in card.group(1) and "₹299" not in card.group(1)
    tagged = re.findall(r'<div class="rev"><div class="tag">Relationship Harmony Vastu</div>.*?<div class="who">(.*?)</div></div>', h, re.S)
    assert tagged == ["Mannat Kohli, 29", "Raghav Saxena, 33"]
    assert "We had a rough patch." in h and "Good report. It gives the reasoning behind every suggestion" in h
    # the h2 was reworded by the owner on 28 Nov 2026 (it no longer counts reports); the h1, the five existing cards (same order, before the new one) and the nine existing reviews
    assert "<h1>Unlocking the power of Vedic Astrology <em>for the world.</em></h1>" in h
    assert "<h2>Your question. Your kundli. Your answer.</h2>" in h
    cards = re.findall(r'<a class="card" href="([^"]+)"', h)
    assert cards == ["/en/annual-report", "/en/marriage", "/en/compatibility", "/en/career-growth", "/en/business-growth",
                     "/en/relationship-harmony-vastu"]
    assert h.count('class="rev"') == 11
    new_blk = " ".join(re.findall(r'<div class="rev"><div class="tag">Relationship Harmony Vastu</div>.*?</div></div>', h, re.S))
    assert not re.search("[—–]", new_blk)


# ---------------------------------------------------------------- the observer bot (no browser needed)
def test_robot_checks_the_relationship_harmony_page_and_funnel():
    assert re.search(r"path:\s*'/en/relationship-harmony-vastu'", ROBOT), "robot ALL_PAGES must list /en/relationship-harmony-vastu"
    m = re.search(r"\{\s*name:\s*'relationship-harmony-vastu',(.*?)\n  \},", ROBOT, re.S)
    assert m, "robot FUNNELS must have a relationship-harmony-vastu entry"
    block = m.group(1)
    assert "'/en/relationship-harmony-vastu'" in block and "#mkForm" in block and "fill: fillRelationshipHarmony" in block
    assert "hasTeaser: true" in block and "teaser: '#mkResult'" in block
    assert "reportId:" in block and "rh_state" in block


def test_robot_lead_names_are_marked_robot_customer_so_the_cleanup_job_finds_them():
    start = ROBOT.index("async function fillRelationshipHarmony")
    body = ROBOT[start:ROBOT.index("\n}\n", start)]
    names = re.findall(r"fill\('#f-(?:name|pname)',\s*'([^']+)'\)", body)
    assert len(names) == 2, names
    for n in names:
        assert "Robot Customer" in n, n


# ---------------------------------------------------------------- the create route
def test_create_returns_report_id_and_a_free_teaser_only(client):
    r = client.post("/api/relationship-harmony", json=_body())
    assert r.status_code == 200, r.text
    d = r.json()
    assert set(d) == {"report_id", "teaser"}
    assert re.fullmatch(r"[A-Za-z0-9_-]{16}", d["report_id"])      # secrets.token_urlsafe(12): opaque, no personal data
    assert "tester" not in d["report_id"].lower()
    t = d["teaser"]
    assert t["verdict"] == "acceptable" and t["direction"] == "W" and t["names"] == {"you": "Page Tester", "partner": "Partner Tester"}
    assert len(t["locked"]) == 6

    def keys(o):
        if isinstance(o, dict):
            for k, v in o.items():
                yield str(k).lower()
                yield from keys(v)
        elif isinstance(o, (list, tuple)):
            for v in o:
                yield from keys(v)
    ks = set(keys(t))
    for banned in ("colours", "colour", "colors", "color", "fixes", "cards", "corner", "home_corner", "palette", "five_changes"):
        assert banned not in ks, banned
    assert ks == {"names", "you", "partner", "verdict", "label", "direction", "direction_name", "why", "one_fix", "title", "text",
                  "locked", "sub", "ready"}
    assert [x["title"] for x in t["locked"]] == [x["title"] for x in rhv.LOCKED]    # titles only; the content stays behind payment


def test_create_saves_an_unpaid_relationship_harmony_row(client):
    body = _body()
    rid = client.post("/api/relationship-harmony", json=body).json()["report_id"]
    rec = _row(rid)
    assert rec is not None
    assert rec["product"] == "relationship_harmony" and rec["paid"] is False
    assert rec["user_phone"] == "+91" + body["phone"]
    meta = rec["payload"]["meta"]
    assert meta["name"] == "Page Tester" and meta["partner_name"] == "Partner Tester" and meta["bed_direction"] == "W"
    assert meta["consent_v"] == "2026-11" and meta["lang"] == "english"
    assert client.get(f"/api/report/{rid}").json().get("paid") is not True


def test_not_sure_returns_verdict_unknown_with_the_compass_help(client):
    t = client.post("/api/relationship-harmony", json=_body(bed_direction="not_sure")).json()["teaser"]
    assert t["verdict"] == "unknown" and t["direction"] == "not_sure"
    assert "compass" in t["one_fix"]["text"].lower()


def test_a_couple_may_share_a_name_and_a_date_of_birth(client):
    r = client.post("/api/relationship-harmony", json=_body(name="Same Name", partner_name="Same Name",
                                                            dob="1995-05-05", partner_dob="1995-05-05"))
    assert r.status_code == 200, r.text
    assert r.json()["teaser"]["names"] == {"you": "Same Name", "partner": "Same Name"}


_MISSING = object()


@pytest.mark.parametrize("patch,field", [
    ({"name": ""}, "name"), ({"name": _MISSING}, "name"), ({"name": "x" * 61}, "name"),
    ({"partner_name": ""}, "partner_name"), ({"partner_name": _MISSING}, "partner_name"),
    ({"dob": "2031-01-01"}, "dob"), ({"dob": "garbage"}, "dob"), ({"dob": "1899-12-31"}, "dob"), ({"dob": _MISSING}, "dob"),
    ({"partner_dob": "2031-01-01"}, "partner_dob"), ({"partner_dob": "1990-02-30"}, "partner_dob"),
    ({"partner_dob": _MISSING}, "partner_dob"),
    ({"bed_direction": "up"}, "bed_direction"), ({"bed_direction": _MISSING}, "bed_direction"),
    ({"bed_flexibility": "maybe"}, "bed_flexibility"), ({"bed_flexibility": _MISSING}, "bed_flexibility"),
    ({"phone": _MISSING}, "phone"), ({"phone": None}, "phone"), ({"phone": ""}, "phone"),
    ({"phone": "12345"}, "phone"), ({"phone": "5876543210"}, "phone"), ({"phone": "abcdefghij"}, "phone"),
    ({"phone": "98765432101234"}, "phone"),
])
def test_bad_input_gets_an_inline_field_error_never_a_default(client, patch, field):
    body = _body()
    for k, v in patch.items():
        if v is _MISSING:
            body.pop(k)
        else:
            body[k] = v
    r = client.post("/api/relationship-harmony", json=body)
    assert r.status_code == 422, r.text
    d = r.json()["detail"]
    assert d["field"] == field and d["message"]


def test_honeypot_blocks_bots(client):
    assert client.post("/api/relationship-harmony", json=_body(website="http://spam")).status_code == 400


@pytest.mark.parametrize("fmt", ["+91 {a} {b}", "0{a}{b}", "91{a}{b}", "+91{a}{b}", "{a}{b}"])
def test_phone_formats_are_normalised_to_plus91_and_ten_digits(client, fmt):
    ten = next(PHONES)
    typed = fmt.format(a=ten[:5], b=ten[5:])
    r = client.post("/api/relationship-harmony", json=_body(phone=typed))
    assert r.status_code == 200, (typed, r.text)
    assert _row(r.json()["report_id"])["user_phone"] == "+91" + ten


# ---------------------------------------------------------------- the sale gate
def test_the_order_is_refused_while_the_report_is_not_ready_for_sale(client, monkeypatch):
    monkeypatch.setattr(rhv, "READY_FOR_SALE", False)
    body = _body()
    rid = client.post("/api/relationship-harmony", json=body).json()["report_id"]
    r = client.post("/api/order", json={"report_id": rid, "phone": "+91" + body["phone"]})
    assert r.status_code == 409 and r.json()["detail"] == "not_available"
    conn = db_v2.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM payments WHERE report_id=%s", (rid,))
            assert cur.fetchone()[0] == 0                                 # no order and no payment row was made
    finally:
        conn.close()
    assert client.get(f"/api/report/{rid}").json().get("paid") is not True


def test_the_teaser_ready_flag_mirrors_the_sale_gate(client, monkeypatch):
    monkeypatch.setattr(rhv, "READY_FOR_SALE", False)
    assert client.post("/api/relationship-harmony", json=_body()).json()["teaser"]["ready"] is False
    monkeypatch.setattr(rhv, "READY_FOR_SALE", True)
    assert client.post("/api/relationship-harmony", json=_body()).json()["teaser"]["ready"] is True
