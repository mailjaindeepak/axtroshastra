"""The Hindi Career Intelligence report: every text translated for every lagna, and chart claims come from the buyer's chart."""
import logging
import random
import re
from datetime import datetime
from html import unescape

import pytest

import career_intelligence_hi_data as data
import career_intelligence_hi_report as hi
import career_intelligence_report as ci
from career_growth_hi import PLANET_NAME_HI

LAGNAS = ["Mesha", "Vrishabha", "Mithuna", "Karka", "Simha", "Kanya", "Tula", "Vrischika", "Dhanu", "Makara", "Kumbha", "Meena"]


def _chart(seed):
    r = random.Random(seed)
    return ci.compute_career_intelligence(
        "जाँच नाम", f"{r.randint(1952, 2005)}-{r.randint(1, 12):02d}-{r.randint(1, 28):02d}", f"{r.randint(0, 23):02d}:{r.randint(0, 59):02d}",
        5.5, r.uniform(9, 32), r.uniform(70, 92), place="जयपुर", as_of=datetime(2026, 12, 24))


CHARTS = [_chart(s) for s in range(150)]
for _i, _name in enumerate(ci.ARCHETYPES):       # two archetypes never come up in thousands of random charts, so set each one by hand
    _p = _chart(1000 + _i)
    _p["archetype"].update(name=_name, blurb=ci.ARCHETYPE_BLURB[_name])
    CHARTS.append(_p)


def _visible(html):
    html = re.sub(r"<(script|style)\b.*?</\1>|<!--.*?-->", " ", html, flags=re.S)
    labels = " ".join(re.findall(r'(?:aria-label|alt|title)="([^"]*)"', html))
    return unescape(re.sub(r"<[^>]+>", " ", html)) + " " + labels


def test_the_charts_cover_all_lagnas_and_every_branch():
    assert len({p["ref_sign"] for p in CHARTS}) == len(LAGNAS)
    assert {p["archetype"]["name"] for p in CHARTS} == set(ci.ARCHETYPES)
    assert {p["phase"]["md_lord"] for p in CHARTS} == set(PLANET_NAME_HI)
    assert {p["three_year"]["peak_year"] for p in CHARTS} == {1, 2, 3}
    assert len({(p["decision_style"]["deliberate"], p["decision_style"]["evidence"]) for p in CHARTS}) == 4


def test_no_english_is_left_and_no_text_is_missing(caplog):
    with caplog.at_level(logging.ERROR, logger="axtro.career_intelligence_hi"):
        for p in CHARTS:
            html = hi.render_career_intelligence_hi(p)
            assert html.count('<section class="page') == 59 and "\x00" not in html
            left = re.findall(r"[A-Za-z]+", re.sub(r"(?i)(www\.)?axtroshastra(\.com)?", "", _visible(html)))
            assert not left, (p["person"]["dob"], left[:10])
    assert not [r.getMessage() for r in caplog.records]


def test_sample_customer_text_is_replaced_by_the_buyers_chart():
    """The English report prints these for every buyer; the Hindi one must read them from the payload."""
    for p in CHARTS:
        text = re.sub(r"\s+", " ", _visible(hi.render_career_intelligence_hi(p)))
        assert f'{PLANET_NAME_HI[p["phase"]["md_lord"]]} की महादशा चल रही है, जो {p["phase"]["ends"]} के आसपास' in text
        assert re.search(rf'बड़े कदम का सबसे अच्छा फल साल {p["three_year"]["peak_year"]} में', text)
        assert hi.ARCHETYPE_HI[p["archetype"]["runner_up"]] in text


def _with_scores(scores, dob):
    p = _chart(5)
    p["person"]["dob"] = dob
    for band, score in zip(p["life_stage"], scores):
        band["score"] = score
    return re.sub(r"\s+", " ", _visible(hi.render_career_intelligence_hi(p)))


@pytest.mark.parametrize("scores,says,never", [
    ((60, 80, 70, 70), ["45–50 की पट्टी सबसे ऊँची है"], ["45–60"]),
    ((64, 74, 74, 74), ["45–60 की पट्टियाँ सबसे ऊँची हैं", "किसी एक दौर तक सीमित नहीं"], ["45–50 की उम्र", "जल्दी आते हैं"]),
    ((74, 60, 74, 74), ["40–45 और 50–60 की पट्टियाँ"], ["40–60"]),
    ((60, 60, 60, 60), ["चारों पट्टियाँ बराबर हैं", "रफ़्तार चारों दौर में एक-सी है", "40–60 की उम्र में रफ़्तार एक-सी"],
     ["सबसे मज़बूत दौर", "सबसे ज़्यादा बढ़त का दौर", "सबसे ऊँचा दौर"]),
])
def test_life_stage_pages_agree_when_scores_tie(scores, says, never):
    text = _with_scores(scores, "1990-03-14")
    assert not [s for s in says if s not in text] and not [n for n in never if n in text]


@pytest.mark.parametrize("dob,past", [("1976-12-24", True), ("1976-12-25", False), ("1965-05-04", True), ("1990-01-01", False)])
def test_a_buyer_past_the_peak_is_not_told_to_plan_for_it(dob, past):
    """Peak 45-50, report made on 2026-12-24: turning 50 that day counts as past."""
    text = _with_scores((60, 80, 70, 70), dob)
    assert ("अब उसका पूरा इस्तेमाल करें" in text) is past and ("बड़ी योजनाएँ उसे" in text) is not past


@pytest.mark.parametrize("ends,says", [(2044, "अभी शुरू हुआ है"), (2039, "अभी इतना समय है"), (2028, "पूरा होने वाला है")])
def test_running_period_text_follows_its_years(ends, says):
    p = _chart(5)
    p["phase"].update(md_lord="Saturn", ends=str(ends))      # 19-year period, report made in 2026
    p["person"]["dob"] = "1980-01-01"
    assert says in _visible(hi.render_career_intelligence_hi(p))


@pytest.mark.parametrize("lord,x", [("Saturn", 160), ("Jupiter", 228), ("Rahu", 300)])
def test_journey_marker_follows_the_running_period(lord, x):
    p = _chart(5)
    p["phase"]["md_lord"] = lord
    assert f'<circle cx="{x}"' in hi._arc_svg(p).split("आप यहाँ हैं")[0].rsplit('r="8"', 1)[0][-40:]


def test_routing_picks_the_report_language():
    import api
    p = _chart(5)
    p["meta"]["lang"] = "hi"
    assert '<html lang="hi">' in api._render_for("career_intelligence", p)
    p["meta"]["lang"] = "en"
    assert api._render_for("career_intelligence", p) == ci.render_career_intelligence(p)


@pytest.mark.parametrize("product,lang,pdf,share", [
    ("career_intelligence", "hi", "PDF डाउनलोड करें", "WhatsApp पर शेयर करें"),
    ("career_intelligence", "en", "Download PDF", "Share on WhatsApp"),
    ("career_intelligence_v2", "en", "Download PDF", "Share on WhatsApp")])
def test_report_page_has_buttons_and_the_pdf_does_not(monkeypatch, product, lang, pdf, share):
    import api
    p = _chart(5)
    p["product"], p["meta"]["lang"] = product, lang
    monkeypatch.setattr(api, "get_report", lambda rid: {"paid": True, "payload": p})
    monkeypatch.setattr(api.users, "get_user_for_report", lambda *a: None)
    page = api.report_page("rid1").body.decode()
    assert re.search(rf'onclick="return axPdfDl\(event\);">\s*{pdf}</a>', page)
    assert f'onclick="axShare()">{share}</button>' in page and "window.print();return false;" not in page
    printed = api._full_report_html(p)
    assert "ax-dwbar" not in printed and share not in printed


def test_buyer_text_is_escaped_and_kept_as_typed():
    p = _chart(3)
    p["person"].update(name="Asha <b>Rao</b>", place="Pune & Co")
    html = hi.render_career_intelligence_hi(p)
    assert "Asha &lt;b&gt;Rao&lt;/b&gt;" in html and "Pune &amp; Co" in html and "<b>Rao</b>" not in html


@pytest.mark.parametrize("english,hindi", data.TEMPLATES)
def test_every_template_uses_the_same_slots_in_both_languages(english, hindi):
    slots = dict(x.split(":") for x in re.findall(r"\{(\w+:\w+)\}", english))
    dropped = set(slots) - set(re.findall(r"\{(\w+)\}", hindi))
    # allowed: a year that the date range next to it already names
    assert all(slots[d] == "YEAR" and "RANGE" in slots.values() for d in dropped), dropped
    assert set(re.findall(r"\{(\w+)\}", hindi)) <= set(slots)
    assert all(v in data.SLOTS or v in hi._NUMERIC for v in slots.values())


def test_no_health_vocabulary():
    words = "तनाव|चिंता|दबाव|सेहत|स्वास्थ्य|इलाज|बीमार|मानसिक|डॉक्टर|रोग|दवा|थकान|घबरा|बेचैन|ऊँच-नीच"
    everything = " ".join([*data.TEXT.values(), *(h for _, h in data.TEMPLATES), *(v for t in data.SLOTS.values() for v in t.values())])
    assert not re.findall(words, everything + " ".join(_visible(hi.render_career_intelligence_hi(p)) for p in CHARTS[:20]))
