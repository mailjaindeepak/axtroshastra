"""Life Blueprint report: wheel tags and dated periods use one set of words, the ones the landing page promises
(owner, 29 Dec 2026). English: Favourable / Steady / Watch. Hindi: अच्छा / स्थिर / ध्यान ज़रूरी."""
import copy
import html as htmllib
import re

import pytest

import blueprint_hi_report as hi
import markets
from products import compute_blueprint
from report_view import _BLUEPRINT_WHEEL_COLOR, render_blueprint

# Between them these charts have all three tags, and all three on career, whose page explains the tag in words.
BIRTHS = [("1991-08-19", "07:40"), ("1984-09-18", "23:45"), ("1995-09-20", "00:30"), ("1987-06-14", "07:30"), ("1975-02-03", "13:10")]


def _text(html):
    html = re.sub(r"<(script|style)\b.*?</\1>|<!--.*?-->", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", html)))


@pytest.fixture(scope="module")
def charts():
    out = [compute_blueprint("Asha Rao", dob, tob, 5.5, 18.5204, 73.8567) for dob, tob in BIRTHS]
    assert {t for c in out for t in c["wheel"].values()} == {"thriving", "building", "watch"}
    return out


def test_english_report_uses_the_landing_page_words(charts):
    for c in charts:
        text = _text(render_blueprint(c))
        assert not re.search(r"\bThriving\b|\bBuilding (?:right now|·)|reads Building|why Building|\bFavorable\b", text)
        assert "Favourable · Steady · Watch" in text
        assert "Favourable-versus-cautious windows" in text and not re.search(r"[{}]", text)      # no unfilled template code
        words = {"thriving": "Favourable", "building": "Steady", "watch": "Watch"}
        assert text.count(" right now. ") >= 10 and f"why {words[c['wheel']['career']]}" in text
        for tag in set(c["wheel"].values()):
            assert f"{words[tag]} right now." in text


def _tags(html):
    """The word on every dated period, and the three cards on the page that explains the rule."""
    periods = re.findall(r'<div class="yrs">(?:Current|Next) period <span class="tlrange">[^<]*</span></div><div><span class="tag [^"]*">([^<]+)</span>', html, flags=re.S)
    later = re.findall(r'<div class="note"><b>([^<]+)</b> from ', html)
    rule = html[html.index(">How every tag was set</h2>"):]
    return periods, later, re.findall(r'<div class="sch">([^<]+)</div>', rule)[:3]


def test_every_dated_period_and_rule_card_uses_the_same_words(charts):
    seen = set()
    for c in charts:
        periods, later, rule = _tags(render_blueprint(c))
        kinds = {r["kind"] for d in c["area_detail"].values() if d for r in d.get("ad_phases") or []}
        assert len(periods) >= 9 and set(periods + later) <= {"Favourable", "Steady", "Watch"}
        assert rule == ["Favourable", "Steady", "Watch"]
        seen |= kinds
    assert seen == {"favorable", "steady", "watch"}


def test_page_4_key_has_the_wheel_colours_and_worked_example_uses_the_words(charts):
    words = {"thriving": "Favourable", "building": "Steady", "watch": "Watch"}
    for c in charts:
        html = render_blueprint(c)
        key = html[html.index('<div class="sfoot">', html.index("<!-- 04 LIFE WHEEL -->")):]
        assert re.findall(r"background:(#\w{6});[^>]*></span>(\w+)", key)[:3] == [(_BLUEPRINT_WHEEL_COLOR[k], w) for k, w in words.items()]
        assert f"so the tag reads {words[c['wheel']['career']]}." in html


def test_a_line_explains_a_heading_that_differs_from_the_current_period(charts):
    """Only where they differ, once per chapter, quoting that chapter's own heading (owner, 29 Dec 2026)."""
    same = {"favorable": "thriving", "steady": "building", "watch": "watch"}
    words = {"thriving": "Favourable", "building": "Steady", "watch": "Watch"}
    seen = set()
    for c in charts:
        areas = [a for a in c["wheel"] if a != "timing"]
        want = [c["wheel"][a] for a in areas if same[c["area_detail"][a]["ad_phases"][0]["kind"]] != c["wheel"][a]]
        seen |= {len(want) > 0, len(want) == len(areas)}
        got = re.findall(r'<div class="note tagnote"[^>]*>&ldquo;(\w+) right now&rdquo; combines your birth chart with your current period; '
                         r'the tag below is for the period alone\.</div>', render_blueprint(c))
        assert sorted(got) == sorted(words[t] for t in want)
        h = copy.deepcopy(c)
        h["meta"]["lang"] = "hi"
        got = re.findall(r'<div class="note tagnote"[^>]*>&ldquo;([^&]+)&rdquo; में आपकी जन्म-कुंडली', hi.render_blueprint_hi(h))
        assert sorted(got) == sorted(hi.VERDICT_BADGE_HI[t] for t in want)
        for a in areas:                                             # a report stored without dated periods still opens
            h["area_detail"][a]["ad_phases"] = []
        assert "tagnote" not in render_blueprint(h) and "tagnote" not in hi.render_blueprint_hi(h)
    assert seen == {True, False}                                   # the charts cover a mismatch and a match


def test_reason_never_calls_the_placement_steady(charts):
    """Steady is a tag now: "a steady, average placement, which is why it reads Watch" contradicts itself."""
    for c in charts:
        assert "steady, average placement" not in render_blueprint(c)


def test_us_report_uses_american_spelling(charts):
    c = copy.deepcopy(charts[0])
    c["meta"]["name"] = "Asha Favourable"                    # what the buyer typed is never respelled
    c["meta"]["market"] = markets.US
    text = _text(render_blueprint(c))
    assert "Favorable · Steady · Watch" in text and "Favourable" not in text.replace("Asha Favourable", "")
    assert "Asha Favourable" in text and "Asha Favorable" not in text


def test_hindi_report_uses_one_word_for_steady(charts):
    assert hi.VERDICT_BADGE_HI == {"thriving": "अभी स्थिति अच्छी है", "building": "अभी स्थिति स्थिर है", "watch": "अभी थोड़ा ध्यान ज़रूरी है"}
    assert hi.VERDICT_WORD_HI == {"thriving": hi.AD_KIND_LABEL_HI["favorable"], "building": hi.AD_KIND_LABEL_HI["steady"],
                                  "watch": hi.AD_KIND_LABEL_HI["watch"]}
    for c in charts:
        c = copy.deepcopy(c)
        c["meta"].update(lang="hi", name="आशा राव")
        html_out = hi.render_blueprint_hi(c)
        text = _text(html_out)
        assert "स्थिति सामान्य है" not in text and "स्थिति को सामान्य" not in text and "यहाँ स्थिति सामान्य" not in text
        assert "अच्छा स्थिर ध्यान ज़रूरी" in text                      # legend under the wheel
        rule = html_out[html_out.index("हर टैग एक ही खुले नियम"):]
        assert re.findall(r'<div class="sch">([^<]+)</div>', rule)[:3] == ["अच्छा", "स्थिर", "ध्यान ज़रूरी"]
