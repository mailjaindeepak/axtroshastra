"""Relationship Harmony Vastu Report: deterministic engine for the free preview (no LLM, no chart, no network, no DB).

Spec: docs/relationship-harmony-vastu-spec.md (sections 2 and 3); the spec wins over this file.

IMPORTANT: the verdict table and the one-fix copy below are WORKING DEFAULTS and every cell is PENDING owner approval.
SE, SW and NW are extrapolations. Nothing here is final until the owner approves it.

What this module returns is FREE data only. The teaser never carries colours, the full fix list or the home corner:
those stay locked until payment. Sales are OPEN by default (owner decision, 29 Nov 2026); the owner can close them at any time,
without a code change, by setting the server environment variable RHV_SALE_CLOSED=1 (then /api/order answers 409 'not_available').
"""
import os
import re
import unicodedata
from datetime import date, datetime, timezone

DIRECTIONS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
DIR_OR_UNSURE = DIRECTIONS + ("not_sure",)
FLEXIBILITY = ("can_move", "a_little", "cannot")
VERDICTS = ("ideal", "acceptable", "change", "unknown")

# OPEN by default: the owner asked for the report to go on sale (29 Nov 2026). The Vastu rules and wording are still WORKING DEFAULTS
# (spec section 11); the owner accepted that. Instant off switch with no code change: set RHV_SALE_CLOSED=1 in the server environment and
# restart; /api/order then answers 409 'not_available' and the page says the report is not on sale yet. Tests set this attribute directly.
READY_FOR_SALE = os.environ.get("RHV_SALE_CLOSED", "").strip() != "1"

DIR_NAME = {"N": "North", "NE": "North-East", "E": "East", "SE": "South-East",
            "S": "South", "SW": "South-West", "W": "West", "NW": "North-West"}

# PENDING owner approval (spec section 3): direction the HEAD points when sleeping.
VERDICT_BY_DIRECTION = {"S": "ideal", "E": "ideal",
                        "W": "acceptable", "SW": "acceptable", "SE": "acceptable", "NW": "acceptable",
                        "N": "change", "NE": "change"}
LABELS = {"ideal": "Ideal", "acceptable": "Acceptable", "change": "Change advised", "unknown": "Not sure yet"}

# PENDING owner approval: the free fix for tonight. Every option works even if the bed cannot move.
_FIX_IDEAL = {"title": "Keep the bed as it is",
              "text": "Your head already points in a direction Vastu traditionally favours. Keep the bed where it is "
                      "and clear the space under it, so the area stays open."}
_FIX_ACCEPTABLE = {"title": "Cover any mirror that faces the bed",
                   "text": "According to Vastu, a mirror facing the bed is best covered at night. A simple cloth works, "
                           "and the bed does not need to move."}
_FIX_CHANGE = {
    "can_move": {"title": "Turn the bed so your head points South or East",
                 "text": "Traditionally, South and East are the favoured directions for the head. If you can move the bed, "
                         "turn it so your head points one of these ways."},
    "a_little": {"title": "Turn the head end a little toward East or South",
                 "text": "A small turn of the head end toward East or South moves you closer to the directions "
                         "Vastu traditionally favours."},
    "cannot": {"title": "Keep the bed where it is, cover any mirror and clear under the bed",
               "text": "If the bed cannot move, cover any mirror that faces it and clear the space under it. "
                       "According to Vastu, these two changes work with the bed exactly where it stands."},
}
_FIX_UNKNOWN = {"title": "Find your head direction with a phone compass",
                "text": "Lie down as you normally sleep. Open the compass app on your phone, hold it level at the "
                        "head end of the bed and note which way it points. Then enter that direction here to see "
                        "your result."}

_WHY = {
    "ideal": "According to Vastu, a head pointing {d} is traditionally one of the favoured sleeping directions for a couple.",
    "acceptable": "According to Vastu, a head pointing {d} is traditionally an acceptable sleeping direction, "
                  "though not a first choice.",
    "change": "According to Vastu, a head pointing {d} is traditionally not a favoured sleeping direction, "
              "so a small change is suggested.",
    "unknown": "We need your head direction to give a result. Use a phone compass at the head end of the bed, "
               "and your result appears here.",
}

LOCKED = (
    {"title": "Move, cover or remove", "sub": "What traditionally goes, and what can simply be covered."},
    {"title": "Five changes for tonight", "sub": "Small steps that work in a rented or shared room."},
    {"title": "Your colours and your partner's", "sub": "Colours linked with each of your birth numbers."},
    {"title": "Colours for the two of you", "sub": "A shared palette for the bedroom."},
    {"title": "Your home's harmony corner", "sub": "The corner of the home Vastu links with relationships."},
    {"title": "If the bed cannot move", "sub": "Steps that work with the bed exactly where it is."},
)


class RhvInputError(ValueError):
    """Bad input. `field` names the form field so the page can show an inline error."""

    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field
        self.message = message

    def detail(self) -> dict:
        return {"field": self.field, "message": self.message}


_INVISIBLE = re.compile("[\u200b\u2060\ufeff\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")   # zero-width space, word joiner, BOM and control characters; ZWJ/ZWNJ are kept (Indian scripts need them)


_BIDI = re.compile("[\u00ad\u200e\u200f\u202a-\u202e\u2066-\u2069]")   # soft hyphen and bidirectional controls (they can spoof or hide a name)


def _clean_name(value, field: str, label: str) -> str:
    if value is not None and not isinstance(value, str):
        raise RhvInputError(field, f"Please enter {label}.")
    nm = " ".join(_BIDI.sub("", _INVISIBLE.sub("", value or "")).split())
    if not nm or not any(unicodedata.category(c) not in ("Cf", "Cc", "Zs", "Zl", "Zp") for c in nm):   # nothing visible left (audit round 2)
        raise RhvInputError(field, f"Please enter {label}.")
    if len(nm) > 60:
        raise RhvInputError(field, f"Please use up to 60 characters for {label}.")
    return nm


def _parse_dob(value, today: date, field: str, label: str) -> date:
    if isinstance(today, datetime):                # report_content() passes `today` straight here (audit round 2)
        today = today.date()
    try:
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value if isinstance(value, str) else ""):   # exactly YYYY-MM-DD, ASCII digits (spec section 2)
            raise ValueError("format")
        y, m, d = (int(x) for x in value.split("-"))
        parsed = date(y, m, d)
    except (ValueError, TypeError):
        raise RhvInputError(field, f"Please enter a real date for {label}.")
    if parsed.year < 1900:
        raise RhvInputError(field, f"Please enter a year from 1900 onwards for {label}.")
    if parsed > today:
        raise RhvInputError(field, f"The date for {label} cannot be in the future.")
    return parsed


def validate(name, partner_name, dob, partner_dob, bed_direction, bed_flexibility, today=None) -> dict:
    """Explicit inline errors, never a silent default (CLAUDE.md section 1). Names and dates may be shared."""
    today = today or date.today()
    if isinstance(today, datetime):                # a datetime is accepted like numerology._reference_date does
        today = today.date()
    nm = _clean_name(name, "name", "your name")
    pnm = _clean_name(partner_name, "partner_name", "your partner's name")
    d = _parse_dob(dob, today, "dob", "your date of birth")
    pd = _parse_dob(partner_dob, today, "partner_dob", "your partner's date of birth")
    if bed_direction not in DIR_OR_UNSURE:
        raise RhvInputError("bed_direction", "Please choose the direction your head points when you sleep, or 'Not sure'.")
    if bed_flexibility not in FLEXIBILITY:
        raise RhvInputError("bed_flexibility", "Please tell us whether you can move your bed.")
    return {"name": nm, "partner_name": pnm, "dob": d, "partner_dob": pd,
            "bed_direction": bed_direction, "bed_flexibility": bed_flexibility}


def bed_verdict(bed_direction: str) -> str:
    return "unknown" if bed_direction == "not_sure" else VERDICT_BY_DIRECTION[bed_direction]


def one_fix(verdict: str, flexibility: str) -> dict:
    if verdict == "ideal":
        return dict(_FIX_IDEAL)
    if verdict == "acceptable":
        return dict(_FIX_ACCEPTABLE)
    if verdict == "change":
        return dict(_FIX_CHANGE[flexibility])
    return dict(_FIX_UNKNOWN)


def compute_relationship_harmony(name, partner_name, dob, partner_dob, bed_direction, bed_flexibility, today=None) -> dict:
    """Validate, compute and return the report dict that is saved (product `relationship_harmony`). `teaser` is FREE data only."""
    today = today or date.today()
    f = validate(name, partner_name, dob, partner_dob, bed_direction, bed_flexibility, today=today)
    verdict = bed_verdict(f["bed_direction"])
    dname = DIR_NAME.get(f["bed_direction"], "Not sure")
    teaser = {
        "names": {"you": f["name"], "partner": f["partner_name"]},
        "verdict": verdict, "label": LABELS[verdict],
        "direction": f["bed_direction"], "direction_name": dname,
        "why": _WHY[verdict].format(d=dname),
        "one_fix": one_fix(verdict, f["bed_flexibility"]),
        "locked": [dict(x) for x in LOCKED],
        "ready": READY_FOR_SALE,
    }
    return {
        "product": "relationship_harmony",
        "meta": {"name": f["name"], "partner_name": f["partner_name"],
                 "dob": f["dob"].isoformat(), "partner_dob": f["partner_dob"].isoformat(),
                 "bed_direction": f["bed_direction"], "bed_flexibility": f["bed_flexibility"],
                 "lang": "english",
                 "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")},
        "teaser": teaser,
    }


# =====================================================================================================================
# REPORT CONTENT (the paid 16-card report). Pure, deterministic, no LLM, no network, no DB.
# Every rule table below is a WORKING DEFAULT built from commonly stated Vastu and numerology ideas.
# Each is marked "PENDING owner approval" and listed in docs/relationship-harmony-vastu-spec.md, section
# "Working defaults awaiting approval". Wording: "traditionally" / "according to Vastu", no promises, neutral for any couple.
# Added only: nothing above this line was changed.
# =====================================================================================================================
import numerology  # noqa: E402  (Mulank is reused from numerology.py, never re-implemented)

HOME_CORNER = "SW"

# PENDING owner approval: Mulank 1-9 colour lists (name, hex, where to use it, accent_only). Two soft colours plus a third.
# Planet names come from numerology.PLANETS. Colours are small accents (soft furnishings), never wall colours.
MULANK_COLOURS = {
    1: (("Soft yellow", "#F1D98B", "Bedsheet or cushion", False), ("Soft orange", "#E8A66A", "A cushion or throw", False),
        ("Gold", "#D4A93C", "A single accent", True)),
    2: (("White", "#F4F1EA", "Bedsheet", False), ("Light blue", "#BFD9E8", "Curtain or throw", False),
        ("Silver grey", "#CFD4DA", "A small accent", False)),
    3: (("Pale yellow", "#F6E3A1", "Bedsheet or cushion", False), ("Soft ivory", "#F3EBDD", "Curtain or throw", False),
        ("Sunflower", "#E8C547", "A single accent", True)),
    4: (("Pale grey", "#D9DCE1", "Bedsheet", False), ("Slate blue", "#8497B0", "Curtain or throw", False),
        ("Soft white", "#F4F1EA", "A small accent", False)),
    5: (("Soft green", "#8FBF9A", "Bedsheet or cushion", False), ("Cream", "#F5EBD7", "Curtain or throw", False),
        ("Pale blue", "#BFD9E8", "A small accent", False)),
    6: (("Ivory", "#F3EBDD", "Bedsheet", False), ("Blush pink", "#F2C9D3", "Cushion or throw", False),
        ("Pale lavender", "#D9CDE8", "A small accent", False)),
    7: (("Pale green", "#B9D6B0", "Bedsheet or cushion", False), ("Soft grey", "#D0D0CC", "Curtain or throw", False),
        ("Sand", "#E1D1B9", "A small accent", False)),
    8: (("Oat", "#E6DFD0", "Bedsheet", False), ("Slate grey", "#8A94A3", "Curtain or throw", False),
        ("Navy", "#2F3E5C", "A single accent", True)),
    9: (("Coral", "#E8806A", "Cushion or throw, softly", False), ("Maroon", "#7A2E3A", "A single accent", True),
        ("Peach", "#F6C9A8", "Wall hanging", False)),
}
_NEUTRAL = ("Cream", "#F5EBD7")  # PENDING owner approval: the shared neutral in the shared palette


def _shared_palette(m_you: int, m_partner: int) -> dict:
    """PENDING owner approval. Rule: base = your first soft colour + a shared Cream; a touch = your partner's first soft
    colour that is not already used; accent = the first accent-only colour of either number, shown as accent only."""
    names, picks = set(), []

    def take(cands):
        for nm, hx, _use, acc in cands:
            if not acc and nm not in names:
                names.add(nm)
                picks.append({"name": nm, "hex": hx})
                return True
        return False

    a, b = MULANK_COLOURS[m_you], MULANK_COLOURS[m_partner]
    take(a)
    names.add(_NEUTRAL[0])
    picks.append({"name": _NEUTRAL[0], "hex": _NEUTRAL[1]})
    if not take(b):
        take(a)
    accent = next(({"name": nm, "hex": hx} for nm, hx, _u, acc in a + b if acc), None)
    base = f"{picks[0]['name']} and {picks[1]['name']} as the base, with a touch of {picks[2]['name']}."
    sparing = (f"{accent['name']} as one accent only, like a single cushion." if accent
               else "Keep any strong colour to one small object, like a single cushion.")
    return {"swatches": picks, "accent": accent, "base_text": base, "sparing_text": sparing}


# PENDING owner approval: the Move / Cover / Remove items and the five changes for tonight.
def _move_items(verdict: str, flex: str) -> list:
    items = [
        {"title": "Whatever is stored under the bed.",
         "text": "Vastu traditionally prefers clear space there. Boxes and shoes can go to another room."},
        {"title": "Phones and laptops at the headboard.",
         "text": "Charge them across the room, or at least an arm's length from your heads."},
    ]
    if verdict == "change" and flex == "can_move":
        items.append({"title": "The head of the bed.",
                      "text": "Traditionally South and East are favoured. If you can, turn the bed so your heads point one of those ways."})
    elif verdict == "change" and flex == "a_little":
        items.append({"title": "The head end of the bed.",
                      "text": "A small turn of the head end toward East or South moves you closer to the directions Vastu traditionally favours."})
    elif verdict in ("ideal", "acceptable") and flex in ("can_move", "a_little"):
        items.append({"title": "Your feet, away from the door line.",
                      "text": "If you can, avoid pointing your feet straight at the door. A small shift is enough, and your head keeps pointing the same way."})
    else:
        items.append({"title": "Heavy things on shelves above the bed.",
                      "text": "Traditionally these are avoided. Move them to a lower shelf or another room."})
    return items


_COVER_ITEMS = [
    {"title": "Cover a mirror that faces the bed.",
     "text": "A cloth at night is enough. Traditionally a mirror here is said to disturb rest."},
    {"title": "Remove dry or dead plants.", "text": "Keep fresh, small ones, or none."},
    {"title": "Remove pictures of conflict or loneliness.", "text": "Put a photo of the two of you instead."},
]


def _tonight_items(verdict: str, flex: str) -> list:
    items = [
        {"icon": "store", "title": "Clear under the bed", "text": "Move whatever is stored there to another room.", "time": "2 min"},
        {"icon": "mirror", "title": "Cover the mirror", "text": "Drape a dupatta or sheet over any mirror facing the bed.", "time": "1 min"},
        {"icon": "phone", "title": "Phones across the room", "text": "Charge them on a shelf, not on the bedside table.", "time": "2 min"},
        {"icon": "lamp", "title": "Softer lights, both sides", "text": "Warm and dim on each side, not one bright light.", "time": "5 min"},
    ]
    if verdict == "change" and flex == "can_move":
        items.append({"icon": "bed", "title": "Turn the head of the bed",
                      "text": "Point your heads South or East, the directions Vastu traditionally favours.", "time": "10 min"})
    elif verdict == "change" and flex == "a_little":
        items.append({"icon": "bed", "title": "Turn the head end a little",
                      "text": "A small turn toward East or South is a good start.", "time": "5 min"})
    else:
        items.append({"icon": "bed", "title": "Make the bed together",
                      "text": "Tuck in both sides. A small shared habit, traditionally read as balance.", "time": "1 min"})
    return items


# PENDING owner approval: "If the bed cannot move". EVERY item works with the bed exactly where it stands.
def _in_place(verdict: str) -> list:
    items = [
        {"title": "Renting?", "text": "Rearrange what is around the bed. A rug, a wall hanging or a plant needs no tools."},
        {"title": "Shared or fixed room?", "text": "Keep the bed where it is. Use the cover, remove and light changes."},
        {"title": "Short of space?", "text": "Tidy both sides of the bed and clear whatever sits on top of the headboard."},
    ]
    if verdict in ("change", "unknown"):
        items.append({"title": "The head of the bed.",
                      "text": "Traditionally the head of the bed is kept against a solid wall, which gives the bed a firm base. With the bed where it is, "
                              "this and the changes above are the way to work with it."})
    return items


# PENDING owner approval: the quiet details.
_QUIET = [
    {"icon": "moon", "title": "Light", "text": "Keep the room dim and warm at night. Bright overhead light before sleep is traditionally avoided."},
    {"icon": "shield", "title": "Both sides, equal care",
     "text": "Tidy both bedside tables. Traditionally, equal care on both sides is read as balance."},
    {"icon": "compass", "title": "A clear bed", "text": "Do not leave clothes or bags on the bed. A clear bed is a clear start."},
    {"icon": "check", "title": "Something shared", "text": "A photo, a plant or a small keepsake you both chose."},
]

# PENDING owner approval: home corner = South-West.
_CORNER = {
    "direction": HOME_CORNER, "name": "South-West", "label": "Traditional corner",
    "text": "Traditionally linked with stability and with partnership.",
    "remember": "Find it with a phone compass: stand in the middle of your home and face south-west.",
    "use": [
        {"title": "Keep it tidy and open.", "text": "No stacked boxes or broken things."},
        {"title": "Add a shared photo or a pair of objects.", "text": "A pair is traditionally linked with partnership."},
        {"title": "Earthy, soft colours.", "text": "Browns, creams or soft yellows."},
        {"title": "Skip water features and clutter.", "text": "This corner traditionally prefers solid, still things."},
    ],
    "use_remember": "A tidy corner, a shared photo. That is enough.",
}


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 11 <= n % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _person(dob_iso: str, today) -> dict:
    d = date.fromisoformat(dob_iso)
    m = numerology.compute_mulank(d.day, d.month, d.year, today=today)["mulank"]
    n = m["number"]
    return {"dob": dob_iso, "mulank": n, "planet": m["planet"], "born_day": _ordinal(d.day),
            "colours": [{"name": c[0], "hex": c[1], "use": c[2], "accent": c[3]} for c in MULANK_COLOURS[n]]}


def report_content(meta: dict, today=None) -> dict:
    """Everything the 16-card renderer needs, from the buyer's saved meta only (name, partner_name, dob, partner_dob,
    bed_direction, bed_flexibility). Plain strings (the renderer escapes). For not_sure the verdict card becomes the
    how-to-check card and every fix assumes the bed cannot move."""
    today = today or date.today()
    direction, flex = meta.get("bed_direction"), meta.get("bed_flexibility")
    if direction not in DIR_OR_UNSURE:
        raise RhvInputError("bed_direction", "Unknown bed direction.")
    if flex not in FLEXIBILITY:
        raise RhvInputError("bed_flexibility", "Unknown bed flexibility.")
    verdict = bed_verdict(direction)
    fix_flex = "cannot" if verdict == "unknown" else flex
    you = _person(_parse_dob(meta.get("dob"), today, "dob", "your date of birth").isoformat(), today)
    partner = _person(_parse_dob(meta.get("partner_dob"), today, "partner_dob", "your partner's date of birth").isoformat(), today)
    dname = DIR_NAME.get(direction, "")

    verdict_text = {
        "ideal": f"With your head pointing {dname}, this is one of the directions Vastu traditionally favours for sleep. "
                 "Keep it, and look after the space around the bed.",
        "acceptable": f"With your head pointing {dname}, this is a workable direction for sleep. "
                      "A few small changes may help.",
        "change": f"With your head pointing {dname}, this is traditionally not among the favoured directions, "
                  "so a small change is suggested. The pages ahead show what you can do about it.",
    }
    flex_line = {
        "cannot": "You said the bed cannot move. Everything here fits that.",
        "a_little": "You said a small adjustment is possible. Where a step involves the bed, a small turn is enough, and every other step works with the bed where it stands.",
        "can_move": "You said you can move the bed, so the steps below may include turning it. Every other step works with the bed where it stands.",
    }
    if verdict == "unknown":
        verdict_block = {
            "key": "unknown", "label": "Not sure yet", "direction": None, "direction_name": "",
            "headline": "First, find which way your heads point.",
            "how_to_check": [
                {"title": "Lie down as you normally sleep", "text": "Note which end of the bed your heads rest at."},
                {"title": "Open a compass app", "text": "Hold the phone level at that end and read where it points."},
                {"title": "Read the table below", "text": "Match that direction to the traditional reading."},
            ],
            "table": [{"direction": DIR_NAME[k], "reading": LABELS[VERDICT_BY_DIRECTION[k]]} for k in DIRECTIONS],
            "text": "Until you know, every step in this report works with the bed exactly where it stands.",
            "one_fix": None, "remember": "Every step ahead works whichever way the bed points.",
        }
    else:
        verdict_block = {
            "key": verdict, "label": LABELS[verdict], "direction": direction, "direction_name": dname,
            "headline": f"Your head points {dname}. Here is the honest picture.",
            "text": verdict_text[verdict], "one_fix": one_fix(verdict, flex), "remember": flex_line[flex],
        }
    why_remember = {"ideal": "Ideal as it stands. The next pages help you keep it that way.",
                    "acceptable": "Acceptable with care. The next pages show the care.",
                    "change": "A small change is advised. The next pages show it.",
                    "unknown": "Once you know the direction, you will know where you stand. The steps ahead work either way."}[verdict]
    move = _move_items(verdict, fix_flex)
    glance_move = "What is stored under the bed, and gadgets near your heads."
    if verdict == "change" and fix_flex == "can_move":
        glance_move = "What is stored under the bed, gadgets near your heads, and the head of the bed itself."
    elif verdict == "change" and fix_flex == "a_little":
        glance_move = "What is stored under the bed, gadgets near your heads, and a small turn of the head end."
    in_place_lead = {
        "cannot": "You said the bed cannot move. Every step here works with it exactly where it stands.",
        "a_little": "You said a small adjustment is possible. These steps work with the bed exactly where it stands, so keep them as a back-up.",
        "can_move": "You said you can move the bed. These steps still work with it exactly where it stands, so keep them as a back-up.",
    }
    if verdict == "unknown":
        in_place_lead["cannot"] = "Until you know your head direction, these steps work whichever way the bed points."
    return {
        "verdict": verdict_block,
        "why": {"points": [
            {"icon": "compass", "title": "Direction and rest",
             "text": "Vastu traditionally links the way you lie with how settled your sleep feels. South and East are often called best. "
                     "West and the diagonals are usually called acceptable. North and North-East are usually advised against."},
            {"icon": "moon", "title": "Two people, one bed",
             "text": "Because you share it, this report reads the room as a pair. It does not rate either of you."},
            {"icon": "shield", "title": "Where traditions differ",
             "text": "Sources do not always agree, especially on the diagonals. Treat this as traditional guidance, not a rule."}],
            "remember": why_remember},
        "glance": {"move": glance_move, "cover": "A mirror facing the bed, and open shelves above you.",
                   "remove": "Dry plants, and anything that reminds you of a quarrel.",
                   "remember": "The next two pages give the reason and the exact step for each."},
        "move": {"items": move, "remember": "Clear space under the bed is the easiest win."},
        "cover_remove": {"items": [dict(i) for i in _COVER_ITEMS], "remember": "Cover the mirror tonight."},
        "tonight": {"items": _tonight_items(verdict, fix_flex), "remember": "A few minutes of effort. Zero rupees."},
        "in_place": {"lead": in_place_lead[fix_flex], "items": _in_place(verdict),
                     "remember": "Vastu looks at the whole room. Order and light count too."},
        "colours": {"you": you, "partner": partner,
                    "remember": "one or two of these is enough. Soft things, not walls."},
        "shared": dict(_shared_palette(you["mulank"], partner["mulank"]), remember="One palette, two people."),
        "quiet": {"items": [dict(i) for i in _QUIET], "remember": "Small, kind habits, done together."},
        "home_corner": {k: v for k, v in _CORNER.items() if k not in ("use", "use_remember")},
        "use_corner": {"items": [dict(i) for i in _CORNER["use"]], "remember": _CORNER["use_remember"]},
    }
