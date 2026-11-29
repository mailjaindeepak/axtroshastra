"""Relationship Harmony Vastu engine: verdicts, one fix, validation, free-data-only teaser, vocabulary.

Spec: docs/relationship-harmony-vastu-spec.md sections 2 and 3. The verdict table and fix copy are WORKING DEFAULTS
(PENDING owner approval); these tests pin the logic and the spec's rules, not the final cells.
"""
import itertools
import json
import re
from datetime import date

import pytest

import relationship_harmony_vastu as rh

TODAY = date(2026, 11, 28)
FLAGGED = (r"anxi", r"stress", r"depress", r"panic", r"trauma", r"therap", r"counsel", r"mental", r"well-?being", r"wellness",
           r"burn-?out", r"overwhelm", r"healing", r"\bheal\b", r"diagnos", r"symptom", r"disorder", r"treatment", r"\bcure\b",
           r"remedy", r"disease", r"illness", r"patient", r"clinical", r"medic", r"doctor", r"health", r"weight", r"\bdiet\b",
           r"pressure", r"\bcalm", r"relief", r"worry", r"worri", r"peace of mind")
PROMISES = (r"guarantee", r"will fix", r"will save", r"marriage", r"fertil", r"compatib", r"\bscore\b", r"will bring")
EXPECTED = {"S": "ideal", "E": "ideal", "W": "acceptable", "SW": "acceptable", "SE": "acceptable",
            "NW": "acceptable", "N": "change", "NE": "change"}
ALL = list(itertools.product(rh.DIR_OR_UNSURE, rh.FLEXIBILITY))


def run(direction="E", flex="can_move", name="Asha Rao", partner="Ravi Rao",
        dob="1990-05-10", pdob="1988-03-02", today=TODAY):
    return rh.compute_relationship_harmony(name, partner, dob, pdob, direction, flex, today=today)


def strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield str(k)
            yield from strings(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from strings(v)


def keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield str(k)
            yield from keys(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from keys(v)


# ---------------------------------------------------------------- constants
def test_constants_match_the_spec():
    assert rh.DIRECTIONS == ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
    assert rh.FLEXIBILITY == ("can_move", "a_little", "cannot")
    assert set(rh.VERDICTS) == {"ideal", "acceptable", "change", "unknown"}


def test_sale_is_open_by_default_and_teaser_mirrors_it():
    """Owner decision 29 Nov 2026: the report is on sale. (The CI/test environment never sets RHV_SALE_CLOSED.)"""
    assert rh.READY_FOR_SALE is True
    for d, f in ALL:
        assert run(d, f)["teaser"]["ready"] is rh.READY_FOR_SALE


@pytest.mark.parametrize("value, expected", [("1", False), (" 1 ", False), ("", True), ("0", True), ("true", True)])
def test_the_server_setting_RHV_SALE_CLOSED_closes_the_sale_without_a_code_change(monkeypatch, value, expected):
    import importlib
    monkeypatch.setenv("RHV_SALE_CLOSED", value)
    fresh = importlib.reload(rh)
    try:
        assert fresh.READY_FOR_SALE is expected
    finally:
        monkeypatch.delenv("RHV_SALE_CLOSED", raising=False)
        importlib.reload(rh)


# ---------------------------------------------------------------- shape
def test_result_shape():
    r = run("S", "can_move")
    assert r["product"] == "relationship_harmony"
    assert set(r["meta"]) == {"name", "partner_name", "dob", "partner_dob", "bed_direction", "bed_flexibility", "lang", "generated"}
    assert r["meta"]["lang"] == "english"
    assert r["meta"]["dob"] == "1990-05-10" and r["meta"]["partner_dob"] == "1988-03-02"
    t = r["teaser"]
    assert set(t) == {"names", "verdict", "label", "direction", "direction_name", "why", "one_fix", "locked", "ready"}
    assert t["names"] == {"you": "Asha Rao", "partner": "Ravi Rao"}
    assert t["direction"] == "S" and t["direction_name"] == "South"
    assert set(t["one_fix"]) == {"title", "text"} and t["one_fix"]["title"] and t["one_fix"]["text"]
    assert t["why"] and t["label"]


def test_six_locked_items_with_the_spec_titles():
    locked = run()["teaser"]["locked"]
    assert [x["title"] for x in locked] == [
        "Move, cover or remove", "Five changes for tonight", "Your colours and your partner's",
        "Colours for the two of you", "Your home's harmony corner", "If the bed cannot move"]
    assert all(set(x) == {"title", "sub"} and x["sub"] for x in locked)


# ---------------------------------------------------------------- verdicts and fixes, every combination
@pytest.mark.parametrize("flex", rh.FLEXIBILITY)
@pytest.mark.parametrize("direction", rh.DIRECTIONS)
def test_every_direction_and_flexibility(direction, flex):
    t = run(direction, flex)["teaser"]
    v = EXPECTED[direction]
    assert t["verdict"] == v
    assert t["direction"] == direction and t["direction_name"] == rh.DIR_NAME[direction]
    assert t["direction_name"] in t["why"]
    fix = (t["one_fix"]["title"] + " " + t["one_fix"]["text"]).lower()
    if v == "ideal":
        assert "keep the bed" in fix and "under" in fix
    elif v == "acceptable":
        assert "mirror" in fix and "cover" in fix
    elif flex == "can_move":
        assert "south" in fix and "east" in fix and "turn" in fix
    elif flex == "a_little":
        assert "little" in fix and "east" in fix and "south" in fix
    else:
        assert "keep the bed where it is" in fix and "mirror" in fix and "under the bed" in fix


@pytest.mark.parametrize("direction", rh.DIRECTIONS)
def test_every_fix_works_if_the_bed_cannot_move(direction):
    fix = run(direction, "cannot")["teaser"]["one_fix"]
    text = (fix["title"] + " " + fix["text"]).lower()
    assert not re.search(r"\bturn (it|the bed)\b", text)
    assert "mirror" in text or "keep the bed" in text


def test_change_fixes_differ_by_flexibility():
    fixes = {f: run("N", f)["teaser"]["one_fix"] for f in rh.FLEXIBILITY}
    assert len({json.dumps(x, sort_keys=True) for x in fixes.values()}) == 3


# ---------------------------------------------------------------- not sure
@pytest.mark.parametrize("flex", rh.FLEXIBILITY)
def test_not_sure_withholds_the_verdict_and_explains_how_to_check(flex):
    t = run("not_sure", flex)["teaser"]
    assert t["verdict"] == "unknown"
    assert t["direction"] == "not_sure" and t["direction_name"] == "Not sure"
    text = (t["one_fix"]["title"] + " " + t["one_fix"]["text"]).lower()
    assert "compass" in text and "phone" in text
    for word in ("ideal", "acceptable", "change"):
        assert word not in t["label"].lower()
    assert "compass" in t["why"].lower()


# ---------------------------------------------------------------- validation
def err(**kw):
    args = dict(name="Asha", partner_name="Ravi", dob="1990-05-10", partner_dob="1988-03-02",
                bed_direction="E", bed_flexibility="can_move", today=TODAY)
    args.update(kw)
    with pytest.raises(rh.RhvInputError) as e:
        rh.compute_relationship_harmony(args["name"], args["partner_name"], args["dob"], args["partner_dob"],
                                        args["bed_direction"], args["bed_flexibility"], today=args["today"])
    return e.value.detail()


@pytest.mark.parametrize("field,label", [("name", "name"), ("partner_name", "partner")])
@pytest.mark.parametrize("bad", ["", "   ", None])
def test_empty_names_rejected(field, label, bad):
    d = err(**{field: bad})
    assert d["field"] == field and label in d["message"].lower()


@pytest.mark.parametrize("field", ["name", "partner_name"])
def test_name_of_61_chars_rejected_and_60_accepted(field):
    d = err(**{field: "a" * 61})
    assert d["field"] == field and "60" in d["message"]
    ok = run(**{"name" if field == "name" else "partner": "a" * 60})
    assert ok["teaser"]["names"]["you" if field == "name" else "partner"] == "a" * 60


@pytest.mark.parametrize("field", ["dob", "partner_dob"])
@pytest.mark.parametrize("bad", ["", None, "abc", "1990/05/10", "1990-13-01", "1990-02-31", "2001-02-29", "10-05-1990"])
def test_bad_or_impossible_dates_rejected(field, bad):
    d = err(**{field: bad})
    assert d["field"] == field and "date" in d["message"].lower()


@pytest.mark.parametrize("field", ["dob", "partner_dob"])
def test_year_before_1900_rejected(field):
    d = err(**{field: "1899-12-31"})
    assert d["field"] == field and "1900" in d["message"]
    assert run(**{"dob" if field == "dob" else "pdob": "1900-01-01"})["teaser"]


@pytest.mark.parametrize("field", ["dob", "partner_dob"])
def test_future_date_rejected_using_the_today_parameter(field):
    d = err(**{field: "2026-11-29"})
    assert d["field"] == field and "future" in d["message"].lower()
    # today itself is allowed
    assert rh.compute_relationship_harmony("A", "B", "2026-11-28" if field == "dob" else "1990-01-01",
                                           "2026-11-28" if field == "partner_dob" else "1990-01-01", "E", "cannot", today=TODAY)
    # the same date is fine when the injected today is later
    ok = rh.compute_relationship_harmony("A", "B", "2026-11-29", "1990-01-01", "E", "cannot", today=date(2026, 12, 1))
    assert ok["meta"]["dob"] == "2026-11-29"


@pytest.mark.parametrize("bad", ["", None, "up", "n", "NNE", "north", "Not sure"])
def test_bad_direction_rejected(bad):
    d = err(bed_direction=bad)
    assert d["field"] == "bed_direction" and "direction" in d["message"].lower()


@pytest.mark.parametrize("bad", ["", None, "yes", "cannot_or_shared", "CAN_MOVE"])
def test_bad_flexibility_rejected(bad):
    d = err(bed_flexibility=bad)
    assert d["field"] == "bed_flexibility" and "bed" in d["message"].lower()


def test_detail_is_field_and_message_only():
    d = err(name="")
    assert set(d) == {"field", "message"} and d["message"]


def test_first_error_follows_field_order():
    assert err(name="", partner_name="", dob="x")["field"] == "name"
    assert err(dob="x", bed_direction="zz")["field"] == "dob"


def test_couples_may_share_a_name_or_a_date_of_birth():
    r = run(name="Sam Roy", partner="Sam Roy", dob="1995-01-01", pdob="1995-01-01")
    assert r["teaser"]["names"] == {"you": "Sam Roy", "partner": "Sam Roy"}
    assert r["meta"]["dob"] == r["meta"]["partner_dob"]


def test_names_are_whitespace_normalised():
    assert run(name="  Asha   Rao ")["teaser"]["names"]["you"] == "Asha Rao"


# ---------------------------------------------------------------- free data only
def test_teaser_has_no_locked_content_keys():
    for d, f in ALL:
        for k in keys(run(d, f)["teaser"]):
            assert not re.search(r"colou?r|corner|fixes", k.lower()), k


def test_teaser_values_have_no_colours_full_fix_list_or_home_corner():
    for d, f in ALL:
        t = run(d, f)["teaser"]
        body = {k: v for k, v in t.items() if k != "locked"}
        text = " ".join(strings(body)).lower()
        assert not re.search(r"colou?r", text)
        assert "corner" not in text
        assert "five changes" not in text
        assert len(t["locked"]) == 6
        assert isinstance(t["one_fix"], dict)          # exactly one fix, not a list


def test_dates_do_not_leak_into_teaser():
    t = run()["teaser"]
    assert "1990" not in json.dumps(t) and "dob" not in t


# ---------------------------------------------------------------- vocabulary
def test_banned_vocabulary_em_dashes_and_promises_in_every_teaser_string():
    for d, f in ALL:
        for s in strings(run(d, f)["teaser"]):
            low = s.lower()
            assert "—" not in s and "–" not in s, s
            for pat in FLAGGED:
                assert not re.search(pat, low), (pat, s)
            for pat in PROMISES:
                assert not re.search(pat, low), (pat, s)


def test_wording_is_hedged_with_traditionally_or_according_to_vastu():
    for d in rh.DIRECTIONS:
        why = run(d)["teaser"]["why"].lower()
        assert "traditionally" in why or "according to vastu" in why


def test_wording_is_neutral_for_any_couple():
    for d, f in ALL:
        text = " ".join(strings(run(d, f)["teaser"])).lower()
        assert not re.search(r"\b(husband|wife|he|she|his|her|man|woman|bride|groom)\b", text)


# ---------------------------------------------------------------- purity
def test_deterministic():
    for d, f in ALL:
        a, b = run(d, f), run(d, f)
        assert a["teaser"] == b["teaser"]
        assert {k: v for k, v in a["meta"].items() if k != "generated"} == {k: v for k, v in b["meta"].items() if k != "generated"}


def test_returns_fresh_copies_and_is_json_serialisable():
    t = run()["teaser"]
    json.dumps(t)
    t["locked"][0]["title"] = "mutated"
    t["one_fix"]["title"] = "mutated"
    t2 = run()["teaser"]
    assert t2["locked"][0]["title"] == "Move, cover or remove" and t2["one_fix"]["title"] != "mutated"


def test_module_source_has_no_api_import_and_no_dashes():
    src = open(rh.__file__, encoding="utf-8").read()
    assert not re.search(r"^\s*(import|from)\s+api\b", src, re.M)
    assert "—" not in src and "–" not in src



# ---- audit round 1 (28-29 Nov 2026): stricter input handling, each reproduced before the fix ----
import datetime as _dt


@pytest.mark.parametrize("bad", ["2000-1-5", " 2000-01-05", "2000-01-05\n", "+2000-01-05", "02000-01-05", "2_000-01-01",
                                 "\uff12\uff10\uff10\uff10-01-05"])
def test_dates_must_be_exactly_yyyy_mm_dd_in_ascii_digits(bad):
    with pytest.raises(rh.RhvInputError) as e:
        rh.compute_relationship_harmony("A", "B", bad, "1990-01-01", "S", "cannot")
    assert e.value.detail()["field"] == "dob"


def test_today_may_be_a_datetime():
    r = rh.compute_relationship_harmony("A", "B", "2000-01-05", "1990-01-01", "S", "cannot", today=_dt.datetime(2026, 11, 29, 10, 0))
    assert r["teaser"]["verdict"] == "ideal"


@pytest.mark.parametrize("bad", ["\u200b", "\x00", "\u200b\u200b \ufeff", 123, ["A"], b"A"])
def test_invisible_or_non_text_names_are_rejected(bad):
    with pytest.raises(rh.RhvInputError) as e:
        rh.compute_relationship_harmony(bad, "B", "2000-01-05", "1990-01-01", "S", "cannot")
    assert e.value.detail()["field"] == "name"


def test_zero_width_joiner_in_an_indian_name_is_kept():
    r = rh.compute_relationship_harmony("\u0915\u094d\u200d\u0937", "B", "2000-01-05", "1990-01-01", "S", "cannot")
    assert "\u200d" in r["meta"]["name"]


@pytest.mark.parametrize("bad", ["\u200e", "\u00ad", "\u200d", "\u202e", "\u200c", "\u0085", "\u200e\u202e\u00ad"])
def test_a_name_with_nothing_visible_is_rejected_audit_round_2(bad):
    with pytest.raises(rh.RhvInputError) as e:
        rh.compute_relationship_harmony(bad, "B", "2000-01-05", "1990-01-01", "S", "cannot")
    assert e.value.detail()["field"] == "name"


def test_bidi_controls_are_removed_from_an_otherwise_normal_name():
    r = rh.compute_relationship_harmony("\u202eKavya\u200e", "B", "2000-01-05", "1990-01-01", "S", "cannot")
    assert r["meta"]["name"] == "Kavya"


def test_report_content_accepts_a_datetime_today_like_the_engine_does():
    meta = rh.compute_relationship_harmony("A", "B", "2000-01-05", "1990-01-01", "S", "cannot", today=_dt.datetime(2026, 11, 29, 9, 0))["meta"]
    assert rh.report_content(meta, today=_dt.datetime(2026, 11, 29, 9, 0))["verdict"]


def test_the_flexibility_sentence_never_promises_every_step_works_in_place_when_a_step_turns_the_bed():
    for flex in ("can_move", "a_little"):
        meta = rh.compute_relationship_harmony("A", "B", "2000-01-05", "1990-01-01", "N", flex)["meta"]
        text = " ".join(str(v) for v in rh.report_content(meta)["verdict"].values())
        assert "Every step here also works" not in text and "Everything here also works" not in text, flex


def test_no_free_changes_page_item_asks_the_buyer_to_buy_something():
    for verdict_dir in ("N", "NE", "W", "E"):
        meta = rh.compute_relationship_harmony("A", "B", "2000-01-05", "1990-01-01", verdict_dir, "cannot")["meta"]
        text = str(rh.report_content(meta)).lower()
        assert "a solid headboard" not in text and " buy " not in text, verdict_dir
