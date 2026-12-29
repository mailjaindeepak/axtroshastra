"""/en and /hi/career-intelligence-v4: the v3 page sold at the full MRP of Rs 999
(docs/career-intelligence-v3-page-spec.md). The page itself is covered by test_career_intelligence_v3.py."""
import re

import pytest

import api
import winback
from test_career_intelligence_v3 import BUYER, _visible

EN, HI = "/en/career-intelligence-v4", "/hi/career-intelligence-v4"


@pytest.mark.parametrize("path,phone", [(EN, "+919811437751"), (HI, "+919811437752")])
def test_page_shows_999_and_999_is_charged(client, path, phone):
    rid = client.post("/api/kundli", json={**BUYER, "variant": path, "phone": phone}).json()["report_id"]
    rec = api.get_report(rid)
    assert api._order_price(rec) == (99900, "INR")
    assert api._tracking_price(rec) == (999.0, "INR")
    html = client.get(path).text
    assert "var PRICE = 999;" in html and "<s>" not in html
    assert set(re.findall(r"₹(\d+)", _visible(html))) == {"999"}
    assert "499" not in _visible(html) and "pay_499" not in html


@pytest.mark.parametrize("variant", ["/en/career-intelligence", "/hi/career-intelligence", "/en/career-intelligence-v3",
                                     "/hi/career-intelligence-v3", "direct"])
def test_other_career_pages_stay_at_499(variant):
    assert api._order_amount_paise({"product": "career_intelligence", "payload": {"meta": {"variant": variant}}}) == 49900


@pytest.mark.parametrize("path,lang", [(EN, "en"), (HI, "hi")])
def test_page_is_unranked_and_stays_on_v4(client, path, lang):
    html = client.get(path).text
    assert f'<html lang="{lang}">' in html and '<meta name="robots" content="noindex,follow">' in html
    assert f'rel="canonical" href="https://www.axtroshastra.com{path}"' in html
    assert f'class="on" href="{path}"' in html and f'href="{HI if path == EN else EN}"' in html
    assert not re.search(r'(href|content)="[^"]*career-intelligence-v3', html)   # no link out to the Rs 499 page
    assert path not in client.get("/sitemap.xml").text
    assert winback.build_path("career_intelligence", path, "abc12345") == f"{path}?rid=abc12345"
