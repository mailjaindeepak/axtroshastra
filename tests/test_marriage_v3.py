"""Integration tests for /en/marriage-v3 and /hi/marriage-v3 — the parent-voice
variant of marriage-v2 (copy rewritten for a
parent asking about their child's marriage timing). Unlike v2 it has no preview step:
the form goes straight to Razorpay (owner, 22 Dec 2026)."""

_TRACKERS = ("G-NKRQM1HJ97", "1133766182500475", "clarity.ms/tag")


def test_marriage_v3_en_serves_200(client):
    r = client.get("/en/marriage-v3")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]


def test_marriage_v3_hi_serves_200(client):
    r = client.get("/hi/marriage-v3")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]


def test_marriage_v3_en_has_parent_voice_copy(client):
    html = client.get("/en/marriage-v3").text
    assert "When will my child" in html
    assert "Enter your child's name" in html
    assert "Get their report" in html


def test_marriage_v3_hi_has_parent_voice_copy(client):
    html = client.get("/hi/marriage-v3").text
    assert "मेरे बच्चे की शादी" in html
    assert "अपने बच्चे का नाम दर्ज करें" in html


def test_marriage_v3_en_seo_tags(client):
    html = client.get("/en/marriage-v3").text
    assert "<title>" in html and "</title>" in html
    assert 'name="description"' in html
    assert "<h1>" in html
    assert 'rel="canonical" href="https://www.axtroshastra.com/en/marriage-v3"' in html


def test_marriage_v3_hi_seo_tags(client):
    html = client.get("/hi/marriage-v3").text
    assert "<title>" in html and "</title>" in html
    assert 'name="description"' in html
    assert "<h1>" in html
    assert 'rel="canonical" href="https://www.axtroshastra.com/hi/marriage-v3"' in html


def test_marriage_v3_pages_have_all_trackers(client):
    for path in ("/en/marriage-v3", "/hi/marriage-v3"):
        html = client.get(path).text
        for t in _TRACKERS:
            assert t in html, f"{path} missing tracker {t}"
        assert html.count("clarity.ms/tag") == 1


def test_marriage_v3_funnel_posts_to_api_kundli(client):
    # The v3 form must submit to the same /api/kundli endpoint as v2 — the
    # funnel logic is byte-identical, only display copy differs.
    html = client.get("/en/marriage-v3").text
    assert "/api/kundli" in html
    assert 'id="kundliForm"' in html


def test_marriage_v3_does_not_affect_marriage_v2(client):
    # Regression guard: adding v3 must not change v2's copy or routes.
    en = client.get("/en/marriage-v2").text
    hi = client.get("/hi/marriage-v2").text
    assert "When will I <em>get married?</em>" in en
    assert "शादी <em>कब</em> होगी?" in hi
    assert 'href="/en/marriage-v2"' in en
    assert 'href="/hi/marriage-v2"' in hi


def _after_kundli(html):
    """The submit step's code from the kundli result to the end of runKundliAndPay."""
    start = html.index("async function runKundliAndPay(dob, waPhone, sig){")
    return html[start:html.index("function renderTeaser(t){", start)]


def test_marriage_v3_goes_straight_to_razorpay_after_the_form(client):
    # Owner, 22 Dec 2026: the parent page skips the preview; once the kundli is built the
    # form opens Razorpay (startPayment), as it did before the Sep 2026 preview step.
    for path in ("/en/marriage-v3", "/hi/marriage-v3"):
        step = _after_kundli(client.get(path).text)
        assert "if(kundliOk) renderTeaser(teaserData);" not in step, path
        assert "startPayment();" in step and "window.__v3Sig = sig;" in step, path


def test_marriage_v3_reopens_payment_instead_of_building_a_second_report(client):
    # Razorpay closed, then the button tapped again with the same details: reuse the kundli.
    for path in ("/en/marriage-v3", "/hi/marriage-v3"):
        html = client.get(path).text
        assert "if(REPORT_ID && window.__v3Sig === sig){ startPayment(); return; }" in html, path
        assert "runKundliAndPay(dob, waPhone, sig);" in html, path


def test_marriage_v3_winback_link_still_shows_the_preview(client):
    # The ?rid= win-back link (static/ax-restore.js) still draws the preview, where a returning visitor taps to pay.
    for path in ("/en/marriage-v3", "/hi/marriage-v3"):
        assert "window.__renderTeaser = renderTeaser;" in client.get(path).text, path


def test_marriage_v2_keeps_its_preview_step(client):
    for path in ("/en/marriage-v2", "/hi/marriage-v2"):
        assert "if(kundliOk) renderTeaser(teaserData);" in client.get(path).text, path
