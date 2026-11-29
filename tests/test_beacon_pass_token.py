"""The one-time free-pass link (?pass=<token>) unlocks a paid report, so it must never be stored in the first-party events table.

Found by the Relationship Harmony Vastu audit (round 1, finding 9): the beacon sent location.search before the page stripped the token.
Fix: beacon.clean_page_url() removes `pass` server-side before anything is stored, and the Relationship Harmony page takes the token out of
the address bar in a script at the very top of <head>, before the analytics code can read the URL.
"""
from pathlib import Path

import beacon

ROOT = Path(__file__).resolve().parent.parent


def test_the_pass_token_is_removed_from_a_page_url():
    assert beacon.clean_page_url("/en/relationship-harmony-vastu?pass=SECRET123") == "/en/relationship-harmony-vastu"
    assert beacon.clean_page_url("/en/vastu-career?pass=SECRET123&utm_source=ad") == "/en/vastu-career?utm_source=ad"
    assert beacon.clean_page_url("/p?utm_source=a&pass=SECRET&utm_medium=b#frag") == "/p?utm_source=a&utm_medium=b#frag"
    assert beacon.clean_page_url("/p?PASS=SECRET") == "/p"                                   # parameter name is case-insensitive


def test_a_url_without_a_pass_is_returned_unchanged():
    for u in (None, "", "/", "/en/numerology?utm_source=a&utm_campaign=b", "/blog/passport-tips", "/p?bypass=1&compass=2"):
        assert beacon.clean_page_url(u) == u, u


def test_a_malformed_url_never_keeps_the_token():
    out = beacon.clean_page_url("http://[bad?pass=SECRET")
    assert "SECRET" not in (out or ""), out


def test_the_relationship_harmony_page_strips_the_token_before_the_analytics_block():
    html = (ROOT / "pages" / "relationship-harmony-vastu.html").read_text(encoding="utf-8")
    strip = html.index("window.__rhPass=")
    assert strip < html.index("ANALYTICS (the standard block"), "the pass must be removed before gtag/fbq/Clarity can read the URL"
    assert "history.replaceState(null,''," in html[strip:strip + 400]
    assert "var PASS=window.__rhPass||''" in html                                            # the page still uses the token (from memory)
