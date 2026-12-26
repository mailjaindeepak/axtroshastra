"""/en and /hi/life-blueprint-v2: the long sales page with the form last and no preview (owner, 25 Dec 2026).

Same report and price as /en/life-blueprint. Trust claims must be ones we can show: no made-up review quotes,
no rating or report-count tiles, no struck-out price."""
import glob
import html as htmllib
import importlib.util
import os
import re

import pytest

import api
import winback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH, PATH_HI = "/en/life-blueprint-v2", "/hi/life-blueprint-v2"
BOTH = pytest.mark.parametrize("path", [PATH, PATH_HI])
_spec = importlib.util.spec_from_file_location("make_report_samples", os.path.join(ROOT, "tools", "make_report_samples.py"))
ms = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ms)


def _source(path=PATH):
    with open(os.path.join(ROOT, "pages", "life-blueprint-v2" + (".hi" if path == PATH_HI else "") + ".html"), encoding="utf-8") as f:
        return f.read()


def _visible(html):
    html = re.sub(r"<(script|style)\b.*?</\1>|<!--.*?-->", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", html)))


@BOTH
def test_page_is_served_with_tracking_and_consent(client, path):
    r = client.get(path)
    assert r.status_code == 200
    for marker in ("G-NKRQM1HJ97", "1133766182500475", "clarity.ms/tag", 'id="axConsent"', "ax_beacon", "fbq('track','Lead'"):
        assert marker in r.text, marker
    assert f'<link rel="canonical" href="https://www.axtroshastra.com{path}">' in r.text
    for lang, to in (("en", PATH), ("hi", PATH_HI), ("x-default", PATH)):
        assert f'<link rel="alternate" hreflang="{lang}" href="https://www.axtroshastra.com{to}">' in r.text
    assert path not in client.get("/sitemap.xml").text          # ad variant (CLAUDE.md section 2)


def test_form_comes_after_the_sales_content():
    s = _source()
    order = [s.index(x) for x in ('id="sample"', "How each section works", "Who you are buying from", 'class="price"', "Before you order", 'id="kundliForm"')]
    assert order == sorted(order)


@BOTH
def test_charged_price_is_the_price_shown(path):
    # An unlisted variant would silently fall back to the default marriage price.
    rec = {"product": "blueprint", "payload": {"meta": {"variant": path}}}
    assert api._order_amount_paise(rec) == api._order_amount_paise({"product": "blueprint", "payload": {"meta": {"variant": "/en/life-blueprint"}}}) == 99900
    s = _source(path)
    assert "var PRICE = 999;" in s and set(re.findall(r"₹(\d[\d,]*\d)", s)) == {"999", "1,999"}


def test_kundli_from_this_page_is_stored_at_the_right_price(client):
    r = client.post("/api/kundli", json={"name": "Lbv Two", "gender": "female", "dob": "1991-08-19", "tob": "07:40", "time_quality": "T0",
                                         "place": "Pune, Maharashtra", "lat": 18.5204, "lon": 73.8567, "tz": "Asia/Kolkata",
                                         "phone": "+919137205518", "product": "blueprint", "variant": PATH})
    assert r.status_code == 200, r.text
    assert r.json()["teaser"]["moon_sign_en"] == "Scorpio"      # shown in the order summary
    assert api._order_amount_paise(api.get_report(r.json()["report_id"])) == 99900


def test_only_claims_we_can_show():
    text = _visible(_source())
    for claim in ("15,000", "25,000", "4.7", "4.8", "Priya", "Rahul", "Sneha", "<s>"):
        assert claim not in text, claim
    assert "These are about our Compatibility report" in text
    with open(os.path.join(ROOT, "pages", "milan.html"), encoding="utf-8") as f:
        real = f.read()
    quotes = re.findall(r'<div class="rev"><p>(.*?)</p><b>(.*?)</b>', _source())
    assert len(quotes) == 3
    for quote, who in quotes:
        assert quote in real and f'<div class="who">{who}</div>' in real      # word for word


@BOTH
def test_no_meta_flagged_words(path):
    assert not ms.BANNED.findall(_visible(_source(path)))


def test_no_refund_promise_and_dont_buy_section():
    s = _source()
    assert "refund" not in s.lower()          # owner removed the promise; the general Terms apply
    assert "Don't buy this report if" in s


@pytest.mark.parametrize("path,name,line", [(PATH, "life-blueprint-sample", "These are 10 of the 45 pages"),
                                            (PATH_HI, "life-blueprint-sample-hi", "42 में से 10 पन्ने")])
def test_sample_images_match_the_disk(path, name, line):
    disk = sorted(os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "static", name + "-[0-9][0-9].jpg")))
    assert disk == [f"{name}-{n:02d}.jpg" for n in ms.PICKS[name]]
    shots = _source(path).split('id="shots"')[1].split("</section>")[0]
    assert re.findall(name + r"-\d\d\.jpg", shots) == disk
    assert len(disk) == 10 and line in _source(path)


@pytest.mark.parametrize("rid", ["AbC123xyz_-9"])
@BOTH
def test_reminder_link_comes_back_to_this_page(rid, path):
    assert winback.build_path("blueprint", path, rid) == f"{path}?rid={rid}"
    with open(os.path.join(ROOT, "static", "ax-restore.js"), encoding="utf-8") as f:
        assert f"'{path}': 'blueprint'" in f.read()


def test_scroll_and_button_events_reach_the_events_table(client):
    import db_v2
    ok = [("scroll", "25"), ("scroll", "50"), ("scroll", "75")] + [("button_click", x) for x in re.findall(r'data-ev="([^"]+)"', _source())]
    assert len(ok) == 11
    for name, label in ok:
        assert client.post("/api/event", json={"event": name, "label": label, "page_url": PATH + "?t=eng"}).status_code == 200
    for bad in ({"event": "scroll"}, {"event": "button_click", "label": "<b>"}, {"event": "button_click", "label": "x" * 41}):
        assert client.post("/api/event", json=bad).status_code == 422
    conn = db_v2.get_conn()
    try:
        with conn.cursor() as c:
            c.execute("SELECT event_name, JSON_UNQUOTE(JSON_EXTRACT(data_json, '$.label')) FROM events WHERE page_url=%s ORDER BY id", (PATH + "?t=eng",))
            assert [tuple(r) for r in c.fetchall()] == ok
    finally:
        conn.close()


# ---- Hindi twin

def test_hindi_page_has_no_stray_english():
    ok = {"Axtroshastra", "ENG", "Hindi", "ACubeD", "Global", "Cultnuts", "IIT", "IIM", "NASA", "JPL", "PDF", "PIN", "UPI", "AM", "PM",
          "Razorpay", "WhatsApp", "support", "axtroshastra", "com"}
    s = _source(PATH_HI)
    attrs = " ".join(re.findall(r'(?:alt|aria-label|placeholder|content)="([^"]*[\u0900-\u097f][^"]*)"', s))
    assert set(re.findall(r"[A-Za-z]{2,}", _visible(s) + " " + attrs)) <= ok
    script = re.sub(r"//.*", "", s[s.index("var REPORT_ID"):])
    assert not [x for x in re.findall(r"'([^'\n]*)'", script) if re.search(r"[A-Za-z]{3,} [A-Za-z]{2,}", x)]   # messages built by the script
    styled = s[s.index("<style>"):s.index("</style>")]
    assert re.findall(r"letter-spacing:[^;}]*", styled) == ["letter-spacing:.02em"]      # only the ENG/Hindi switch; spacing splits Devanagari


def test_both_pages_run_the_same_script():
    """Only words may differ, so a fix in one file cannot be forgotten in the other."""
    def bones(path):
        s = _source(path)
        s = re.sub(r"\s*//.*", "", s[s.index("var REPORT_ID"):])
        s = re.sub(r"  var SIGN_HI = .*\n", "", s).replace("SIGN_HI[teaser.moon_sign_en]", "teaser.moon_sign_en")
        s = s.replace("c.name_hi || c.name;", "c.name;").replace("(c.name_hi ? c.name + ', ' : '') + (c.region || c.country || '')", "c.region || c.country || ''")
        s = s.replace("city.name_hi || b.place", "b.place")
        return re.sub(r"'(?:[^'\\\n]|\\.)*'", lambda m: "T" if re.search(r"[\u0900-\u097f]|[A-Z]?[a-z]+[ .…]|^'[A-Z][a-z]+'$", m[0]) else m[0], s)
    assert bones(PATH) == bones(PATH_HI)
    assert re.findall(r'data-ev="([^"]+)"', _source()) == re.findall(r'data-ev="([^"]+)"', _source(PATH_HI))


def test_the_switch_links_the_two_pages():
    for path, other in ((PATH, PATH_HI), (PATH_HI, PATH)):
        sw = re.search(r'<div id="axlang".*?</div>', _source(path))[0]
        assert re.search(rf'<a class="on" href="{path}"', sw) and re.search(rf'<a href="{other}"', sw)


def test_hindi_reviews_are_the_ones_on_the_compatibility_page():
    with open(os.path.join(ROOT, "pages", "milan.hi.html"), encoding="utf-8") as f:
        real = f.read()
    quotes = re.findall(r'<div class="rev"><p>(.*?)</p><b>(.*?)</b>', _source(PATH_HI))
    assert len(quotes) == 3 and all(q in real and f'<div class="who">{who}</div>' in real for q, who in quotes)


def test_order_from_the_hindi_page_makes_a_hindi_report(client):
    r = client.post("/api/kundli", json={"name": "मीरा", "gender": "female", "dob": "1991-08-19", "tob": "07:40", "time_quality": "T0",
                                         "place": "Pune, Maharashtra", "lat": 18.5204, "lon": 73.8567, "tz": "Asia/Kolkata",
                                         "phone": "+919137205519", "product": "blueprint", "variant": PATH_HI})
    assert r.status_code == 200, r.text
    rec = api.get_report(r.json()["report_id"])
    assert rec["payload"]["meta"]["lang"] == "hi" and api._order_amount_paise(rec) == 99900
    assert "आपका जीवन ब्लूप्रिंट" in api._render_for("blueprint", rec["payload"])
