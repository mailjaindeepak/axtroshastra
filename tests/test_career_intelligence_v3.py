"""/en/career-intelligence-v3: the no-preview test variant (docs/career-intelligence-v3-page-spec.md).
The browser side of the funnel is covered by tests/e2e/career_intelligence_v3.spec.js."""
import os
import re

import api
import winback

PATH = "/en/career-intelligence-v3"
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
    assert "hreflang" not in html                       # no Hindi twin yet: never point at a page that 404s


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
