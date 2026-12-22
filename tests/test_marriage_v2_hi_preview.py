"""/hi/marriage-v2 free preview must match /en/marriage-v2 section for section, in Devanagari.

* The Hindi page's sample card (cloned into the post-submit preview) has the same
  cards, classes and ids, in the same order, as the English one.
* /api/kundli adds Devanagari "_hi" twins to the marriage teaser for /hi/ funnels
  (shaadi_hi.teaser_hi_twins), built only from the existing dictionaries; every twin
  resolves for every sign/planet/rule, with no Latin letters.
"""
import itertools
import random
import re
from pathlib import Path

import pytest

import engine
import shaadi_hi

PAGES = Path(__file__).parent.parent / "pages"
_LATIN = re.compile(r"[A-Za-z]")
_ALLOWED = {"Axtroshastra", "PDF", "NASA", "JPL", "IIT", "IIM", "D9", "WhatsApp"}


def _sample_card(name):
    html = (PAGES / name).read_text(encoding="utf-8-sig")
    m = re.search(r'<section class="premium-sample" id="sampleReport".*?</section>', html, re.S)
    assert m, name
    return m.group(0)


def test_hi_sample_card_has_same_structure_as_en():
    attrs = lambda s: re.findall(r'(?:class|id)="[^"]*"', s)
    assert attrs(_sample_card("marriage-v2.hi.html")) == attrs(_sample_card("marriage-v2.html"))


def test_hi_sample_card_text_is_devanagari():
    card = re.sub(r"<(svg|style)\b.*?</\1>", " ", _sample_card("marriage-v2.hi.html"), flags=re.S)
    text = re.sub(r"<[^>]+>", " ", card)
    stray = {w for w in re.findall(r"[A-Za-z][A-Za-z0-9]*", text)} - _ALLOWED
    assert not stray, stray


def test_hi_preview_js_fills_every_card_from_hi_twins():
    html = (PAGES / "marriage-v2.hi.html").read_text(encoding="utf-8-sig")
    for key in ("personality_hi", "partner_hi", "past_summary_hi", "planets_hi",
                "current_dasha_hi", "dasha_till_hi", "moon_sign_hi", "lagna_sign_hi", "sun_sign_hi"):
        assert "t." + key in html, key
    for pc in ("pc-cv-name", "pc-cv-dob", "pc-kundli", "pc-md", "pc-sun-line", "pc-past-periods",
               "pc-windows-list", "pc-partner-badge", "pc-dk-desc", "pc-meeting"):
        assert pc in html, pc


def _charts():
    rnd = random.Random(20261222)
    for i in range(48):
        dob = "%d-%02d-%02d" % (rnd.randint(1970, 2005), rnd.randint(1, 12), rnd.randint(1, 28))
        tob = "%02d:%02d" % (rnd.randint(0, 23), rnd.randint(0, 59))
        yield engine.compute_report("T", dob, tob, 5.5, 26.9, 75.8, female=bool(i % 2),
                                    time_quality=("T0", "T2", "T3")[i % 3])


def _strings(o):
    if isinstance(o, dict):
        for v in o.values():
            yield from _strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from _strings(v)
    else:
        yield o


def test_teaser_twins_are_complete_and_devanagari():
    for r in _charts():
        tw = shaadi_hi.teaser_hi_twins(r["teaser"])
        assert len(tw["planets_hi"]) == len(r["teaser"]["chart"]["planets"])
        assert len(tw["past_summary_hi"]["periods"]) == len(r["teaser"]["past_summary"]["periods"])
        for s in _strings(tw):
            assert s, (r["teaser"]["dob"], tw)
            assert not _LATIN.search(s), s


def test_teaser_twins_cover_every_dictionary_entry():
    from jyotish_maps import VENUS_STYLE
    from report_view import SIGN_PARTNER, DK_PARTNER
    for line in engine._LAGNA_PERSONA:
        assert shaadi_hi._persona_hi(line) and not _LATIN.search(shaadi_hi._persona_hi(line))
    lines = (list(VENUS_STYLE.values()) + list(SIGN_PARTNER.values()) + list(DK_PARTNER.values())
             + list(engine._SIGN_PARTNER_SHORT.values()) + engine._MEETING_SHORT
             + [d for k, d in engine.RULE_DESC.items() if engine.RULE_PTS[k] > 0]
             + ["No dasha connection to the 7th house in this period"])
    for line in lines:
        assert shaadi_hi._hi_or_blank(line), line


def test_teaser_twins_tolerate_an_empty_teaser():
    tw = shaadi_hi.teaser_hi_twins({})
    assert tw["planets_hi"] == {} and tw["past_summary_hi"] == {"periods": []}


# ------------------------------------------------------------------ /api/kundli wiring (needs the DB)
_phones = itertools.count(1)
KUNDLI = {"name": "Preview Hindi", "dob": "1997-04-22", "tob": "09:30",
          "time_quality": "T0", "place": "Jaipur", "gender": "female"}


@pytest.mark.parametrize("variant,has_twins", [("/hi/marriage-v2", True), ("/en/marriage-v2", False)])
def test_api_kundli_adds_hi_twins_only_for_hindi_funnels(client, variant, has_twins):
    phone = "98712477%02d" % next(_phones)
    r = client.post("/api/kundli", json={**KUNDLI, "variant": variant, "phone": phone})
    assert r.status_code == 200, r.text
    t = r.json()["teaser"]
    assert ("personality_hi" in t) is has_twins
    assert t["moon_sign_en"]                      # English fields are always kept as they were
    if has_twins:
        assert t["moon_sign_hi"] and not _LATIN.search(t["moon_sign_hi"])
        assert t["partner_hi"]["meeting"] and t["current_dasha_hi"]
