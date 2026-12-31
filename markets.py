"""Markets: which price, currency and Razorpay account a report is sold in.

Two markets (docs/usd-pages-plan.md):
  * "in" — the Indian pages (/en/*, /hi/*): INR prices from api.py, the India Razorpay account.
  * "us" — the USD pages (/us/*): USD prices below, the international Razorpay account.

The market is decided on the SERVER when /api/kundli stores the report, from the page path the
report came from (its variant), and saved in report meta. A buyer cannot move an Indian report to
USD at order time. (They can submit the India form from abroad: that is just the India price, which
is public anyway, on the India account, which takes Indian payment methods.)

Every Razorpay object we create on the international account is in USD, and every one on the India
account in INR, so a payment row's `currency` also tells us which account owns its order. Reconcile,
verify and refund rely on that.

Amounts are in the currency's minor unit (paise / cents), like payments.amount_paise.

Env (owner sets with `eb setenv`; never in code):
  RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET / RAZORPAY_WEBHOOK_SECRET                  India account
  RAZORPAY_INTL_KEY_ID / RAZORPAY_INTL_KEY_SECRET / RAZORPAY_INTL_WEBHOOK_SECRET   international account
"""
import os

IN, US = "in", "us"
INDIA_ACCOUNT, INTL_ACCOUNT = "in", "intl"

# USD prices in cents, by product. A product missing here cannot be sold on a /us/ page.
USD_PRICES = {
    "blueprint": 999,             # $9.99 (struck $24.99 on the page), owner 23 Dec 2026: demand test (was $29.99 / $49, before that $49.90 / $99)
    "numerology_mulank": 999,     # $9.99 (struck $24.99 on the page), owner 23 Dec 2026: demand test (was $29.99 / $49); /us/numerology (numerology_us.py)
    "career_intelligence": 999,   # $9.99 (struck $24.99), same as the other US pages; /us/career-intelligence and -v2: rerun tools/build_us_career_pages.py after a change
}
# The struck-through regular price shown next to the USD price (owner's figures). Never charged.
USD_LIST_PRICES = {
    "blueprint": 2499,
    "numerology_mulank": 2499,
    "career_intelligence": 2499,
}

_ENV = {
    INDIA_ACCOUNT: ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET"),
    INTL_ACCOUNT: ("RAZORPAY_INTL_KEY_ID", "RAZORPAY_INTL_KEY_SECRET", "RAZORPAY_INTL_WEBHOOK_SECRET"),
}
ACCOUNTS = tuple(_ENV)


def market_of_variant(variant) -> str:
    """The market a page path belongs to: '/us/...' is US, everything else India."""
    return US if str(variant or "").startswith("/us/") else IN


def market_of(rec) -> str:
    """Market of a stored report. Accepts either read shape: api/reports_v2 ({"payload": ...})
    or db_v2.get_report ({"report_data": ...}). A report from before markets existed is India."""
    rec = rec or {}
    payload = rec.get("payload") or rec.get("report_data") or {}
    return US if ((payload.get("meta") or {}).get("market") == US) else IN


def usd_price(product) -> int | None:
    return USD_PRICES.get(product or "")


def account_for_currency(currency) -> str:
    return INTL_ACCOUNT if (currency or "").upper() == "USD" else INDIA_ACCOUNT


def account_for_market(market) -> str:
    return INTL_ACCOUNT if market == US else INDIA_ACCOUNT


def creds(account) -> tuple[str, str, str]:
    """(key_id, key_secret, webhook_secret) for an account; empty strings when unset."""
    return tuple(os.getenv(name, "") for name in _ENV[account])


def format_amount(minor, currency) -> str:
    """'$9.99' for USD; '999' for INR (the India WhatsApp template already prints the ₹)."""
    minor = int(minor or 0)
    if (currency or "").upper() == "USD":
        return f"${minor // 100}.{minor % 100:02d}"
    return str(minor // 100)


def intl_phone_parts(raw):
    """A /us/ page's optional WhatsApp number -> (country code, national number), or None when empty.

    The /us/ pages send "+<country code> <number>" WITH the space, because the split cannot be recovered from the
    digits alone: db/flows_v2.split_phone keeps the last 10 digits and calls everything 10 digits long Indian, so
    Singapore +65 8123 4567 would become +91 6581234567, a stranger's Indian number (audit 2026-12-22, finding 1).
    Raises ValueError for anything not plausible (E.164: 10 to 15 digits in all), never guesses (CLAUDE.md §1)."""
    import re
    s = str(raw or "").strip()
    if not s:
        return None
    m = re.fullmatch(r"\+(\d{1,3})\s+([\d\s\-().]+)", s)
    if not m:
        raise ValueError("phone_invalid")
    cc, national = m.group(1), re.sub(r"\D", "", m.group(2))
    if cc.startswith("0"):                       # no country code starts with 0 (+091 would be undeliverable)
        raise ValueError("phone_invalid")
    if national.startswith("0"):                 # trunk prefix (UK, AU, ...)
        national = national[1:]
    if len(national) < 6 or not 10 <= len(cc) + len(national) <= 15:
        raise ValueError("phone_invalid")
    # The two codes these pages mostly see have fixed shapes, which also catches the code typed twice
    # ("+1 1 415 555 0123", "+91 91 98765 43210"): US/Canada = 10 digits, never starting 0/1; India mobile = 10 from 6-9.
    if cc == "1" and not re.fullmatch(r"[2-9]\d{9}", national):
        raise ValueError("phone_invalid")
    if cc == "91" and not re.fullmatch(r"[6-9]\d{9}", national):
        raise ValueError("phone_invalid")
    return "+" + cc, national
