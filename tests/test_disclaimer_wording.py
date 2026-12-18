"""The legal disclaimers (site-wide footer, Career Intelligence copy, Terms page) must not name medical or mental-health
topics, even as denials: Meta classifies the site from page words (CLAUDE.md §5b). The catch-all "any other professional
advice" still covers them."""
import re
from pathlib import Path

import api

ROOT = Path(api.__file__).parent
FLAGGED_EN = r"medical|medicine|health|mental|psycholog|counsell?ing|therap|pregnan|diagnos|treatment"
FLAGGED_HI = r"चिकित्सा|स्वास्थ्य|मानसिक|मनोवैज्ञानिक|उपचार"


def _text(html):
    html = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S | re.I)
    return re.sub(r"<[^>]+>", " ", html)


def test_footer_disclaimers_name_no_health_topics():
    assert not re.search(FLAGGED_EN, _text(api._FOOTER_DISCLAIMER_EN), re.I)
    assert not re.search(FLAGGED_HI, _text(api._FOOTER_DISCLAIMER_HI))
    assert "legal, financial, investment" in api._FOOTER_DISCLAIMER_EN


def test_terms_and_career_intelligence_name_no_health_topics():
    for name in ("terms.html", "career-intelligence.html"):
        t = _text((ROOT / "pages" / name).read_text(encoding="utf-8"))
        hits = re.findall(r".{0,30}(?:%s).{0,30}" % FLAGGED_EN, t, re.I)
        assert not hits, (name, hits)


def test_terms_keep_the_catch_all_and_the_professional_advice_section():
    t = _text((ROOT / "pages" / "terms.html").read_text(encoding="utf-8"))
    assert "Not Professional Advice" in t and "Any other professional advice" in t
    assert "Legal advice" in t and "Financial or investment advice" in t
