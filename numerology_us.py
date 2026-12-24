"""The US numerology page (/us/numerology): USD price, its form rules, and the US pass over numerology pages.

The numerology renderers (numerology_preview / _viewer / _teaser / _landing, blueprint_report) are shared with India
and print rupee prices. They are NOT changed for the US: like the Hindi *_hi.localize() modules, `localize()` runs
AFTER rendering on a US report's pages and swaps each India price string for the US one. tests/test_us_numerology.py
renders every page a US buyer sees and fails if a rupee sign survives, so a new India price string cannot slip through.

Decisions (owner, 21 Dec 2026; docs/usd-pages-plan.md; price 23 Dec 2026): $9.99, with $24.99 struck through; email required, WhatsApp
optional (any country); English only; canonical /en/numerology; not in the sitemap; not on the homepage.
"""
import re

import markets
import mulank_form
import mulank_pricing
import numerology_preview

VARIANT = "/us/numerology"
# The US form's consent wording (email, plus WhatsApp only if a number is given). Deliberately NOT in
# winback.CONSENT_VERSIONS, and /us/ variants are not in winback.LINKS: no India-template reminder reaches a US buyer.
CONSENT_V = "2026-12-us-mulank-2"   # 2: no WhatsApp on the form, terms/privacy only (2026-12-22)
PRODUCT_KEY = "numerology_mulank"           # key in markets.USD_PRICES
CURRENCY = "USD"


def is_us(rec) -> bool:
    """True for a numerology report made on the US page (meta.market, set by /api/mulank from its variant)."""
    return markets.market_of(rec) == markets.US


def price() -> int:
    return markets.USD_PRICES[PRODUCT_KEY]


def list_price() -> int:
    return markets.USD_LIST_PRICES[PRODUCT_KEY]


def usd(cents: int) -> str:
    """'$49', '$9.99': whole dollars without cents, like the India pages print '₹999'."""
    d, c = divmod(int(cents), 100)
    return f"${d:,}" + (f".{c:02d}" if c else "")


# The US names for the three numbers (owner brief, 2026-12-22). Each is checked against numerology.py, not just renamed:
#   Mulank   = the birth day reduced to one digit (compute_mulank)                    -> "Birthday Number"
#   Bhagyank = digit sums of day + month + year, reduced to one digit (compute_mulank) -> "Life Path Number"
#              (we never keep 11/22/33 as master numbers; the US FAQ says so)
#   Namank   = the full name's Chaldean letter values, reduced to one digit (compute_namank) -> "Name Number"
# The calculations are unchanged. Combined labels the India renderers print ("Mulank (Birth Day)", "Namank (Name Number)")
# are listed before the bare words so they never come out doubled ("Name Number (Name Number)").
TERMS = [
    ("Sample Mulank Numerology Report", "Sample Numerology Report"),
    ("Mulank Numerology Report", "Numerology Report"),
    ('Namank <span class="nc-sub">(Name Number)</span>', "Name Number"),
    ("Namank (Name Number)", "Name Number"),
    ("Bhagyank (Life Path)", "Life Path Number"),
    ("Mulank (Birth Day)", "Birthday Number"),
    ("(Namank decoded)", "(your Name Number decoded)"),
    ("reads Mulank as", "reads the Birthday Number as"),
    ("and Bhagyank as", "and the Life Path Number as"),
    ("A Kundli reading is", "A birth-chart astrology reading is"),
    ("used in Jyotish", "used in Vedic astrology"),
    ("Mulank", "Birthday Number"),
    ("Bhagyank", "Life Path Number"),
    ("Namank", "Name Number"),
]
# British spellings found in the rendered teaser, preview, blueprint report and landing parts (American English for the
# US experience). Stems, so every form is covered ("favour" -> favor, favours, favoured, favourable, favourite).
# No stem may sit inside another word ("realis" would hit "realism"), so only safe stems are listed.
SPELLING = [("favour", "favor"), ("Favour", "Favor"), ("colour", "color"), ("Colour", "Color"),
            ("centred", "centered"), ("centre", "center"), ("Centre", "Center"),
            ("behaviour", "behavior"), ("Behaviour", "Behavior"), ("honour", "honor"), ("labour", "labor"),
            ("organisation", "organization"), ("Organisation", "Organization"), ("organise", "organize"),
            ("organising", "organizing"), ("recognis", "recogniz"), ("Recognis", "Recogniz"),
            ("personalis", "personaliz"), ("Personalis", "Personaliz"), ("prioritis", "prioritiz"), ("stabilis", "stabiliz"), ("Stabilis", "Stabiliz"),
            ("realise", "realize"), ("realising", "realizing"), ("programme", "program"), ("channelling", "channeling"), ("Sceptre", "Scepter"), ("sceptre", "scepter"),
            ("date of birth", "birth date"), ("Date of birth", "Birth date")]


def _swaps() -> list:
    """(India text, US text) pairs, longest first so '₹1,999' is never half-replaced by '₹999'."""
    inr = numerology_preview.inr
    now_in, list_in = mulank_pricing.MULANK_PRICE_PAISE, mulank_pricing.MULANK_LIST_PRICE_PAISE
    pairs = [(numerology_preview.fine(), ""),        # preview PDF: the statement stays once, on the page with the price
             ('<span>Secure payment</span>', '<span>Secure one-time payment. No subscription.</span>'),
             (inr(list_in), usd(list_price())), (inr(list_in - now_in), usd(list_price() - price())),
             (inr(now_in), usd(price())),
             ("href='/en/numerology'", "href='/us/numerology'"), ('href="/en/numerology"', 'href="/us/numerology"')]
    return sorted(pairs, key=lambda p: -len(p[0])) + TERMS + SPELLING      # TERMS keep their own order (combined labels first)


_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_DMY = re.compile(r"\b([1-9]|[12]\d|3[01]) (" + _MONTHS + r")(?: (\d{4}))?\b")


_DOTTED = re.compile(r"\b(0[1-9]|[12]\d|3[01])·(0[1-9]|1[0-2])·(\d{4})\b")
_MONTH_NAMES = _MONTHS.split("|")


def _us_dotted(m) -> str:
    """'14·03·1991' (day·month·year, in the preview's working) -> 'March 14, 1991': unambiguous for a US reader."""
    return f"{_MONTH_NAMES[int(m.group(2)) - 1]} {int(m.group(1))}, {m.group(3)}"


def _us_date(m) -> str:
    """'13 November 2026' -> 'November 13, 2026'; '1 January' -> 'January 1' (the report prints dates day first)."""
    d, mon, y = m.group(1), m.group(2), m.group(3)
    return f"{mon} {d}, {y}" if y else f"{mon} {d}"


def localize(value):
    """US pass over rendered numerology output: a string, or a dict/list of them (the JSON fragments). Report links
    (/en/numerology/preview/..., /en/numerology/report/...) are left alone; only the landing link becomes /us/."""
    if isinstance(value, str):
        for a, b in _swaps():
            value = value.replace(a, b)
        return _DOTTED.sub(_us_dotted, _DMY.sub(_us_date, value))
    if isinstance(value, dict):
        return {k: localize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [localize(v) for v in value]
    return value


# ------------------------------------------------------------------ landing parts (US wording; India's are unchanged)
BTN_NOTE = ("No credit card needed for the preview. The full report is optional: "
            f"{usd(price())}, one-time, no subscription.")
BTN_NOTE_OFF = "No credit card required."          # nothing can be bought: do not mention a paid report


def btn_note(state: str) -> str:
    return BTN_NOTE_OFF if state == "off" else BTN_NOTE


def offer() -> dict:
    """The offer the US page shows once the preview is open (the India _offer, in USD)."""
    import numerology_preview as P
    return {"offer": {"price": usd(price()), "list_price": usd(list_price()),
                      "cta": localize(P.CTA1).replace("\u00a0", " "), "bar": P.CTA_BAR}}


# ------------------------------------------------------------------ form
MESSAGES = {
    "email_required": "Please enter your email address. We send your report there.",
    "email_invalid": "Please check your email address.",
    "phone_invalid": "Please check your WhatsApp number and country code (1 for the US), or leave it empty.",
}
_EMAIL_RE = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]{2,}")


class FormError(mulank_form.FormError):
    def detail(self) -> dict:
        msg = MESSAGES.get(self.code) or mulank_form.MESSAGES.get(self.code, mulank_form.MESSAGES["invalid"])
        return {"field": self.field, "code": self.code, "message": msg}


def clean_intl_phone(raw) -> tuple | None:
    """Optional WhatsApp number, sent as "+<country code> <number>": None when empty, else (country code, national
    number) from markets.intl_phone_parts, so the country code is stored as typed. Anything else is an error."""
    try:
        return markets.intl_phone_parts(raw)
    except ValueError:
        raise FormError("phone", "phone_invalid")


def validate(form: dict, today=None) -> dict:
    """The India form's rules for consent, name, date of birth and gender (mulank_form), plus: email required,
    WhatsApp optional and international. Returns the India shape with phone = (country code, national) or None,
    and email."""
    if not form.get("consent_terms") is True:
        raise FormError("consent_terms", "consent_required")
    try:
        name = numerology_preview.clean_name(form.get("name"))
    except ValueError:
        raise FormError("name", "name_required" if not str(form.get("name") or "").strip() else "name_invalid")
    if not any(ch.isalpha() for ch in name):
        raise FormError("name", "name_invalid")
    try:
        d, mo, y = mulank_form.parse_dob(form.get("dob"), today=today)
    except mulank_form.FormError as e:
        raise FormError(e.field, e.code)
    gender = form.get("gender")
    gender = None if gender in (None, "") else gender
    if gender is not None and gender not in mulank_form.GENDERS:
        raise FormError("gender", "gender_invalid")
    email = str(form.get("email") or "").strip()
    if not email:
        raise FormError("email", "email_required")
    if len(email) > 254 or not _EMAIL_RE.fullmatch(email):
        raise FormError("email", "email_invalid")
    from datetime import date
    return {"name": name, "dob_iso": date(y, mo, d).isoformat(), "day": d, "month": mo, "year": y,
            "gender": gender, "phone": clean_intl_phone(form.get("phone")), "email": email.lower(),
            "marketing_optin": form.get("marketing_optin") is True}


# ------------------------------------------------------------------ delivery email
def email_text(name: str, link: str, has_pdf: bool = True) -> tuple[str, str]:
    """(subject, body) for the paid report email. English, no Hindi greeting (the India email says "Namaste ... ji").
    Says the PDF is attached only when it is (audit 2026-12-22, finding 3); otherwise points to the download link."""
    who = (name or "").strip() or "there"
    pdf_line = ("The PDF is attached. Keep this link: it is private to you." if has_pdf else
                "You can download the PDF from that page. Keep this link: it is private to you.")
    return ("Your Axtroshastra Numerology Report",
            f"Hi {who},\n\nThank you for your purchase. Your complete numerology report is ready:\n{link}\n\n"
            f"{pdf_line}\n\n"
            "What did you think? Reply with an honest review, good or bad. We publish it only if you say we may.\n\n"
            "Questions? Reply to this email or write to support@axtroshastra.com.\n\nAxtroshastra")
