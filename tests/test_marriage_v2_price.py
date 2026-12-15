"""marriage-v2 price: ₹499, shown with a struck MRP of ₹999 (owner, 15 Dec 2026).

Covers both languages (/en/marriage-v2 and /hi/marriage-v2) on the three places the
price lives: the server price that /api/order charges, the visible page copy, and the
value the funnel tracking reports. Other marriage funnels must keep their own price.
"""
import itertools
import re

import pytest

import api

KUNDLI = {"name": "Price Buyer", "dob": "1992-03-14", "tob": "07:45",
          "time_quality": "T0", "place": "Delhi", "gender": "female"}
_phones = itertools.count(1)
V2_PATHS = ("/en/marriage-v2", "/hi/marriage-v2")


def _rec(variant):
    return {"payload": {"meta": {"variant": variant}}}


# ------------------------------------------------------------------ server price
def test_marriage_v2_constant_is_499_rupees():
    assert api.MARRIAGE_V2_PRICE_PAISE == 49900


@pytest.mark.parametrize("variant", V2_PATHS)
def test_marriage_v2_order_amount_is_499(variant):
    assert api._order_amount_paise(_rec(variant)) == 49900


@pytest.mark.parametrize("variant,expected", [
    ("/en/marriage-v3", 49900), ("/hi/marriage-v3", 49900),     # v3 is a separate funnel: unchanged
    ("/en/marriage-v4", 19900), ("/hi/marriage-v4", 19900),     # v4 keeps its own ₹199
    ("direct", 49900), ("", 49900),                              # /en/marriage and unknown -> default ₹499
])
def test_other_marriage_funnels_keep_their_price(variant, expected):
    assert api._order_amount_paise(_rec(variant)) == expected


def test_product_price_beats_marriage_v2_variant():
    # A product-priced report is never re-priced by the marriage-v2 variant.
    assert api._order_amount_paise({"product": "vyapar", **_rec("/en/marriage-v2")}) == api.VYAPAR_PRICE_PAISE


# ------------------------------------------------------------------ real order path
class _Rzp:
    def __init__(self):
        self.orders = []
        outer = self

        class order:
            @staticmethod
            def create(d):
                outer.orders.append(d)
                return {"id": "order_" + d["receipt"][-30:], "amount": d["amount"], "currency": d["currency"]}
        self.order = order


@pytest.fixture
def rz(monkeypatch):
    s = _Rzp()
    monkeypatch.setattr(api, "rzp_client", lambda: s)
    for name in ("_pregenerate_pdf_task", "_generate_narrative_task"):
        monkeypatch.setattr(api, name, lambda *a, **k: None)
    return s


@pytest.mark.parametrize("variant", V2_PATHS)
def test_order_endpoint_charges_499_for_marriage_v2(client, rz, variant):
    phone = "98712399%02d" % next(_phones)
    r = client.post("/api/kundli", json={**KUNDLI, "variant": variant, "phone": phone})
    assert r.status_code == 200, r.text
    o = client.post("/api/order", json={"report_id": r.json()["report_id"], "phone": phone})
    assert o.status_code == 200, o.text
    assert o.json()["amount"] == 49900
    assert rz.orders[-1]["amount"] == 49900 and rz.orders[-1]["currency"] == "INR"


# ------------------------------------------------------------------ page copy + tracking
@pytest.mark.parametrize("path", V2_PATHS)
def test_marriage_v2_page_shows_499_with_999_mrp(client, path):
    html = client.get(path).text
    assert '₹999</s> ₹499' in html                      # struck MRP + offer price on the CTAs
    assert not re.search(r"₹99(?!\d)", html)            # the old price is gone everywhere
    assert html.count("₹999") == html.count("₹999</s>"), "₹999 may only appear as the struck-through MRP"


@pytest.mark.parametrize("path", V2_PATHS)
def test_marriage_v2_tracking_reports_499(client, path):
    html = client.get(path).text
    assert "gtag('event','begin_checkout',{currency:'INR',value:499})" in html
    assert "fbq('track','Purchase',{value:499,currency:'INR'}" in html
    assert "transaction_id:REPORT_ID,currency:'INR',value:499}" in html
    assert "value:99}" not in html


def test_marriage_v2_og_title_shows_499(client):
    assert "Marriage Timing Report ₹499" in client.get("/en/marriage-v2").text


def test_old_499_review_removed_from_marriage_v2(client):
    assert "This 499 report" not in client.get("/en/marriage-v2").text


# ------------------------------------------------------------------ compatibility: same price and MRP
COMPAT_PATHS = ("/en/compatibility", "/hi/compatibility")


@pytest.mark.parametrize("path", COMPAT_PATHS)
def test_compatibility_server_price_is_499(path):
    assert api._order_amount_paise({"product": "milan", **_rec(path)}) == 49900


@pytest.mark.parametrize("path", COMPAT_PATHS)
def test_compatibility_page_and_tracking_show_499_with_999_mrp(client, path):
    html = client.get(path).text
    assert "₹999</s>" in html and "&#8377;999</s> &#8377;499" in html
    assert "₹249" not in html and "&#8377;249" not in html and "value:249" not in html
    assert "gtag('event','begin_checkout',{currency:'INR',value:499})" in html
    assert "fbq('track','Purchase',{value:499,currency:'INR'}" in html
