"""Relationship Harmony Vastu paid report: 16 cards, personalisation, escaping, fixes that respect the flexibility, vocabulary.

Spec: docs/relationship-harmony-vastu-spec.md (section 11 lists the PENDING working defaults). These tests pin structure
and the spec's rules, not the final owner-approved wording. Deliberately does NOT import api.
"""
import itertools
import os
import re
from html import unescape

import pytest

import numerology
import relationship_harmony_report as rr
import relationship_harmony_vastu as rh

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
FLAGGED = (r"anxi", r"stress", r"depress", r"panic", r"trauma", r"therap", r"counsel", r"mental", r"well-?being", r"wellness",
           r"burn-?out", r"overwhelm", r"healing", r"\bheal\b", r"diagnos", r"symptom", r"disorder", r"treatment", r"\bcure\b",
           r"remedy", r"disease", r"illness", r"patient", r"clinical", r"medic", r"doctor", r"health", r"weight", r"\bdiet\b",
           r"pressure", r"\bcalm", r"relief", r"worry", r"worri", r"peace of mind")
PROMISES = (r"guarantee", r"will fix", r"will save", r"will bring", r"marriage", r"fertil", r"compatib", r"\bscore\b")
GENDERED = (r"\bhusband\b", r"\bwife\b", r"\bhe\b", r"\bshe\b", r"\bhis\b", r"\bher\b", r"\bgroom\b", r"\bbride\b")
CAREER_WORDS = (r"\bdesk\b", r"\bstudy\b", r"\bstudent", r"\bcareer\b", r"\bexam\b", r"Vastu Career")
PERSONA = ("Asha", "Rohan", "14 August", "27 March", "1996", "1994", "Mulank 5", "Mulank 9")
# Forbidden in any fix for a buyer whose bed cannot move (or whose direction is unknown, which is treated the same way).
# Each phrase is a way of telling someone to reposition the bed or its head end; "rotate" and "turn it" cover paraphrases.
# Mirrors and shelves are covered or moved, which is fine, so those verbs are NOT listed.
BED_MOVING = ("turn the bed", "turn your bed", "move the bed", "move your bed", "shift the bed", "shift your bed", "rotate",
              "turn the head", "turn it", "reposition", "swap the bed", "head end a little")
DOB_FOR = {n: f"2000-01-{n:02d}" for n in range(1, 10)}          # day 1 to 9 gives Mulank 1 to 9
DIRS = rh.DIR_OR_UNSURE
FLEX = rh.FLEXIBILITY


def meta(direction="W", flex="a_little", n=5, p=9, name="Kavya Menon", partner="Arjun Das"):
    return {"name": name, "partner_name": partner, "dob": DOB_FOR[n], "partner_dob": DOB_FOR[p],
            "bed_direction": direction, "bed_flexibility": flex}


def html_of(**kw):
    return rr.render_relationship_harmony({"meta": meta(**kw)})


def text_of(h):
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", h, flags=re.S)
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", t)))


def pages_of(h):
    return re.findall(r'<section class="page[^"]*">.*?</section>', h, re.S)


def page_text(h, n):
    return text_of(pages_of(h)[n - 1])


def strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from strings(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from strings(v)


# every direction x flexibility once, with Mulank pairs that cycle so all nine appear for BOTH partners
SPREAD = [(d, f, i % 9 + 1, (i * 2) % 9 + 1) for i, (d, f) in enumerate(itertools.product(DIRS, FLEX))]


def test_spread_really_covers_every_mulank_for_both_partners():
    assert {s[2] for s in SPREAD} == set(range(1, 10)) and {s[3] for s in SPREAD} == set(range(1, 10))
    assert {(s[0], s[1]) for s in SPREAD} == set(itertools.product(DIRS, FLEX))


# ---------------------------------------------------------------- structure
@pytest.mark.parametrize("d,f,n,p", SPREAD)
def test_exactly_16_cards_for_every_direction_and_flexibility(d, f, n, p):
    h = html_of(direction=d, flex=f, n=n, p=p)
    assert len(pages_of(h)) == 16 and h.count('<section class="page') == 16
    for k in range(3, 16):                                         # every content page ends with a Remember line like the mock
        assert "Remember" in page_text(h, k), k


def test_full_cross_of_direction_and_flexibility_for_one_pair():
    for d, f in itertools.product(DIRS, FLEX):
        assert len(pages_of(html_of(direction=d, flex=f, n=3, p=8))) == 16


def test_all_81_mulank_pairs_render_16_cards_with_their_own_numbers():
    for n, p in itertools.product(range(1, 10), repeat=2):
        h = html_of(n=n, p=p, name="Ira", partner="Sam")
        assert len(pages_of(h)) == 16
        assert f"Ira: Mulank {n}" in page_text(h, 10) and f"Sam: Mulank {p}" in page_text(h, 11)


def test_mulank_comes_from_numerology_for_real_birth_dates():
    for dob in ("1996-08-14", "1994-03-27", "1990-12-29", "2001-11-30", "1985-02-19"):
        m = numerology.compute_mulank(int(dob[8:]), int(dob[5:7]), int(dob[:4]))["mulank"]["number"]
        h = rr.render_relationship_harmony({"meta": dict(meta(), dob=dob, name="Nia")})
        assert f"Nia: Mulank {m}" in page_text(h, 10)


# ---------------------------------------------------------------- personalised, nothing from the mock persona
def test_no_mock_persona_or_other_product_wording_survives():
    for d, f, n, p in SPREAD:
        h = html_of(direction=d, flex=f, n=n, p=p, name="Kavya Menon", partner="Arjun Das")
        t = text_of(h)
        for s in PERSONA:
            if s in ("Mulank 5", "Mulank 9"):
                continue                                           # legitimately present when a buyer's own number is 5 or 9
            assert s not in h and s not in t, (s, d, f, n, p)
        for pat in CAREER_WORDS:
            assert not re.search(pat, t, re.I), (pat, d, f)
    h = html_of(n=2, p=3)                                          # neither number is 5 or 9, so neither string may appear
    assert "Mulank 5" not in h and "Mulank 9" not in h


def test_names_and_dates_come_from_the_payload():
    h = rr.render_relationship_harmony({"meta": dict(meta(), name="Zoya Khan", partner_name="Imran Ali",
                                                     dob="1987-06-21", partner_dob="1991-10-05")})
    c1, ty = page_text(h, 1), page_text(h, 16)
    assert "Zoya & Imran" in c1 and "Born 21 June 1987" in c1 and "5 October 1991" in c1
    assert "Thank you, Zoya and Imran" in ty and "Zoya: Mulank 3" in page_text(h, 10) and "Imran: Mulank 5" in page_text(h, 11)


def test_colours_follow_each_persons_own_mulank():
    for n in range(1, 10):
        h = html_of(n=n, p=(n % 9) + 1)
        want = [c[0] for c in rh.MULANK_COLOURS[n]]
        t = page_text(h, 10)
        assert all(w in t for w in want), (n, want)
    a, b = html_of(n=2, p=4), html_of(n=2, p=7)
    assert page_text(a, 10) == page_text(b, 10) and page_text(a, 11) != page_text(b, 11)


def test_shared_palette_is_derived_from_both_numbers():
    seen = set()
    for n, p in itertools.product(range(1, 10), repeat=2):
        s = rh.report_content(meta(n=n, p=p))["shared"]
        names = [x["name"] for x in s["swatches"]]
        assert len(names) == 3 and len(set(names)) == 3 and "Cream" in names, (n, p, names)
        assert names[0] in [c[0] for c in rh.MULANK_COLOURS[n]]
        seen.add(tuple(names))
        acc = {c[0] for c in rh.MULANK_COLOURS[n] + rh.MULANK_COLOURS[p] if c[3]}
        assert (s["accent"] is None) == (not acc)
    assert len(seen) > 20                                            # it really varies with the pair


def test_verdict_card_follows_the_bed_direction():
    for d in rh.DIRECTIONS:
        v = rh.VERDICT_BY_DIRECTION[d]
        t = page_text(html_of(direction=d), 3)
        assert f"Your head points {rh.DIR_NAME[d]}" in t and rh.LABELS[v] in t, d


def test_the_compass_arrow_is_rotated_to_the_buyers_direction():
    for d, deg in rr.DIRN.items():
        assert f"rotate({deg} 130 95)" in pages_of(html_of(direction=d))[2]


def test_not_sure_is_the_how_to_check_card_and_assumes_the_bed_cannot_move():
    base = html_of(direction="not_sure", flex="cannot")
    for f in FLEX:
        h = html_of(direction="not_sure", flex=f)
        t = page_text(h, 3)
        assert "First, find which way your heads point" in t and "compass app" in t
        assert "Your head points" not in t and "honest picture" not in t and "rotate(" not in pages_of(h)[2]
        assert "Vastu says" not in t
        for k in (5, 6, 7, 8, 9):
            assert page_text(h, k) == page_text(base, k), (f, k)
        assert "Until you know your head direction" in page_text(h, 9)


# ---------------------------------------------------------------- fixes respect the flexibility
@pytest.mark.parametrize("d", DIRS)
def test_buyer_who_cannot_move_the_bed_is_never_told_to_move_or_turn_it(d):
    c = rh.report_content(meta(direction=d, flex="cannot"))
    fix_blocks = [c["move"], c["cover_remove"], c["tonight"], c["in_place"], c["glance"], c["quiet"], c["use_corner"], c["verdict"]]
    for s in strings(fix_blocks):
        low = s.lower()
        for bad in BED_MOVING:
            assert bad not in low, (d, bad, s)
    h = html_of(direction=d, flex="cannot")
    for k in (3, 5, 6, 7, 8, 9, 13, 15):
        # page 9's approved headline "Can't move the bed? You don't have to." names the phrase only to reassure; it is not a fix
        txt = page_text(h, k).lower().replace("can't move the bed?", "")
        for bad in BED_MOVING:
            assert bad not in txt, (d, k, bad)


@pytest.mark.parametrize("d", DIRS)
def test_every_in_place_item_works_for_any_flexibility(d):
    for f in FLEX:
        for s in strings(rh.report_content(meta(direction=d, flex=f))["in_place"]["items"]):
            for bad in BED_MOVING:
                assert bad not in s.lower(), (d, f, s)


def test_flexibility_changes_the_fixes_where_it_can():
    # guards the forbidden-verb test against being vacuous: the movable cases do get a turn instruction
    for f in ("can_move", "a_little"):
        c = rh.report_content(meta(direction="N", flex=f))
        assert any("turn" in s.lower() for s in strings([c["move"], c["tonight"]])), f
    c = rh.report_content(meta(direction="N", flex="cannot"))
    assert not any("turn" in s.lower() for s in strings([c["move"], c["tonight"]]))


def test_every_direction_and_flexibility_gets_a_full_set_of_fixes():
    for d, f in itertools.product(DIRS, FLEX):
        c = rh.report_content(meta(direction=d, flex=f))
        assert len(c["move"]["items"]) == 3 and len(c["cover_remove"]["items"]) == 3
        assert len(c["tonight"]["items"]) == 5 and len(c["in_place"]["items"]) >= 3
        assert len(c["quiet"]["items"]) == 4 and c["home_corner"]["direction"] == "SW"


# ---------------------------------------------------------------- safety
def test_names_are_escaped_everywhere():
    h = rr.render_relationship_harmony({"meta": dict(meta(), name="<script>alert(1)</script> Kay",
                                                     partner_name='"><img src=x onerror=1> Lee')})
    assert "<script>alert" not in h and "<img src=x" not in h
    assert "&lt;script&gt;" in h and "&lt;img" in h
    assert "<script" not in h


def test_names_are_escaped_exactly_once():
    """Audit round 1: pages 10 and 11 escaped the name twice, so D'Souza showed as D&#x27;Souza on screen."""
    h = rr.render_relationship_harmony({"meta": dict(meta(), name="D'Souza Kay", partner_name="Tom&Jerry Lee")})
    for twice in ("&amp;#x27;", "&amp;amp;", "&amp;quot;", "&amp;lt;", "&amp;gt;"):
        assert twice not in h, f"a name was escaped twice ({twice})"
    t = text_of(h)
    assert "D'Souza: Mulank" in t, "the apostrophe must show as an apostrophe on the colour page"
    assert "Tom&Jerry: Mulank" in t, "the ampersand must show as an ampersand on the colour page"
    assert "Tom&amp;Jerry" in h                                            # escaped once in the markup


def test_a_very_long_name_still_renders_16_cards():
    h = rr.render_relationship_harmony({"meta": dict(meta(), name="Q" * 60, partner_name="W" * 60)})
    assert len(pages_of(h)) == 16


def test_banned_vocabulary_promises_gender_and_dashes_in_all_visible_text():
    combos = list(SPREAD) + [("S", "cannot", 8, 1), ("NE", "can_move", 4, 4)]
    for d, f, n, p in combos:
        h = html_of(direction=d, flex=f, n=n, p=p)
        t = text_of(h)
        for pat in FLAGGED + PROMISES + GENDERED:
            assert not re.search(pat, t, re.I), (pat, d, f, n, p)
        assert "\u2014" not in h and "\u2013" not in h and "\u2014" not in t and "\u2013" not in t
        assert "&mdash;" not in h and "&ndash;" not in h and " - " not in t, (d, f)
        assert "traditionally" in t.lower() or "according to vastu" in t.lower()


def test_belief_not_prediction_and_shared_disclaimer_is_kept():
    h = html_of()
    assert "does not predict or promise" in page_text(h, 2) and "Not scientific prediction" in page_text(h, 8)
    assert "ax:no-report-disclaimer" not in h                       # the owner has not decided to drop the legal disclaimer


def test_print_rules_and_pdf_button():
    h = html_of()
    assert "@page{size:430px 830px;margin:0}" in h and "@media print" in h
    assert "#ax-stickybar{display:none!important}" in h and "window.print();return false;" in h
    assert "axShare" not in h and "wa.me" not in h


def test_deterministic():
    for d, f in (("W", "a_little"), ("not_sure", "cannot"), ("N", "can_move")):
        assert html_of(direction=d, flex=f) == html_of(direction=d, flex=f)
        assert rh.report_content(meta(direction=d, flex=f)) == rh.report_content(meta(direction=d, flex=f))


def test_bad_input_is_refused_not_defaulted():
    with pytest.raises(rh.RhvInputError):
        rh.report_content(dict(meta(), bed_direction="UP"))
    with pytest.raises(rh.RhvInputError):
        rh.report_content(dict(meta(), bed_flexibility="maybe"))
    with pytest.raises(rh.RhvInputError):
        rh.report_content(dict(meta(), dob="not-a-date"))


# ---------------------------------------------------------------- print to PDF
def test_pdf_is_16_pages_at_323_by_623_when_chrome_is_available(monkeypatch):
    fitz = pytest.importorskip("fitz")
    if not os.path.exists(CHROME):
        pytest.skip("Chrome is not installed at the expected path")
    monkeypatch.setenv("CHROME_BIN", CHROME)
    import pdfgen
    for d, f in (("W", "a_little"), ("not_sure", "cannot")):
        data = pdfgen.generate(html_of(direction=d, flex=f))
        assert data, "headless Chrome produced no PDF"
        doc = fitz.open(stream=data, filetype="pdf")
        assert len(doc) == 16
        assert {(round(p.rect.width), round(p.rect.height)) for p in doc} == {(323, 623)}
