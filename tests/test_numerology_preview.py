"""Complete Numerology Blueprint free preview: six pages, eight sections (A-H),
personal pages 1-4, static/locked pages 5-6, all pairs eligible, no leaks, safe CTA.
HTML-level tests run anywhere; the PDF test needs headless Chrome."""
import html
import re
from datetime import date

import pytest

import numerology
import numerology_preview as P

TODAY = date(2026, 11, 3)
PAGE = re.compile(r'<section class="page[^"]*">.*?</section>', re.S)


def _build(d=29, m=7, y=1990, name="Kiran Mehta", **kw):
    return P.build_preview(d, m, y, name, today=TODAY, **kw)


def _pages(r):
    return PAGE.findall(r["html"])


def _text(fragment):
    t = re.sub(r"<(style|script)[^>]*>.*?</\1>", " ", fragment, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t)))


# ------------------------------------------------------------------ structure
def test_always_exactly_six_pages():
    for d, m, y in ((29, 7, 1990), (22, 11, 2000), (1, 1, 1901), (9, 9, 1999)):
        r = _build(d, m, y)
        assert len(_pages(r)) == 6 and r["pages"] == 6


def test_all_pairs_always_eligible():
    for d in range(1, 29):
        for m in (1, 6, 12):
            r = P.build_preview(d, m, 1990, "Test", today=TODAY, registry={})
            assert r["eligible"] is True
            assert r["content_version"] == "blueprint_v1"


def test_eligible_regardless_of_registry_param():
    r = P.build_preview(29, 7, 1990, "Test", today=TODAY, registry={})
    assert r["eligible"] is True
    r2 = P.build_preview(29, 7, 1990, "Test", today=TODAY, registry=None)
    assert r2["eligible"] is True


# ------------------------------------------------------------------ page 1: core numbers (section A)
def test_page1_shows_name_dob_and_three_numbers():
    p = _pages(_build(29, 7, 1990))
    t = _text(p[0])
    assert "Kiran Mehta" in p[0]
    assert "Born 29 July 1990" in t
    assert "Mulank" in t and "Bhagyank" in t and "Namank" in t
    assert "Moon" in t and "Sun" in t and "Jupiter" in t


def test_page1_shows_mulank_bhagyank_namank_numbers():
    p = _pages(_build(29, 7, 1990, name="Kiran Mehta"))
    t = _text(p[0])
    assert ">2<" in p[0]  # Mulank 2
    assert ">1<" in p[0]  # Bhagyank 1 (via nc-num div)
    assert ">3<" in p[0]  # Namank 3 for Kiran Mehta


def test_page1_working_strings():
    p = _pages(_build(29, 7, 1990))
    t = _text(p[0])
    assert "2 + 9 = 11" in t
    assert "1 + 1" in t and "2" in t  # mulank reduce
    assert "Total 30" in t  # namank total


# ------------------------------------------------------------------ page 2: personality (sections B + C)
def test_page2_shows_archetype_and_strength():
    p = _pages(_build(29, 7, 1990))
    t = _text(p[1])
    assert "The Harmoniser" in t  # Mulank 2 archetype
    assert "Strength through sensitivity" in t  # tagline
    assert "read rooms" in t  # preview text
    assert "Bhagyank 1" in t  # strength heading
    assert "initiative" in t.lower()  # strength for number 1


def test_archetype_varies_with_mulank():
    p1 = _text(_pages(_build(1, 1, 2000))[1])
    p2 = _text(_pages(_build(29, 7, 1990))[1])
    assert "The Trailblazer" in p1
    assert "The Harmoniser" in p2
    assert p1 != p2


# ------------------------------------------------------------------ page 3: Lo Shu grid (section D)
def test_page3_lo_shu_grid_has_nine_cells():
    p = _pages(_build(29, 7, 1990))
    assert p[2].count("ls-cell") >= 9


def test_page3_lo_shu_summary():
    p = _pages(_build(29, 7, 1990))
    t = _text(p[2])
    assert "Present" in t and "Missing" in t
    assert "Active planes" in t


def test_page3_lo_shu_varies_with_dob():
    p1 = _pages(_build(29, 7, 1990))[2]
    p2 = _pages(_build(15, 3, 1985))[2]
    assert p1 != p2


# ------------------------------------------------------------------ page 4: career + lifecycle (sections E + F)
def test_page4_career_insight():
    p = _pages(_build(29, 7, 1990))
    t = _text(p[3])
    assert "Career personality" in t
    assert "Mulank 2" in t
    assert "diplomacy" in t.lower() or "collaboration" in t.lower()


def test_page4_three_year_snapshot():
    p = _pages(_build(29, 7, 1990))
    t = _text(p[3])
    assert "2026" in t  # current year
    assert "2027" in t  # next year
    assert "2028" in t  # year after
    assert "Now" in t  # current year badge


def test_page4_interplay_label():
    p = _pages(_build(29, 7, 1990, name="Kiran Mehta"))
    t = _text(p[3])
    assert any(w in t for w in ("Aligned", "Dynamic", "Contrasting"))


# ------------------------------------------------------------------ page 5: locked chapters (section G)
def test_page5_shows_ten_chapter_teasers():
    p = _pages(_build())[4]
    t = _text(p)
    assert "Personality Portrait" in t
    assert "Career" in t
    assert "Relationships" in t
    assert "Lo Shu Grid" in t
    assert "Personal Growth" in t
    assert p.count("chap-card") >= 10


def test_page5_is_static_across_all_dobs():
    base = None
    for d, m, y in ((29, 7, 1990), (22, 11, 2000), (1, 1, 1901), (9, 9, 1999)):
        p5 = _pages(_build(d, m, y))[4]
        if base is None:
            base = p5
        assert p5 == base, (d, m, y)


# ------------------------------------------------------------------ page 6: CTA (section H)
def test_page6_is_static_across_all_dobs():
    base = None
    for d, m, y in ((29, 7, 1990), (22, 11, 2000), (1, 1, 1901), (9, 9, 1999)):
        p6 = _pages(_build(d, m, y))[5]
        if base is None:
            base = p6
        assert p6 == base, (d, m, y)


def test_page6_shows_price_and_cta():
    p = _pages(_build(cta_url="/en/numerology-checkout"))[5]
    t = _text(p)
    assert "₹999" in t
    assert 'data-action="checkout"' in p
    assert P.CTA_HEAD in t


def test_page6_confirmed_list_price(monkeypatch):
    p = _pages(_build(cta_url="/en/numerology-checkout"))[5]
    t = _text(p)
    assert "₹1,999" in t and "₹999" in t
    assert "You save ₹1,000" in t
    assert '<s class="was">' in p


def test_page6_no_list_price_when_owner_turns_it_off(monkeypatch):
    import mulank_pricing
    monkeypatch.setattr(mulank_pricing, "MULANK_LIST_PRICE_CONFIRMED", False)
    p = _pages(_build(cta_url="/en/numerology-checkout"))[5]
    t = _text(p)
    assert "₹999" in t
    assert "₹1,999" not in t
    assert "You save" not in t


def test_always_shows_checkout_button():
    r = _build(cta_url="/en/numerology-checkout")
    assert r["html"].count('data-action="checkout"') >= 1


# ------------------------------------------------------------------ security: no leaks in locked/static pages
def test_locked_pages_have_no_names_or_dates():
    r = _build(29, 7, 1990, name="Kiran Mehta")
    for p in _pages(r)[4:]:
        t = _text(p)
        for w in ("Kiran", "Mehta", "1990", "July"):
            assert w not in t, f"'{w}' leaked in locked page"
    raw = "".join(_pages(r)[4:])
    assert "Kiran" not in raw and "Mehta" not in raw and "1990" not in raw


def test_locked_pages_have_no_planet_names():
    r = _build(29, 7, 1990)
    planets = ("Sun", "Moon", "Jupiter", "Rahu", "Mercury", "Venus",
               "Ketu", "Saturn", "Mars")
    for p in _pages(r)[4:]:
        t = _text(p)
        for w in planets:
            assert w not in t, f"'{w}' leaked in locked page"


def test_locked_pages_have_no_hidden_data():
    raw = "".join(_pages(_build(29, 7, 1990))[4:])
    assert "<!--" not in raw
    assert "display:none" not in raw
    assert 'type="hidden"' not in raw


def test_document_has_no_pii_in_head_and_is_noindex():
    doc = _build(name="Kiran Mehta")["html"]
    head = doc[:doc.index("<body>")]
    assert "Kiran" not in head and "1990" not in head
    assert 'name="robots" content="noindex,nofollow"' in head
    assert "no-referrer" in head


# ------------------------------------------------------------------ XSS / input validation
def test_name_escaped_cleaned_and_validated():
    p1 = _pages(_build(name='<script>alert(1)</script>"&\'Z'))[0]
    assert "<script>" not in p1 and "&lt;script&gt;" in p1
    assert 'data-slot="name">A B<' in _pages(_build(name="A\n\t  B"))[0]
    for bad in ("", "   ", None, "x" * 81):
        with pytest.raises(ValueError):
            _build(name=bad)
    assert "x" * 80 in _pages(_build(name="x" * 80))[0]


def test_bad_dob_rejected():
    for args in ((31, 2, 1990), (1, 1, 2999), (1, 13, 1990), (1, 1, 1899)):
        with pytest.raises(numerology.NumerologyInputError):
            P.build_preview(*args, "Name", today=TODAY)


@pytest.mark.parametrize("bad", [
    "javascript:alert(1)", "//evil.example/x", "http://insecure.test",
    "data:text/html,x", " /x",
])
def test_unsafe_cta_url_rejected(bad):
    with pytest.raises(ValueError):
        _build(cta_url=bad)


def test_cta_url_is_escaped():
    p6 = _pages(_build(cta_url='https://pay.example/c?a=1&b="2"'))[5]
    assert "&amp;b=&quot;2&quot;" in p6


def test_cta_without_url_is_a_button():
    p6 = _pages(_build())[5]
    assert '<button type="button" class="pv-cta wide" data-action="checkout"' in p6


# ------------------------------------------------------------------ content correctness
def test_personal_pages_vary_across_dobs():
    p_a = _pages(_build(29, 7, 1990))[:4]
    p_b = _pages(_build(15, 3, 1985))[:4]
    for i in range(4):
        assert p_a[i] != p_b[i], f"page {i+1} should differ"


def test_no_fear_based_messaging():
    r = _build(cta_url="/en/numerology-checkout")
    low = _text(r["html"]).lower()
    for w in ("countdown", "hurry", "only today", "limited time",
              "last chance", "expires", "left in stock"):
        assert w not in low, f"fear-based: {w}"


def test_pair_key_format():
    r = _build(29, 7, 1990)
    assert r["pair_key"] == "2-1"


def test_price_from_pricing_module():
    import mulank_pricing as pr
    assert P.inr(pr.MULANK_PRICE_PAISE) == "₹999"
    assert P.inr(pr.MULANK_LIST_PRICE_PAISE) == "₹1,999"
    assert P._PRICE_TXT == "₹999"


def test_build_preview_signature_accepts_legacy_params():
    r = P.build_preview(29, 7, 1990, "Test", today=TODAY,
                        waitlist_consent_text="text", registry={},
                        preorder={"enabled": True, "promise": "soon"},
                        refund_href="/refund")
    assert r["eligible"] is True and r["pages"] == 6


# ------------------------------------------------------------------ PDF (needs Chrome)
def test_pdf_is_six_pages_with_no_leaked_data():
    fitz = pytest.importorskip("pymupdf")
    pdf = P.render_pdf(_build(cta_url="/en/numerology-checkout")["html"])
    if not pdf:
        pytest.skip("headless Chrome not available")
    doc = fitz.open(stream=pdf, filetype="pdf")
    assert len(doc) == 6
    for i in (4, 5):
        body = re.sub(r"₹\d+", "", doc[i].get_text())
        assert "Kiran" not in body and "1990" not in body
    meta = " ".join(str(v) for v in (doc.metadata or {}).values())
    assert "Kiran" not in meta and "1990" not in meta
