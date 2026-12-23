"""/us/life-blueprint: the USD Life Blueprint landing (docs/usd-pages-plan.md).

Owner decisions (18 Dec 2026): English only, canonical to /en/life-blueprint, not in the sitemap,
$24.99 struck / $9.99 price, email required + WhatsApp optional. The route stays dark (404) until
US_PAGES_ENABLED=1, because /api/order still creates INR orders on the India account."""
import json
import os

def test_us_page_is_dark_by_default(client, monkeypatch):
    monkeypatch.delenv("US_PAGES_ENABLED", raising=False)
    assert client.get("/us/life-blueprint").status_code == 404


def test_us_page_served_when_enabled(client, monkeypatch):
    monkeypatch.setenv("US_PAGES_ENABLED", "1")
    r = client.get("/us/life-blueprint")
    assert r.status_code == 200
    html = r.text
    assert '<link rel="canonical" href="https://www.axtroshastra.com/en/life-blueprint">' in html
    assert 'name="robots"' not in html                     # canonical only, no noindex (owner)
    assert "hreflang" not in html                          # English only: no Hindi twin
    assert 'id="axlang"' not in html
    assert "₹" not in html
    # The page's own events are USD. (The injected site-wide Google Ads / X bridges still default to INR and send
    # generate_lead as 1 INR; that is shared tracking code, handled with the server-side currency work.)
    with open(os.path.join(os.path.dirname(__file__), "..", "pages", "us-life-blueprint.html"), encoding="utf-8") as fh:
        assert "INR" not in fh.read()
    assert "<s>$24.99</s> $9.99" in html
    assert "currency:'USD',value:9.99" in html            # begin_checkout + purchase
    assert 'id="f-email"' in html and 'id="f-whatsapp"' in html
    assert 'id="axConsent"' in html                        # served through the normal injection chain
    assert 'class="ps-explore"' not in html and 'class="explore"' not in html


def test_us_page_not_in_sitemap(client, monkeypatch):
    monkeypatch.setenv("US_PAGES_ENABLED", "1")
    assert "/us/" not in client.get("/sitemap.xml").text


def test_us_teaser_copy_has_no_rupee_and_no_quotes():
    path = os.path.join(os.path.dirname(__file__), "..", "static", "tv-jeevan-us.json")
    with open(path, encoding="utf-8") as fh:
        raw = fh.read()
    data = json.loads(raw)
    assert "₹" not in raw
    assert data["proof"]["reviews"] == []
    assert "$9.99" in data["cta"]["sticky"]
