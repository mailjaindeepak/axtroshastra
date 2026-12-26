"""Business Growth (vyapar) price: Rs 499, struck from Rs 999 (owner, 26 Dec 2026), the same on the server, both pages and both homes."""
import os
import re

import pytest

import api


def _page(name):
    with open(os.path.join(api.PAGES_DIR, name), encoding="utf-8") as f:
        return f.read()


def test_the_server_price_is_499():
    assert api.VYAPAR_PRICE_PAISE == 49900
    assert api._order_amount_paise({"product": "vyapar", "payload": {}}) == 49900


@pytest.mark.parametrize("name", ["business-growth.html", "business-growth.hi.html"])
def test_both_language_pages_show_only_the_new_price_and_mrp(name):
    html = _page(name)
    assert set(re.findall(r"₹(\d+)", html)) == {"499", "999"}
    assert set(re.findall(r"\bvalue:(\d+)", html)) == {"499"}      # what the ad pixels are told


@pytest.mark.parametrize("name,label", [("home.html", "Business Growth Report"), ("home.hi.html", "व्यापार ग्रोथ रिपोर्ट")])
def test_the_homepage_cards_show_the_new_price(name, label):
    assert f"{label} · <s>₹999</s> ₹499" in _page(name)
