"""Mulank numerology - deterministic engine (pipeline step 1).

compute_mulank()                 DOB-only base numbers (backward-compatible).
compute_numerology_blueprint()   Full "Complete Numerology Blueprint" — adds
                                 Namank, Lo Shu Grid, compound numbers, 9-year
                                 personal year cycle, 12-month personal months,
                                 and three-number interplay to the base.

No prose, no LLM — deterministic only.
"""

import calendar
from collections import Counter
from datetime import date, datetime

MIN_YEAR = 1900

PLANETS = {1: "Sun", 2: "Moon", 3: "Jupiter", 4: "Rahu", 5: "Mercury",
           6: "Venus", 7: "Ketu", 8: "Saturn", 9: "Mars"}


class NumerologyInputError(ValueError):
    """Raised for a missing, partial, impossible or out-of-range date of birth."""


def _digit_sum(n: int) -> int:
    return sum(int(c) for c in str(n))


def _reduce(n: int) -> list:
    """Working for reducing n to one digit: [n, sum, ..., digit].

    11 and 22 are always reduced (no master-number carve-out).
    """
    steps = [n]
    while steps[-1] > 9:
        steps.append(_digit_sum(steps[-1]))
    return steps


def _as_int(value, label: str) -> int:
    if value is None or isinstance(value, bool) or not isinstance(value, int):
        raise NumerologyInputError(f"{label} is required and must be a whole number")
    return value


def _reference_date(today) -> date:
    if today is None:
        return date.today()
    if isinstance(today, datetime):
        return today.date()
    if isinstance(today, date):
        return today
    raise NumerologyInputError("today must be a date")


def _validate_dob(day, month, year, ref: date) -> date:
    day, month, year = _as_int(day, "day"), _as_int(month, "month"), _as_int(year, "year")
    if not 1 <= month <= 12:
        raise NumerologyInputError("month must be between 1 and 12")
    if year < MIN_YEAR:
        raise NumerologyInputError(f"year must be {MIN_YEAR} or later")
    if year > ref.year:
        raise NumerologyInputError("date of birth cannot be in the future")
    if not 1 <= day <= calendar.monthrange(year, month)[1]:
        raise NumerologyInputError("day does not exist in that month")
    dob = date(year, month, day)
    if dob > ref:
        raise NumerologyInputError("date of birth cannot be in the future")
    return dob


def _personal_year(day: int, month: int, year: int) -> dict:
    day_part, month_part, year_part = (_digit_sum(day), _digit_sum(month),
                                       _digit_sum(year))
    total = day_part + month_part + year_part
    steps = _reduce(total)
    return {
        "year": year,
        "number": steps[-1],
        "parts": {"day": day_part, "month": month_part, "year": year_part},
        "total": total,
        "working": steps,
    }


def compute_mulank(day: int, month: int, year: int, today=None) -> dict:
    """Return Mulank, Bhagyank, ruling planets and personal years for a DOB.

    `today` (date/datetime, default the real date) is the reference for the
    current and next personal year and for the future-date check. Invalid or
    partial input raises NumerologyInputError; nothing is ever defaulted.
    """
    ref = _reference_date(today)
    dob = _validate_dob(day, month, year, ref)

    mulank_steps = _reduce(dob.day)
    bhagyank_total = _digit_sum(dob.day) + _digit_sum(dob.month) + _digit_sum(dob.year)
    bhagyank_steps = _reduce(bhagyank_total)
    mulank, bhagyank = mulank_steps[-1], bhagyank_steps[-1]

    return {
        "product": "numerology_mulank",
        "meta": {
            "dob": dob.isoformat(),
            "reference_date": ref.isoformat(),
            "current_year": ref.year,
            "next_year": ref.year + 1,
        },
        "mulank": {"number": mulank, "planet": PLANETS[mulank],
                   "working": mulank_steps},
        "bhagyank": {"number": bhagyank, "planet": PLANETS[bhagyank],
                     "working": bhagyank_steps},
        "pair_key": f"{mulank}-{bhagyank}",
        "personal_year": {
            "current": _personal_year(dob.day, dob.month, ref.year),
            "next": _personal_year(dob.day, dob.month, ref.year + 1),
        },
    }


# ======================================================================== #
# Chaldean name-number system (Namank)
# ======================================================================== #

CHALDEAN = {
    'A': 1, 'I': 1, 'J': 1, 'Q': 1, 'Y': 1,
    'B': 2, 'K': 2, 'R': 2,
    'C': 3, 'G': 3, 'L': 3, 'S': 3,
    'D': 4, 'M': 4, 'T': 4,
    'E': 5, 'H': 5, 'N': 5, 'X': 5,
    'U': 6, 'V': 6, 'W': 6,
    'O': 7, 'Z': 7,
    'F': 8, 'P': 8,
}


def compute_namank(name: str) -> dict:
    """Chaldean name number (Namank) from the full name.

    Maps each alphabetic character to its Chaldean value, sums them, and
    reduces to a single digit. The compound (pre-reduction multi-digit number)
    is preserved separately for interpretation. Spaces, hyphens and other
    non-alpha characters are ignored.

    Raises NumerologyInputError when the name is empty or has no mapped letters.
    """
    if not name or not any(c.isalpha() for c in name):
        raise NumerologyInputError("name must contain at least one letter")

    letter_values = []
    total = 0
    for ch in name.upper():
        val = CHALDEAN.get(ch)
        if val is not None:
            letter_values.append((ch, val))
            total += val

    if total == 0:
        raise NumerologyInputError("no Chaldean-mapped letters found in name")

    steps = _reduce(total)
    number = steps[-1]
    compound = steps[0] if len(steps) > 1 else None

    return {
        "number": number,
        "planet": PLANETS[number],
        "compound": compound,
        "letter_values": letter_values,
        "total": total,
        "working": steps,
    }


# ======================================================================== #
# Lo Shu Grid
# ======================================================================== #

LO_SHU_LAYOUT = [
    [4, 9, 2],
    [3, 5, 7],
    [8, 1, 6],
]

LO_SHU_POSITION = {
    d: (r, c)
    for r, row in enumerate(LO_SHU_LAYOUT)
    for c, d in enumerate(row)
}

LO_SHU_PLANES = {
    "mental":    {"digits": (4, 9, 2), "type": "row",    "label": "Mental Plane"},
    "emotional": {"digits": (3, 5, 7), "type": "row",    "label": "Emotional Plane"},
    "practical": {"digits": (8, 1, 6), "type": "row",    "label": "Practical Plane"},
    "thought":   {"digits": (4, 3, 8), "type": "column", "label": "Thought Plane"},
    "will":      {"digits": (9, 5, 1), "type": "column", "label": "Will Plane"},
    "action":    {"digits": (2, 7, 6), "type": "column", "label": "Action Plane"},
}


def _dob_digits(day: int, month: int, year: int) -> list:
    """All non-zero digits from the full DOB (DDMMYYYY)."""
    raw = f"{day:02d}{month:02d}{year:04d}"
    return [int(c) for c in raw if c != '0']


def compute_lo_shu(day: int, month: int, year: int) -> dict:
    """Lo Shu Grid populated from DOB digits.

    Returns the 3x3 grid (digit counts per cell), the list of present/missing/
    repeated digits, and which planes are fully active.
    """
    digits = _dob_digits(day, month, year)

    counts = {d: 0 for d in range(1, 10)}
    for d in digits:
        if 1 <= d <= 9:
            counts[d] += 1

    grid = [[counts[LO_SHU_LAYOUT[r][c]] for c in range(3)] for r in range(3)]

    present = sorted(d for d, c in counts.items() if c > 0)
    missing = sorted(d for d, c in counts.items() if c == 0)
    repeated = {d: c for d, c in counts.items() if c > 1}

    active_planes = []
    for name, info in LO_SHU_PLANES.items():
        if all(counts[d] > 0 for d in info["digits"]):
            active_planes.append(name)

    return {
        "grid": grid,
        "counts": counts,
        "present": present,
        "missing": missing,
        "repeated": repeated,
        "active_planes": active_planes,
        "total_digits": len(digits),
    }


# ======================================================================== #
# Personal year cycle & personal months
# ======================================================================== #

def compute_personal_year_cycle(day: int, month: int, ref_year: int,
                                n: int = 9) -> list:
    """n consecutive personal years starting from ref_year (default 9)."""
    return [_personal_year(day, month, ref_year + i) for i in range(n)]


def _personal_month(py_number: int, cal_month: int) -> dict:
    """Personal month: personal-year number + calendar month digits, reduced."""
    total = py_number + _digit_sum(cal_month)
    steps = _reduce(total)
    return {
        "month": cal_month,
        "number": steps[-1],
        "planet": PLANETS[steps[-1]],
        "working": steps,
    }


def compute_personal_months(day: int, month: int, year: int, start_month: int = 1) -> list:
    """12 consecutive personal months from start_month of `year`. Each entry carries its calendar year; a month in the
    next calendar year uses that year's personal year."""
    out = []
    for i in range(12):
        y, m = year + (start_month - 1 + i) // 12, (start_month - 1 + i) % 12 + 1
        out.append({"year": y, **_personal_month(_personal_year(day, month, y)["number"], m)})
    return out


# ======================================================================== #
# Three-number interplay (Mulank × Bhagyank × Namank)
# ======================================================================== #

# Standard Indian-numerology planet friendships. Venus/Mars is disputed across
# sources (mulank_content.REL_CONFLICTS) — marked neutral here to avoid an
# unsupported claim in either direction.
_FRIENDSHIPS = {
    1: {2: "friend", 3: "friend", 4: "enemy",   5: "neutral", 6: "enemy",   7: "neutral", 8: "enemy",  9: "friend"},
    2: {1: "friend", 3: "neutral", 4: "enemy",   5: "friend",  6: "neutral", 7: "enemy",   8: "neutral", 9: "neutral"},
    3: {1: "friend", 2: "friend", 4: "enemy",   5: "enemy",  6: "enemy",   7: "neutral", 8: "neutral", 9: "friend"},
    4: {1: "enemy",  2: "neutral", 3: "enemy",   5: "friend",  6: "friend",  7: "enemy",   8: "friend",  9: "enemy"},
    5: {1: "neutral", 2: "friend", 3: "enemy",   4: "friend",  6: "friend",  7: "enemy",   8: "friend",  9: "enemy"},
    6: {1: "enemy",  2: "enemy",  3: "enemy",   4: "friend",  5: "friend",  7: "neutral", 8: "friend",  9: "neutral"},
    7: {1: "neutral", 2: "friend", 3: "neutral", 4: "enemy",   5: "enemy",   6: "neutral", 8: "neutral", 9: "friend"},
    8: {1: "enemy",  2: "neutral", 3: "neutral", 4: "friend",  5: "friend",  6: "friend",  7: "neutral", 9: "enemy"},
    9: {1: "friend", 2: "neutral", 3: "friend", 4: "enemy",   5: "enemy",   6: "neutral", 7: "friend",  8: "enemy"},
}


def _planet_relation(n1: int, n2: int) -> str:
    if n1 == n2:
        return "same"
    return _FRIENDSHIPS.get(n1, {}).get(n2, "neutral")


def compute_interplay(mulank: int, bhagyank: int, namank: int) -> dict:
    """Qualitative three-number interplay analysis.

    Returns pairwise planet relationships, an overall harmony label
    (harmonious / mixed / challenging), dominant planet if any, and which
    single-digit numbers are absent from the trio.
    """
    planets = [PLANETS[mulank], PLANETS[bhagyank], PLANETS[namank]]

    relations = {
        "mulank_bhagyank": _planet_relation(mulank, bhagyank),
        "mulank_namank": _planet_relation(mulank, namank),
        "bhagyank_namank": _planet_relation(bhagyank, namank),
    }

    rel_vals = list(relations.values())
    harmony = sum(1 for r in rel_vals if r in ("friend", "same"))
    tension = sum(1 for r in rel_vals if r == "enemy")

    if harmony >= 2 and tension == 0:
        overall = "harmonious"
    elif tension >= 2:
        overall = "challenging"
    else:
        overall = "mixed"

    planet_counts = Counter(planets)
    top = planet_counts.most_common(1)[0]
    dominant = top[0] if top[1] > 1 else None

    return {
        "numbers": {"mulank": mulank, "bhagyank": bhagyank, "namank": namank},
        "planets": {"mulank": PLANETS[mulank], "bhagyank": PLANETS[bhagyank],
                    "namank": PLANETS[namank]},
        "relations": relations,
        "overall": overall,
        "dominant_planet": dominant,
        "unique_numbers": sorted(set([mulank, bhagyank, namank])),
        "absent_numbers": sorted(set(range(1, 10)) - {mulank, bhagyank, namank}),
    }


# ======================================================================== #
# Full blueprint (the new product's top-level entry point)
# ======================================================================== #

def compute_numerology_blueprint(day: int, month: int, year: int, name: str,
                                 today=None) -> dict:
    """Complete Numerology Blueprint — deterministic engine.

    Calls compute_mulank() for the base, then layers on Namank, Lo Shu Grid,
    compound numbers, a 9-year personal-year cycle, 12-month personal months,
    and three-number interplay. This is the P0 expanded engine the preview and
    paid report both build from.
    """
    base = compute_mulank(day, month, year, today=today)
    ref = _reference_date(today)

    namank = compute_namank(name)
    lo_shu = compute_lo_shu(day, month, year)

    year_cycle = compute_personal_year_cycle(day, month, ref.year, n=9)
    monthly = compute_personal_months(day, month, ref.year, ref.month)      # from the reference (purchase) month on, never months already gone

    interplay = compute_interplay(
        base["mulank"]["number"],
        base["bhagyank"]["number"],
        namank["number"],
    )

    mulank_w = base["mulank"]["working"]
    bhagyank_w = base["bhagyank"]["working"]
    compound_numbers = {
        "mulank": mulank_w[0] if len(mulank_w) > 1 else None,
        "bhagyank": bhagyank_w[0] if len(bhagyank_w) > 1 else None,
        "namank": namank["compound"],
    }

    result = dict(base)
    result["product"] = "numerology_blueprint"
    result["meta"]["name"] = name
    result["namank"] = namank
    result["lo_shu"] = lo_shu
    result["compound_numbers"] = compound_numbers
    result["personal_year_cycle"] = year_cycle
    result["personal_months"] = monthly
    result["interplay"] = interplay

    return result
