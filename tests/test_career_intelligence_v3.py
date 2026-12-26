"""/en/career-intelligence-v3: the no-preview test variant (docs/career-intelligence-v3-page-spec.md).
The browser side of the funnel is covered by tests/e2e/career_intelligence_v3.spec.js."""
import os
import re
from datetime import datetime, timedelta

import api
import engine
import winback
from test_hindi_leakage import _sweep

PATH = "/en/career-intelligence-v3"
HI = "/hi/career-intelligence-v3"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUYER = {"name": "Variant Tester", "dob": "1984-05-18", "tob": "07:45", "time_quality": "T0", "place": "Pune",
         "product": "career_intelligence", "variant": PATH, "phone": "+919811437731"}


def _visible(html):
    html = re.sub(r"<(script|style)\b.*?</\1>|<!--.*?-->", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_page_is_served_but_never_ranked(client):
    html = client.get(PATH).text
    assert '<meta name="robots" content="noindex,follow">' in html
    assert f'rel="canonical" href="https://www.axtroshastra.com{PATH}"' in html
    assert PATH not in client.get("/sitemap.xml").text


def test_the_two_languages_point_at_each_other(client):
    for path, lang in ((PATH, "en"), (HI, "hi")):
        r = client.get(path)
        assert r.status_code == 200 and f'<html lang="{lang}">' in r.text
        assert '<meta name="robots" content="noindex,follow">' in r.text
        assert f'rel="canonical" href="https://www.axtroshastra.com{path}"' in r.text
        for code, to in (("en", PATH), ("hi", HI), ("x-default", PATH)):
            assert f'hreflang="{code}" href="https://www.axtroshastra.com{to}"' in r.text
        assert path not in client.get("/sitemap.xml").text
        assert f'class="on" href="{path}"' in r.text


def test_hindi_page_has_the_same_parts_as_english(client):
    en, hi = client.get(PATH).text, client.get(HI).text
    for pattern in (r'\bid="([^"]+)"', r'<section class="([^"]+)"', r'data-p="(\d+)"', r'href="#(i-[a-z-]+)"'):
        assert re.findall(pattern, en) == re.findall(pattern, hi), pattern
    assert set(re.findall(r"₹(\d+)", _visible(hi))) == set(re.findall(r"₹(\d+)", _visible(en)))


def test_buttons_are_named_the_same_in_both_languages(client):
    en, hi = (re.findall(r'data-ev="([^"]+)"', client.get(p).text) for p in (PATH, HI))
    assert en == hi and len(set(en)) == len(en) == 10
    assert all(re.fullmatch(r"[a-z0-9_]{1,40}", x) for x in en)      # the label format /api/event accepts


def test_hindi_page_has_no_english_left_and_no_flagged_words(client):
    assert _sweep(client.get(HI).text) == []
    with open(os.path.join(ROOT, "pages", "career-intelligence-v3.hi.html"), encoding="utf-8") as f:
        text = _visible(f.read())
    assert not re.findall("कैंसर|चिंता|तनाव|सेहत|स्वास्थ्य|बीमार|इलाज|मानसिक", text)
    for claim in ("★", "4.7", "नासा", "NASA", "JPL"):
        assert claim not in text, claim


def test_hindi_sample_pages_and_kundli_exist(client):
    html = client.get(HI).text
    for n in {int(n) for n in re.findall(r'data-p="(\d+)"', html)}:
        assert client.get(f"/static/career-intel-sample-hi-{n:02d}.jpg").status_code == 200, n
    assert "/static/ci-v3-kundli-hi.svg" in html and client.get("/static/ci-v3-kundli-hi.svg").status_code == 200


def test_a_hindi_buyer_gets_the_hindi_report(client):
    rid = client.post("/api/kundli", json={**BUYER, "variant": HI, "phone": "+919811437733"}).json()["report_id"]
    assert client.post(f"/api/_demo_pay/{rid}").status_code == 200
    html = client.get(f"/report/{rid}").text
    assert html.count('<section class="page') == 59 and "आपके करियर के 9 सवाल" in html
    assert winback.build_path("career_intelligence", HI, "abc12345") == f"{HI}?rid=abc12345"


def test_shared_funnel_pieces_are_there(client):
    html = client.get(PATH).text
    for part in ('id="kundliForm"', "startPayment", 'id="axConsent"', "checkout.razorpay.com", "/static/ax-restore.js"):
        assert part in html, part


def test_only_provable_proof(client):
    """Owner, 26 Dec 2026: no ratings, counts, reviews or countdown on this page.
    The struck MRP of 999 was then asked for by the owner."""
    text = _visible(client.get(PATH).text)
    for claim in ("★", "4.7", "15,058", "14,200", "reports generated", "NASA", "JPL", "offer ends", "Loved by"):
        assert claim not in text, claim


def test_mrp_and_no_address_in_who_is_behind_it(client):
    html = client.get(PATH).text
    assert html.count('MRP <s>₹999</s>') == 2
    behind = html.split("Who is behind it</h3>")[1].split("</div>")[0]
    assert "Capital Greens" not in behind and "110015" not in behind


def test_every_icon_used_exists(client):
    html = client.get(PATH).text
    used = set(re.findall(r'href="#(i-[a-z-]+)"', html))
    assert used and used == set(re.findall(r'<symbol id="(i-[a-z-]+)"', html))


def test_no_flagged_words_in_the_page_copy():
    with open(os.path.join(ROOT, "pages", "career-intelligence-v3.html"), encoding="utf-8") as f:
        text = _visible(f.read())
    bad = r"\b(anxi\w*|stress\w*|depress\w*|panic\w*|trauma\w*|therap\w*|counsel\w*|well-?being|wellness|burnout|overwhelm\w*|" \
          r"cop(?:e|ing)|heal\w*|diagnos\w*|symptom\w*|disorder\w*|treat\w*|cure\w*|remed\w*|patients?|clinic\w*|medic\w*|doctor\w*)\b"
    assert not re.findall(bad, text, flags=re.I)


def test_every_sample_page_shown_exists(client):
    html = client.get(PATH).text
    pages = {int(n) for n in re.findall(r'data-p="(\d+)"', html)}
    assert pages
    for n in pages:
        assert client.get(f"/static/ci-v3-page-{n:02d}.webp").status_code == 200, n


def test_background_art_exists_in_every_section(client):
    html = client.get(PATH).text
    for url in set(re.findall(r"url\('(/static/[^']+)'\)", html)):
        assert client.get(url).status_code == 200, url
    for section in re.findall(r'<section class="band.*?</section>', html, flags=re.S):
        assert 'class="art ' in section, section[:60]


def test_sample_kundli_matches_the_engine(client):
    """The North Indian kundli is a static drawing: every planet must sit in the house the engine puts it in."""
    assert "/static/ci-v3-kundli.svg" in client.get(PATH).text
    svg = client.get("/static/ci-v3-kundli.svg").text
    centres = [(150, 80), (225, 48), (265, 95), (218, 125), (265, 215), (225, 258),
               (150, 228), (75, 258), (35, 215), (82, 125), (35, 95), (75, 48)]          # _H_PLANET, house 1 first
    drawn = {}
    for x, y, name in re.findall(r'<text x="(\d+)" y="([\d.]+)"[^>]*>(Su|Mo|Ma|Me|Ju|Ve|Sa|Ra|Ke)(?:\(R\))?</text>', svg):
        drawn[name] = min(range(12), key=lambda h: (centres[h][0] - int(x)) ** 2 + (centres[h][1] - float(y)) ** 2)
    chart = engine.compute_chart(datetime(1984, 5, 18, 7, 45) - timedelta(hours=5.5), 18.5204, 73.8567)   # Pune
    assert drawn == {n[:2]: (g.sign - chart["lagna_sign"]) % 12 for n, g in chart["grahas"].items()}


def test_price_on_the_page_is_the_price_charged(client):
    rid = client.post("/api/kundli", json=BUYER).json()["report_id"]
    paise = api._order_amount_paise(api.get_report(rid))
    html = client.get(PATH).text
    assert f"var PRICE = {paise // 100};" in html
    assert set(re.findall(r"<s>(.*?)</s>", html)) == {"₹999"}          # the MRP, always struck through
    unstruck = re.sub(r"<s>.*?</s>", " ", html)
    assert set(re.findall(r"₹(\d+)", _visible(unstruck))) == {str(paise // 100)}


def test_a_buyer_gets_the_59_page_report_the_page_promises(client):
    rid = client.post("/api/kundli", json={**BUYER, "phone": "+919811437732"}).json()["report_id"]
    assert client.post(f"/api/_demo_pay/{rid}").status_code == 200
    html = client.get(f"/report/{rid}").text
    assert html.count('<section class="page') == 59
    assert "Your 9 career questions, answered" in html
    assert "Your next chapter" in html and "Swiss Ephemeris" in html


def test_winback_link_comes_back_to_this_page():
    assert winback.build_path("career_intelligence", PATH, "abc12345") == f"{PATH}?rid=abc12345"


def test_form_start_is_saved_in_the_events_table(client):
    """/api/event answers 200 even when the save fails, so look at the row itself."""
    url = PATH + "?utm_source=facebook&utm_campaign=ci-v3-form-start"
    assert client.post("/api/event", json={"event": "form_start", "page_url": url}).status_code == 200
    conn = api.db_v2.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM events WHERE event_name='form_start' AND page_url=%s", (url,))
            assert cur.fetchone()[0] == 1
    finally:
        conn.close()
