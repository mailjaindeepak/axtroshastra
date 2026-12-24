"""/hi/career-intelligence: Hindi page, Hindi free preview, Hindi paid report."""
import json
import re
from pathlib import Path

import career_growth_report as cg
import career_intelligence_hi as ci_hi
import career_intelligence_report as ci

ROOT = Path(__file__).parent.parent
EN, HI = "/en/career-intelligence", "/hi/career-intelligence"
_ALLOWED = {"Axtroshastra", "PDF", "JPL", "IIT", "IIM", "WhatsApp", "ENG", "DNA", "AM", "PM",
            "ACubeD", "Global", "CSP", "DLF", "support", "axtroshastra", "com", "www"}
FORM = {"name": "जाँच", "dob": "1988-03-14", "tob": "10:30", "time_quality": "T0", "place": "Jaipur",
        "product": "career_intelligence", "variant": HI}


def _latin(html):
    html = re.sub(r"<(script|style|svg)\b.*?</\1>|<!--.*?-->", " ", html, flags=re.S)
    return set(re.findall(r"[A-Za-z]{2,}", re.sub(r"""<(?:"[^"]*"|'[^']*'|[^>"'])+>""", " ", html))) - _ALLOWED


def test_page_source_and_preview_copy_have_no_stray_english():
    assert not _latin((ROOT / "pages/career-intelligence.hi.html").read_text(encoding="utf-8"))
    copy = json.loads((ROOT / "static/tv-ci-hi.json").read_text(encoding="utf-8"))
    assert not _latin(" ".join(_strings(copy)))


def _strings(x):
    if isinstance(x, str):
        return [x]
    return [s for v in (x.values() if isinstance(x, dict) else x) for s in _strings(v)]


def test_language_switch_and_hreflang_on_both_pages(client):
    for path, own in ((EN, "en"), (HI, "hi")):
        html = client.get(path).text
        assert f'<html lang="{own}">' in html
        assert f'<link rel="canonical" href="https://www.axtroshastra.com{path}">' in html
        for lang, p in (("en", EN), ("hi", HI), ("x-default", EN)):
            assert f'hreflang="{lang}" href="https://www.axtroshastra.com{p}"' in html
        switch = html.split('id="axlang"')[1].split("</div>")[0]
        assert f'class="on" href="{path}"' in switch and EN in switch and HI in switch
    assert HI in client.get("/sitemap.xml").text


def test_name_is_not_carried_across_the_switch():
    for f in ("career-intelligence.html", "career-intelligence.hi.html"):
        js = (ROOT / "pages" / f).read_text(encoding="utf-8").split("KEY='axtro_ci_state'")[1].split("</script>")[0]
        assert "'f-dd'" in js and "f-name" not in js


def test_nothing_still_says_the_paid_report_is_in_english():
    for f in ("pages/career-intelligence.hi.html", "static/tv-ci-hi.json", "explore_block.py"):
        assert "अंग्रेज़ी में" not in (ROOT / f).read_text(encoding="utf-8"), f


def test_no_ratings_or_reviews_on_the_hindi_page():
    both = (ROOT / "pages/career-intelligence.hi.html").read_text(encoding="utf-8") + \
           (ROOT / "static/tv-ci-hi.json").read_text(encoding="utf-8")
    for claim in ("4.7★", "4.7/5", "★", "25,000", "reviews"):
        assert claim not in both


def test_every_teaser_text_has_a_hindi_value():
    assert set(ci_hi.ARCHETYPE_HI) == set(ci_hi.ARCHETYPE_BLURB_HI) == set(ci.ARCHETYPES)
    assert set(ci_hi.PHASE_HI) == set(ci.MD_TO_PHASE.values())
    source = (ROOT / "career_intelligence_report.py").read_text(encoding="utf-8")
    decisions = set(re.findall(r'name = "(The [^"]+)"', source.split("def _decision_style")[1].split("return")[0]))
    assert set(ci_hi.DECISION_HI) == decisions
    for traits in cg.ABOUT_YOU_TRAITS:
        for key, value in traits.items():
            assert value in ci_hi._TRAITS[key], value


def test_hindi_order_gives_a_hindi_preview_and_report(client):
    d = client.post("/api/kundli", json={**FORM, "place": "जयपुर", "lat": 26.9124, "lon": 75.7873, "tz": "Asia/Kolkata"}).json()
    t = d["teaser"]
    shown = [t[k] for k in ("archetype", "archetype_blurb", "phase", "decision_style", "current_md", "quote")] + list(t["about_you"].values())
    assert not [s for s in shown if re.search("[A-Za-z]", s)]
    assert client.get("/api/report/" + d["report_id"]).json()["teaser"]["archetype"] == t["archetype"]
    assert client.post(f"/api/_demo_pay/{d['report_id']}").status_code == 200
    html = client.get(f"/report/{d['report_id']}").text
    assert html.count('<section class="page') == 59 and '<html lang="hi">' in html
    assert t["archetype"] in html
    assert "return axPdfDl(event)" in html and 'onclick="axShare()">WhatsApp पर शेयर करें' in html
    assert not _latin(html)


def test_english_order_still_gives_the_english_report(client):
    d = client.post("/api/kundli", json={**FORM, "variant": EN}).json()
    assert client.post(f"/api/_demo_pay/{d['report_id']}").status_code == 200
    html = client.get(f"/report/{d['report_id']}").text
    assert html.count('<section class="page') == 59 and '<html lang="en">' in html
    assert "Your career verdict" in html and "आपके करियर का निष्कर्ष" not in html


def test_english_preview_is_unchanged(client):
    t = client.post("/api/kundli", json={**FORM, "variant": EN}).json()["teaser"]
    assert t["archetype"] in ci.ARCHETYPES
