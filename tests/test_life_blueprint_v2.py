"""/en and /hi/life-blueprint-v2: the long sales page with the form last and no preview (owner, 25 Dec 2026).

Same report as /en/life-blueprint, sold here at Rs 499 (owner, 30 Dec 2026). Trust claims must be ones we can show: no made-up review quotes,
no rating or report-count tiles.

Both pages share the layout of /en/career-intelligence-v3 (docs/life-blueprint-v2-page-spec.md): English 28 Dec 2026,
Hindi 29 Dec 2026. Layout tests run on both, so the two cannot drift apart."""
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
AREAS = {PATH: ["Career", "Money", "Marriage", "Children", "Home", "Foreign", "Energy &amp; routine", "Growth", "Family", "Timing"],
         PATH_HI: ["करियर", "पैसा", "विवाह", "बच्चे", "घर", "विदेश", "ऊर्जा और दिनचर्या", "विकास", "परिवार", "समय"]}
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


@BOTH
def test_form_comes_after_the_sales_content(path):
    s = _source(path)
    order = [s.index(x) for x in ('class="hero"', 'id="areas"', 'id="inside"', 'id="who"', 'id="trust"', 'id="order"', 'class="price"', 'id="kundliForm"', 'id="faq"')]
    assert order == sorted(order)


@BOTH
def test_top_of_the_page_sells_first(path):
    """Owner, 28 Dec 2026: price, buy button and promise in the hero; menu shown; ten areas straight after."""
    s = _source(path)
    hero = s.split('<header class="hero">')[1].split("</header>")[0]
    order = [hero.index(x) for x in ("<h1>", 'class="deal"', 'data-ev="get_my_report_hero"', "One payment, no subscription" if path == PATH else "सिर्फ़ एक बार का भुगतान", 'class="fan"')]
    assert order == sorted(order)
    assert "#axs-nav{display:none" not in s
    areas = s.split('id="areas"')[1].split("</section>")[0]
    assert re.findall(r"</b><span>(.*?)</span>", areas) == AREAS[path]
    assert areas.index("lifewheel") < areas.index('class="qs"')
    # the hero preview and the big wheel show the same real chart (see the page spec), slice by slice
    slices = [re.findall(r'<g class="(fav|std|wat)"><path d="([^"]+)"/><use href="([^"]+)"', part) for part in (hero, areas)]
    assert slices[0] == slices[1]
    assert [[k for k, _, _ in slices[0]].count(k) for k in ("fav", "std", "wat")] == [6, 3, 1]
    assert ">हिंदी</a>" in re.search(r'<div id="axlang".*?</div>', s)[0]
    who = s.split('id="who"')[1].split("</section>")[0]
    assert who.count("<article>") == 6


def test_page_numbers_on_the_page_are_the_same_in_every_report():
    """The ten chapters move by a page or two between customers, so only pages 1 to 5 may be promised by number."""
    text = _visible(_source().split("<main>")[1].split("</main>")[0])
    assert {int(n) for m in re.findall(r"[Pp]ages? (\d+)(?: (?:and|to) (\d+))?", text) for n in m if n} == {4, 5}
    hindi = _visible(_source(PATH_HI).split("<main>")[1].split("</main>")[0])
    assert set(re.findall(r"पन्ना (\d+)", hindi)) == {"4"}            # the Hindi report has no "who you are" page 5


def test_english_page_uses_the_words_of_the_english_report():
    s = _source()
    for word, cls in (("Favourable", "fav"), ("Steady", "std"), ("Watch", "wat")):
        assert f'<li class="{cls}"><b>{word}</b>' in s and f'<i class="{cls}">{word}</i>' in s


@pytest.mark.parametrize("path,pages,parts", [
    (PATH, "45+", ["Pages 4 and 5", "Chapters 1 to 7, and 9", "Chapters 1 to 9", "Chapters 1 to 9", "Chapter 10", "Part 2 of the report"]),
    (PATH_HI, "40+", ["पन्ना 4", "अध्याय 1 से 9", "अध्याय 1 से 9", "अध्याय 1 से 9", "अध्याय 10 और भाग 2", "रिपोर्ट का भाग 2"])])
def test_page_counts_and_chapters_are_the_ones_checked_on_real_reports(path, pages, parts):
    """Checked on 80 rendered reports, 29 Dec 2026 (docs/audits/life-blueprint-v2-2026-12-29.md). Recheck before changing."""
    s = _source(path)
    assert re.findall(r'<p class="pg">([^<]+)</p>', s) == parts
    assert set(re.findall(r"\d+\+", _visible(s))) == {pages}


def test_hindi_page_uses_the_words_of_the_hindi_report():
    import blueprint_hi_report as hi
    s = _source(PATH_HI)
    for k, cls in (("favorable", "fav"), ("steady", "std"), ("watch", "wat")):
        assert f'<li class="{cls}"><b>{hi.AD_KIND_LABEL_HI[k]}</b>' in s and f'<i class="{cls}">{hi.AD_KIND_LABEL_HI[k]}</i>' in s


@BOTH
def test_charged_price_is_the_price_shown(path):
    # An unlisted variant would silently fall back to the default marriage price.
    rec = {"product": "blueprint", "payload": {"meta": {"variant": path}}}
    assert api._order_amount_paise(rec) == 49900
    assert api._order_amount_paise({"product": "blueprint", "payload": {"meta": {"variant": "/en/life-blueprint"}}}) == 99900
    s = _source(path)
    assert "var PRICE = 499;" in s and set(re.findall(r"₹(\d[\d,]*\d)", s)) == {"499", "999"}
    assert set(re.findall(r"<s>₹([\d,]+)</s>", s)) == {"999"}


def test_kundli_from_this_page_is_stored_at_the_right_price(client):
    r = client.post("/api/kundli", json={"name": "Lbv Two", "gender": "female", "dob": "1991-08-19", "tob": "07:40", "time_quality": "T0",
                                         "place": "Pune, Maharashtra", "lat": 18.5204, "lon": 73.8567, "tz": "Asia/Kolkata",
                                         "phone": "+919137205518", "product": "blueprint", "variant": PATH})
    assert r.status_code == 200, r.text
    assert r.json()["teaser"]["moon_sign_en"] == "Scorpio"      # shown in the order summary
    assert api._order_amount_paise(api.get_report(r.json()["report_id"])) == 49900


@BOTH
def test_only_claims_we_can_show(path):
    text = _visible(_source(path))
    for claim in ("15,000", "25,000", "49,000", "4.7", "4.8", "Priya", "Rahul", "Sneha", "<s>"):
        assert claim not in text, claim
    # Real Life Blueprint reviews, given by the owner on 29 Dec 2026. Words may be cut (shown as "..."), never changed.
    quotes = re.findall(r'<div class="rev"><p>(.*?)</p><b>(.*?)</b>', _source(path))
    assert [who for _, who in quotes] == (["Vasudevan Gopalan", "Krishna Raju R", "Srinivas Sattiraju"] if path == PATH else ["वासुदेवन गोपालन", "कृष्णा राजू आर", "श्रीनिवास सत्तिराजू"])
    assert "Compatibility report" not in text and "मिलान" not in text
    assert path == PATH or "अंग्रेज़ी से अनुवाद" in text


@BOTH
def test_no_meta_flagged_words(path):
    assert not ms.BANNED.findall(_visible(_source(path)))


@BOTH
def test_no_refund_promise_and_dont_buy_section(path):
    s = _source(path)
    assert "refund" not in s.lower()          # owner removed the promise; the general Terms apply
    assert "रिफ़ंड" not in s and ("Don't buy this report if" if path == PATH else "यह रिपोर्ट न ख़रीदें, अगर") in s


@pytest.mark.parametrize("path,file,names", [(PATH, "lb-v2-kundli.svg", "Su Mo Ma Me Ju Ve Sa Ra Ke"), (PATH_HI, "lb-v2-kundli-hi.svg", "सू चं मं बु गु शु श रा के")])
def test_sample_kundli_matches_the_engine(path, file, names):
    """The North Indian kundli is a static drawing: every planet must sit in the house the engine puts it in."""
    from datetime import datetime, timedelta

    import engine
    assert "/static/" + file in _source(path)
    with open(os.path.join(ROOT, "static", file), encoding="utf-8") as f:
        svg = f.read()
    # House 1 at the top, then anti-clockwise, as every North Indian kundli runs: 4 on the left, 7 below, 10 on the right.
    centres = [(150, 80), (75, 48), (35, 95), (82, 125), (35, 215), (75, 258),
               (150, 228), (225, 258), (265, 215), (218, 125), (265, 95), (225, 48)]
    drawn = {}
    for x, y, name in re.findall(r'<text x="(\d+)" y="([\d.]+)"[^>]*>(' + names.replace(" ", "|") + r')(?:\((?:R|व)\))?</text>', svg):
        drawn[name] = min(range(12), key=lambda h: (centres[h][0] - int(x)) ** 2 + (centres[h][1] - float(y)) ** 2)
    chart = engine.compute_chart(datetime(1988, 9, 22, 8, 30) - timedelta(hours=5.5), 18.5204, 73.8567)      # invented person, Pune
    english = dict(zip(names.split(), "Su Mo Ma Me Ju Ve Sa Ra Ke".split()))
    assert "letter-spacing" not in svg or path == PATH
    assert {english[n]: h for n, h in drawn.items()} == {n[:2]: (g.sign - chart["lagna_sign"]) % 12 for n, g in chart["grahas"].items()}
    assert len(set(drawn.values())) == 9       # one planet per house: the owner wants an uncrowded sample


@pytest.mark.parametrize("path,name,pages", [(PATH, "life-blueprint-sample", {6, 7}), (PATH_HI, "life-blueprint-sample-hi", {5, 6})])
def test_every_sample_page_shown_or_opened_exists(path, name, pages):
    s = _source(path)
    shown = {(n, int(p)) for n, p in re.findall(r"/static/(life-blueprint-sample(?:-hi)?)-(\d\d)\.jpg", s)}
    assert shown == {(name, p) for p in pages} and {int(n) for n in re.findall(r'data-p="(\d+)"', s)} == pages <= set(ms.PICKS[name])
    assert f"'/static/{name}-' + " in s                              # the full-size view opens the same language
    assert all(os.path.exists(os.path.join(ROOT, "static", f"{name}-{p:02d}.jpg")) for p in pages)


@pytest.mark.parametrize("rid", ["AbC123xyz_-9"])
@BOTH
def test_reminder_link_comes_back_to_this_page(rid, path):
    assert winback.build_path("blueprint", path, rid) == f"{path}?rid={rid}"
    with open(os.path.join(ROOT, "static", "ax-restore.js"), encoding="utf-8") as f:
        assert f"'{path}': 'blueprint'" in f.read()


def test_scroll_and_button_events_reach_the_events_table(client):
    import db_v2
    ok = [("scroll", "25"), ("scroll", "50"), ("scroll", "75")] + [("button_click", x) for x in re.findall(r'data-ev="([^"]+)"', _source())]
    assert len(ok) == 10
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
    ok = {"Axtroshastra", "ENG", "ACubeD", "Global", "Cultnuts", "IIT", "IIM", "NASA", "JPL", "PDF", "PIN", "UPI", "AM", "PM",
          "Razorpay", "WhatsApp", "support", "axtroshastra", "com"}
    s = _source(PATH_HI)
    attrs = " ".join(re.findall(r'(?:alt|aria-label|placeholder|content)="([^"]*[\u0900-\u097f][^"]*)"', s))
    assert set(re.findall(r"[A-Za-z]{2,}", _visible(s) + " " + attrs)) <= ok
    script = re.sub(r"//.*", "", s[s.index("var REPORT_ID"):])
    assert not [x for x in re.findall(r"'([^'\n]*)'", script) if re.search(r"[A-Za-z]{3,} [A-Za-z]{2,}", x)]   # messages built by the script
    styled = s[s.index("<style>"):s.index("</style>")]
    assert re.findall(r"letter-spacing:[^;}]*", styled) == []      # spacing splits Devanagari


def test_both_pages_run_the_same_script():
    """Only words may differ, so a fix in one file cannot be forgotten in the other."""
    def bones(path):
        s = _source(path)
        s = re.sub(r"\s*//.*", "", s[s.index("var REPORT_ID"):]).replace("life-blueprint-sample-hi-", "life-blueprint-sample-")
        s = re.sub(r"  var SIGN_HI = .*\n", "", s).replace("SIGN_HI[teaser.moon_sign_en]", "teaser.moon_sign_en")
        s = s.replace("c.name_hi || c.name;", "c.name;").replace("(c.name_hi ? c.name + ', ' : '') + (c.region || c.country || '')", "c.region || c.country || ''")
        s = s.replace("city.name_hi || b.place", "b.place")
        return re.sub(r"'(?:[^'\\\n]|\\.)*'", lambda m: "T" if re.search(r"[\u0900-\u097f]|[A-Z]?[a-z]+[ .…]|^'[A-Z][a-z]+'$", m[0]) else m[0], s)
    assert bones(PATH) == bones(PATH_HI)
    pay = {"pay_499", "pay_499_retry", "get_my_report_sticky"}
    assert all(pay <= set(re.findall(r'data-ev="([^"]+)"', _source(p))) for p in (PATH, PATH_HI))


def test_the_switch_links_the_two_pages():
    for path, other in ((PATH, PATH_HI), (PATH_HI, PATH)):
        sw = re.search(r'<div id="axlang".*?</div>', _source(path))[0]
        assert re.search(rf'<a class="on" href="{path}"', sw) and re.search(rf'<a href="{other}"', sw)


def test_order_from_the_hindi_page_makes_a_hindi_report(client):
    r = client.post("/api/kundli", json={"name": "मीरा", "gender": "female", "dob": "1991-08-19", "tob": "07:40", "time_quality": "T0",
                                         "place": "Pune, Maharashtra", "lat": 18.5204, "lon": 73.8567, "tz": "Asia/Kolkata",
                                         "phone": "+919137205519", "product": "blueprint", "variant": PATH_HI})
    assert r.status_code == 200, r.text
    rec = api.get_report(r.json()["report_id"])
    assert rec["payload"]["meta"]["lang"] == "hi" and api._order_amount_paise(rec) == 49900
    assert "आपका जीवन ब्लूप्रिंट" in api._render_for("blueprint", rec["payload"])
