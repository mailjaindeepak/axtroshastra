"""The US numerology page (/us/numerology): USD price, its form rules, and the US pass over numerology pages.

The numerology renderers (numerology_preview / _viewer / _teaser / _landing, blueprint_report) are shared with India
and print rupee prices. They are NOT changed for the US: like the Hindi *_hi.localize() modules, `localize()` runs
AFTER rendering on a US report's pages and swaps each India price string for the US one. tests/test_us_numerology.py
renders every page a US buyer sees and fails if a rupee sign survives, so a new India price string cannot slip through.

Decisions (owner, 21 Dec 2026; docs/usd-pages-plan.md): $49, with $99 struck through; email required, WhatsApp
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
CONSENT_V = "2026-12-us-mulank"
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
    """'$49', '$99', '$49.90': whole dollars without cents, like the India pages print '₹999'."""
    d, c = divmod(int(cents), 100)
    return f"${d:,}" + (f".{c:02d}" if c else "")


def _swaps() -> list:
    """(India text, US text) pairs, longest first so '₹1,999' is never half-replaced by '₹999'."""
    inr = numerology_preview.inr
    now_in, list_in = mulank_pricing.MULANK_PRICE_PAISE, mulank_pricing.MULANK_LIST_PRICE_PAISE
    pairs = [(inr(list_in), usd(list_price())), (inr(list_in - now_in), usd(list_price() - price())),
             (inr(now_in), usd(price())),
             ("href='/en/numerology'", "href='/us/numerology'"), ('href="/en/numerology"', 'href="/us/numerology"')]
    return sorted(pairs, key=lambda p: -len(p[0]))


def localize(value):
    """US pass over rendered numerology output: a string, or a dict/list of them (the JSON fragments). Report links
    (/en/numerology/preview/..., /en/numerology/report/...) are left alone; only the landing link becomes /us/."""
    if isinstance(value, str):
        for a, b in _swaps():
            value = value.replace(a, b)
        return value
    if isinstance(value, dict):
        return {k: localize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [localize(v) for v in value]
    return value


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
            "Questions? Reply to this email or write to support@axtroshastra.com.\n\nAxtroshastra")
