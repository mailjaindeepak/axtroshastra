"""Complete Numerology Blueprint paid report: 15 chapters, ~21 pages,
shared VYAPAR theme, LLM narrative with bank fallback, no PII leaks, XSS safe."""
import html as html_mod
import re
from datetime import date

import pytest

import blueprint_report as R
import blueprint_bank as bank
import numerology

TODAY = date(2026, 12, 2)
PAGE = re.compile(r'<section class="page[^"]*">.*?</section>', re.S)


def _build(d=29, m=7, y=1990, name="Kiran Mehta", **kw):
    return R.build_report(d, m, y, name, today=TODAY, **kw)


def _pages(r):
    return PAGE.findall(r["html"])


def _text(fragment):
    t = re.sub(r"<(style|script)[^>]*>.*?</\1>", " ", fragment, flags=re.S)
    return re.sub(r"\s+", " ", html_mod.unescape(re.sub(r"<[^>]+>", " ", t)))


# ------------------------------------------------------------------ structure
def test_report_has_at_least_18_pages():
    r = _build()
    assert r["pages"] >= 18
    assert r["pages"] == len(_pages(r))


def test_valid_html_document():
    r = _build()
    assert r["html"].startswith("<!DOCTYPE html>")
    assert "</html>" in r["html"]
    assert "noindex,nofollow" in r["html"]
    assert "no-referrer" in r["html"]


def test_uses_vyapar_shared_theme():
    r = _build()
    assert "--sand:" in r["html"]
    assert "--gold:" in r["html"]
    assert "Fraunces" in r["html"]


# ------------------------------------------------------------------ cover
def test_cover_shows_name_and_archetype():
    p = _pages(_build())[0]
    assert "Kiran Mehta" in p
    assert "AXTROSHASTRA" in p
    assert "Mulank 2" in p
    assert "Bhagyank 1" in p
    assert "The Harmoniser" in p


# ------------------------------------------------------------------ chapter 1: core numbers
def test_ch1_core_numbers():
    p = _pages(_build())[1]
    t = _text(p)
    assert "CHAPTER 1" in p
    assert "Core Numbers" in t
    assert ">2<" in p and ">1<" in p and ">3<" in p
    assert "Moon" in t and "Sun" in t and "Jupiter" in t


# ------------------------------------------------------------------ chapter 2: personality
def test_ch2_personality():
    p = _pages(_build())[2]
    t = _text(p)
    assert "CHAPTER 2" in p
    assert "Personality Portrait" in t
    assert "The Harmoniser" in t


def test_ch2_varies_with_mulank():
    t1 = _text(_pages(_build(1, 1, 2000))[2])
    t2 = _text(_pages(_build(29, 7, 1990))[2])
    assert "The Trailblazer" in t1
    assert "The Harmoniser" in t2


# ------------------------------------------------------------------ chapter 3: name decoded
def test_ch3_name_decoded():
    p = _pages(_build())[3]
    t = _text(p)
    assert "CHAPTER 3" in p
    assert "Name Decoded" in t
    assert "Namank 3" in t
    assert "Compound 30" in t


# ------------------------------------------------------------------ chapter 4: lo shu grid (3 pages)
def test_ch4_lo_shu_grid():
    p = _pages(_build())[4]
    assert "CHAPTER 4" in p
    assert p.count("ls-cell") >= 9


def test_ch4_lo_shu_planes():
    p = _pages(_build())[5]
    assert "Deep Dive" in _text(p)
    assert "plane-row" in p


def test_ch4_lo_shu_numbers():
    p = _pages(_build())[6]
    assert "Grid Numbers" in _text(p)


# ------------------------------------------------------------------ chapters 5-9
def test_ch5_strengths():
    p = _pages(_build())[7]
    assert "CHAPTER 5" in p and "Strengths" in _text(p)


def test_ch6_career():
    p = _pages(_build())[8]
    assert "CHAPTER 6" in p and "Career" in _text(p)


def test_ch7_wealth():
    p = _pages(_build())[9]
    assert "CHAPTER 7" in p and "Wealth" in _text(p)


def test_ch8_relationships():
    p = _pages(_build())[10]
    assert "CHAPTER 8" in p and "Relationships" in _text(p)


def test_ch9_interplay():
    p = _pages(_build())[11]
    t = _text(p)
    assert "CHAPTER 9" in p and "Interplay" in t
    assert any(w in t for w in ("Aligned", "Dynamic", "Contrasting"))


# ------------------------------------------------------------------ chapter 10: 9-year timeline
def test_ch10_nine_years():
    pages = _pages(_build())
    all_yr = "".join(pages[12:15])
    for y in range(2026, 2035):
        assert str(y) in all_yr, f"Year {y} missing"


# ------------------------------------------------------------------ chapter 11: monthly guide
def test_ch11_twelve_months():
    pages = _pages(_build())
    all_mo = "".join(pages[15:17])
    for m in ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
              "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"):
        assert m in all_mo, f"Month {m} missing"


def test_ch11_starts_in_the_purchase_month_and_never_shows_past_months():
    r = R.build_report(29, 7, 1990, "Kiran Mehta", today=date(2026, 12, 24))
    guide = _text("".join(_pages(r)[15:17]))
    assert "from December 2026 to November 2027" in guide and "Your Next 12 Months" in guide
    shown = re.findall(r"\b([A-Z][a-z]{2}) (20\d\d) —", guide)
    assert shown == [("Dec", "2026")] + [(m, "2027") for m in
                     ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov")]


def test_personal_months_use_the_personal_year_of_their_own_calendar_year():
    ms = numerology.compute_personal_months(29, 7, 1990 + 36, 12)
    assert [(m["year"], m["month"]) for m in ms[:2]] == [(2026, 12), (2027, 1)]
    # 29 July: personal year 2026 = 11+7+10 = 28 -> 1, and 2027 = 11+7+11 = 29 -> 2 (checked by hand)
    assert ms[0]["number"] == 4                                # 1 + (1+2)
    assert ms[1]["number"] == 3                                # 2 + 1, not 1 + 1
    january = numerology.compute_personal_months(29, 7, 2026)   # a January purchase is still January to December
    assert [m["month"] for m in january] == list(range(1, 13)) and {m["year"] for m in january} == {2026}


# ------------------------------------------------------------------ chapters 12-15
def test_ch12_compounds():
    p = _pages(_build())[17]
    assert "CHAPTER 12" in p and "Compound" in _text(p)
    assert "29" in _text(p)


def test_ch13_growth():
    p = _pages(_build())[18]
    assert "CHAPTER 13" in p and "Growth" in _text(p)


def test_ch14_quick_reference():
    p = _pages(_build())[19]
    assert "CHAPTER 14" in p
    assert "ref-table" in p


def test_ch15_closing():
    p = _pages(_build())[20]
    assert "A Note for You" in _text(p)


# ------------------------------------------------------------------ narrative integration
def test_narrative_overrides_bank_text():
    mock = {"core_intro": "Custom LLM intro.", "personality": "Custom personality."}
    r = _build(narrative=mock)
    assert "Custom LLM intro." in r["html"]
    assert "Custom personality." in r["html"]


def test_bank_fallback_when_no_narrative():
    r = _build()
    arch = bank.archetype(2)
    assert arch["preview"] in _text(_pages(r)[2])


# ------------------------------------------------------------------ security
def test_no_pii_in_head():
    r = _build()
    head = r["html"][:r["html"].index("<body>")]
    assert "Kiran" not in head
    assert "1990" not in head


def test_xss_escaping():
    r = _build(name='<script>alert(1)</script>')
    assert "<script>alert" not in r["html"]
    assert "&lt;script&gt;" in r["html"]


# ------------------------------------------------------------------ variation
def test_different_dob_different_report():
    r1 = _build(29, 7, 1990)
    r2 = _build(15, 3, 1985, name="Deepak Jain")
    assert r1["html"] != r2["html"]


def test_bad_dob_rejected():
    for args in ((31, 2, 1990), (1, 1, 2999), (1, 13, 1990)):
        with pytest.raises(numerology.NumerologyInputError):
            R.build_report(*args, "Name", today=TODAY)


# ------------------------------------------------------------------ the PDF must not lose text (24 Dec 2026)
def test_report_carries_the_pdf_fit_and_the_page_fragment_does_not():
    import numerology_viewer
    html = R.build_report(2, 2, 2000, "Kim Lee")["html"]
    assert "nb-measure" in html and "beforeprint" in html
    assert "<script" not in numerology_viewer.render_fragment(html)["html"]


@pytest.mark.parametrize("dob", [(14, 3, 1991), (2, 2, 2000)])     # 2 Feb 2000: the most missing numbers
def test_no_text_is_cut_off_in_the_report_pdf(dob):
    """A print page is a fixed 830px with overflow hidden. June was missing from the monthly guide, December was cut short
    and headings were sliced off. Chrome leaves text it clips away out of the PDF, so every letter must be in there."""
    import collections
    import pdfgen
    fitz = pytest.importorskip("pymupdf")
    if not pdfgen.chrome_bin():
        pytest.skip("no Chrome")
    doc = R.build_report(*dob, "Kim Lee")["html"]
    data = pdfgen.generate(doc)
    assert data, "Chrome could not render the PDF"
    pdf = fitz.open(stream=data, filetype="pdf")
    assert len(pdf) == 21
    letters = lambda t: collections.Counter(c for c in t.lower() if c.isascii() and c.isalpha())
    body = re.sub(r"<(style|script|svg|title)\b.*?</\1>", " ", doc, flags=re.S)
    want = letters(html_mod.unescape(re.sub(r"<[^>]+>", " ", body)))
    lost = sum((want - letters(" ".join(p.get_text() for p in pdf))).values())
    assert lost <= 40, f"{lost} letters of the report are not in the PDF"      # a few ligatures may extract differently; the bug lost 300+
