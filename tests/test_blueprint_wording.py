"""Life Blueprint report: wheel tags and dated periods use one set of words, the ones the landing page promises
(owner, 29 Dec 2026). English: Favourable / Steady / Watch. Hindi: अच्छा / स्थिर / ध्यान ज़रूरी."""
import copy
import html as htmllib
import re

import pytest

import blueprint_hi_report as hi
import markets
from products import compute_blueprint
from report_view import render_blueprint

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
        words = {"thriving": "Favourable", "building": "Steady", "watch": "Watch"}
        assert text.count(" right now. ") >= 10 and f"why {words[c['wheel']['career']]}" in text
        for tag in set(c["wheel"].values()):
            assert f"{words[tag]} right now." in text


def test_us_report_uses_american_spelling(charts):
    c = copy.deepcopy(charts[0])
    c["meta"]["market"] = markets.US
    text = _text(render_blueprint(c))
    assert "Favorable · Steady · Watch" in text and "Favourable" not in text


def test_hindi_report_uses_one_word_for_steady(charts):
    assert hi.VERDICT_WORD_HI == {"thriving": hi.AD_KIND_LABEL_HI["favorable"], "building": hi.AD_KIND_LABEL_HI["steady"],
                                  "watch": hi.AD_KIND_LABEL_HI["watch"]}
    for c in charts:
        c = copy.deepcopy(c)
        c["meta"].update(lang="hi", name="आशा राव")
        text = _text(hi.render_blueprint_hi(c))
        assert "स्थिति सामान्य है" not in text and "स्थिति को सामान्य" not in text and "यहाँ स्थिति सामान्य" not in text
        assert "अच्छा स्थिर ध्यान ज़रूरी" in text                      # legend under the wheel
