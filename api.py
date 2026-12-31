"""
Axtroshastra API — production wiring.

POST /api/kundli      : compute FULL report server-side, store, return TEASER only
POST /api/order       : create LIVE Razorpay order bound to report_id
POST /api/webhook     : payment.captured -> mark paid (HMAC-verified, source of truth)
POST /api/verify      : client-side fallback — verify Razorpay signature & mark paid
GET  /api/report/{id} : full JSON only if paid
GET  /                : landing page ; GET /report/{id} : report view

Env vars (set in Railway/Render dashboard, never in code or git):
  RAZORPAY_KEY_ID          rzp_live_xxx
  RAZORPAY_KEY_SECRET      xxx
  RAZORPAY_WEBHOOK_SECRET  from Dashboard > Settings > Webhooks
  DB_PATH                  default ./data/reports.db (mount a volume here)
  DEMO_MODE                unset in production. "1" enables /api/_demo_pay for local testing.

Razorpay dashboard prerequisites:
  1. Settings > Payment capture -> AUTO capture (else payment.captured never fires)
  2. Settings > Webhooks -> https://<your-domain>/api/webhook , event: payment.captured
"""
import functools, hashlib, hmac, json, logging, os, re, secrets, sqlite3, threading, time
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass
import dbcompat
from datetime import datetime, timedelta
from fastapi import FastAPI, HTTPException, Request, BackgroundTasks
from fastapi.responses import (FileResponse, HTMLResponse, JSONResponse,
                               PlainTextResponse, RedirectResponse, Response)
from pydantic import BaseModel, Field, field_validator

from engine import compute_report
from report_view import render_report, render_milan, render_blueprint, render_vidyarthi, render_vyapar, north_chart_svg
from report_view_v2 import render_report_v2   # marriage report v2 (4-tier, LLM-narrated)
from products import compute_milan, compute_blueprint, compute_vyapar
from vidyarthi import compute_vidyarthi_report
import career_growth_report
import career_intelligence_report                 # premium /en/career-intelligence product
from geocoding import resolve as geocode          # (#1) accurate, cached geocoding
from geocoding import resolve_detailed             # (#1) with resolved/source provenance
import payments, delivery, extensions
import pdfgen                # browser-quality PDF: pre-generated at payment, cached
import users                 # account layer: create/link a user at payment time
import auth                  # OTP login + session layer
import whatsapp_sender
import winback               # abandoned-checkout / abandoned-lead WhatsApp messages (finder + claim)
import narrative             # optional LLM prose layer (Claude/OpenAI), off by default
import tracking              # server-side Purchase -> Meta CAPI + GA4 MP, env-gated OFF
import gazetteer             # (#6) payments, (#7) delivery, endpoints
from ratelimit import RateLimitMiddleware, captcha_ok   # (#4) rate limit + bot defense

import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "db"))
import db_v2, events_v2, reports_v2, payments_v2   # v2 MySQL-native layer (Piece 4 beacon + Piece 5 cutover)
from beacon import EventIn, beacon_context, clean_page_url   # pure /api/event request-parsing

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                    format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("axtroshastra")

app = FastAPI(title="Axtroshastra API", docs_url=None, redoc_url=None)
app.add_middleware(RateLimitMiddleware)   # (#4)
import mulank_payment, mulank_routes       # Mulank-only payment routes (own verification)
app.include_router(mulank_routes.router)
BASE = os.path.dirname(os.path.abspath(__file__))

# ---- ChatGPT / OpenAI Ads (OAIQ) pixel -------------------------------------
OAIQ_PIXEL_ID = os.getenv("OAIQ_PIXEL_ID", "R75Tit1TvD1Jm8uJDnGStU").strip()

# ---- Google Ads conversion --------------------------------------------------
GADS_CONVERSION_SEND_TO = os.getenv(
    "GADS_CONVERSION_SEND_TO", "AW-18380046629/o7NbCJali5cdEKWCpbxE").strip()
GADS_LEAD_SEND_TO = os.getenv(
    "GADS_LEAD_SEND_TO", "AW-18380046629/eHoDCO7x6JkdEKWCpbxE").strip()
GADS_CHECKOUT_SEND_TO = os.getenv(
    "GADS_CHECKOUT_SEND_TO", "AW-18380046629/2LE5CI7K7JkdEKWCpbxE").strip()

# ---- X (Twitter) pixel -----------------------------------------------------
X_PIXEL_ID = os.getenv("X_PIXEL_ID", "rgvp6").strip()

# ---- Meta Pixel, split by domain -------------------------------------------
# axtroshastra.com and axtroshastra.in serve the same app off one CloudFront
# distribution, but each domain gets its own Meta Pixel so the .in dataset
# never ingests events from the .com domain (categorized by Meta). The .com id
# is the one hardcoded in pages/*.html and _TRACKING_HEAD; for .in requests
# this middleware rewrites it in every HTML response. CloudFront forwards the
# viewer Host header (Managed-AllViewer) and never caches our HTML (origin
# sends no Cache-Control), so the swap is per-request safe.
META_PIXEL_ID_COM = "1133766182500475"
META_PIXEL_ID_IN = os.getenv("META_PIXEL_ID_IN", "4575834769362738")


@app.middleware("http")
async def _pixel_by_domain(request: Request, call_next):
    response = await call_next(request)
    host = (request.headers.get("host") or "").split(":")[0].lower()
    is_in = host == "axtroshastra.in" or host.endswith(".axtroshastra.in")
    is_com = host == "axtroshastra.com" or host.endswith(".axtroshastra.com")
    if ((is_in or is_com)
            and response.headers.get("content-type", "").startswith("text/html")):
        import re
        body = b""
        async for chunk in response.body_iterator:
            body += chunk
        # .in fires its own Meta Pixel so the .in dataset never sees .com traffic.
        if is_in:
            body = body.replace(META_PIXEL_ID_COM.encode(),
                                META_PIXEL_ID_IN.encode())
        # Neither public domain carries the client-side LinkedIn tag/bridge:
        # strip the server-injected block so window.fbq is left native (the
        # LinkedIn wrapper re-points window.fbq and could disrupt Meta's event
        # dispatch). Server-side LinkedIn CAPI (tracking.py) is separate and
        # unaffected.
        body = re.sub(rb"<!--AXLI-START-->.*?<!--AXLI-END-->", b"",
                      body, flags=re.DOTALL)
        response.headers["content-length"] = str(len(body))
        return Response(content=body, status_code=response.status_code,
                        headers=dict(response.headers),
                        media_type=response.media_type)
    return response

@app.on_event("startup")
def _warm_gazetteer():
    try:
        gazetteer.suggest("mumbai", 1)
    except Exception:
        pass


@app.on_event("startup")
def _allow_email_only_users():
    """The /us/ pages take buyers with an email and no phone, which needs users.mobile NULL-able
    (db_v2.allow_email_only_users). Runs only when the US pages are switched on, so a deploy that
    keeps them dark never touches the users table. Idempotent; never blocks start-up."""
    if os.getenv("US_PAGES_ENABLED", "") != "1":
        return
    try:
        conn = db_v2.get_conn()
        try:
            if db_v2.allow_email_only_users(conn):
                logger.warning("[users] schema: users.country_code/mobile are now NULL-able (email-only accounts)")
        finally:
            conn.close()
    except Exception as e:
        logger.error("[users] email-only schema change failed; US buyers without WhatsApp cannot check out: %s", e)


@app.on_event("startup")
def _allow_engagement_events():
    """events.event_name is an ENUM: add 'scroll' and 'button_click' to an existing database
    (events_v2.allow_engagement_events). Idempotent; never blocks start-up."""
    try:
        conn = db_v2.get_conn()
        try:
            if events_v2.allow_engagement_events(conn):
                logger.warning("[events] schema: events.event_name now accepts scroll and button_click")
        finally:
            conn.close()
    except Exception as e:
        logger.error("[events] schema change failed; scroll and button_click events will not be saved: %s", e)


@app.on_event("startup")
def _log_db_target():
    """Log which storage backend the app actually connected to, and prove the
    connection works, at boot. This makes a misconfig obvious in `eb logs`
    instead of silent: e.g. our RDS listens on the NON-default port 1232, so if
    DB_PORT is ever dropped from the env the app would try :3306, and this line
    prints the wrong target + CONNECT FAILED right at startup. Password is never
    logged — only backend and host:port/db (or the sqlite path)."""
    if dbcompat.using_mysql():
        backend = "mysql"
        target = (f"{os.getenv('DB_HOST')}:{os.getenv('DB_PORT', '3306')}"
                  f"/{os.getenv('DB_NAME')}")
    else:
        backend = "sqlite"
        target = os.getenv("DB_PATH", os.path.join(BASE, "data", "reports.db"))
    try:
        with db() as c:
            c.execute("SELECT 1")
        logger.info("[db] connected OK  backend=%s  target=%s", backend, target)
    except Exception as e:
        logger.error("[db] CONNECT FAILED  backend=%s  target=%s  err=%s",
                     backend, target, e)


PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")   # e.g. https://axtroshastra.com

PRODUCT_LABEL = {"marriage": "Marriage Timing", "milan": "Compatibility Report",
                  "blueprint": "Life Blueprint", "vidyarthi": "Career & Academic Timing",
                  "vyapar": "Business Growth Report", "career_growth": "Career Report",
                  "career_intelligence": "Career Intelligence Report",
                  "career_intelligence_v2": "Career Intelligence Report",
                  "diwali": "Diwali Wealth & Prosperity Report",
                  "annual_report": "Annual Report",
                  "numerology_mulank": "Numerology Report",
                  "numerology_blueprint": "Numerology Report",
                  "vastu_career": "Vastu Career Report",
                  "relationship_harmony": "Relationship Harmony Vastu Report"}

# Visual identity per product for the account dashboard cards. Minimal gold
# line-art SVGs (one consistent set, stroke #E4B04A, weight ~1.5), sitting on a
# unified navy header — products differ by ICON, not by band colour. Inlined so
# there are no external files/deps and no heavy PDF-thumbnail work.
_SVG_OPEN = ('<svg viewBox="0 0 32 32" fill="none" stroke="#E4B04A" '
             'stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" '
             'aria-hidden="true">')
PRODUCT_SVG = {
    # marriage — a solitaire band: ring hoop with a diamond above.
    "marriage": _SVG_OPEN + '<circle cx="16" cy="20.5" r="7"/>'
                '<path d="M12 12 L16 6 L20 12 L16 15 Z"/>'
                '<path d="M12 12 H20"/></svg>',
    # compatibility (milan) — two interlocking rings.
    "milan": _SVG_OPEN + '<circle cx="12.5" cy="16" r="6.5"/>'
             '<circle cx="19.5" cy="16" r="6.5"/></svg>',
    # life blueprint (jeevan) — a lit diya: bowl with a flame.
    "blueprint": _SVG_OPEN + '<path d="M6 20 H26 Q16 27 6 20 Z"/>'
                 '<path d="M16 19 C12.5 15 16 12 16 8 C16 12 19.5 15 16 19 Z"/></svg>',
    # career (vidyarthi) — a graduation cap with tassel.
    "vidyarthi": _SVG_OPEN + '<path d="M4 13 L16 8 L28 13 L16 18 Z"/>'
                 '<path d="M9 15 V21 Q16 24 23 21 V15"/>'
                 '<path d="M28 13 V20.5"/><circle cx="28" cy="21.5" r="1"/></svg>',
    # business growth (vyapar) — an upward growth arrow over a baseline.
    "vyapar": _SVG_OPEN + '<path d="M5 25 H27"/>'
              '<path d="M8 21 L14 15 L18 19 L25 10"/>'
              '<path d="M25 10 H20 M25 10 V15"/></svg>',
    # career growth (career_growth) — an upward trend line with a peak marker,
    # distinct from vidyarthi's graduation cap (a different product: job-switch
    # timing for working professionals, not student career/academic timing).
    "career_growth": _SVG_OPEN + '<path d="M5 23 L12 16 L17 20 L27 9"/>'
                     '<path d="M20 9 H27 V16"/></svg>',
    # career intelligence — a compass/target: strategic direction for senior
    # professionals (premium product), distinct from career_growth's trend line.
    "career_intelligence": _SVG_OPEN + '<circle cx="16" cy="16" r="11"/>'
                           '<path d="M20.5 11.5 L14.5 14.5 L11.5 20.5 L17.5 17.5 Z"/>'
                           '<circle cx="16" cy="16" r="1.3"/></svg>',
    "career_intelligence_v2": _SVG_OPEN + '<circle cx="16" cy="16" r="11"/>'
                               '<path d="M20.5 11.5 L14.5 14.5 L11.5 20.5 L17.5 17.5 Z"/>'
                               '<circle cx="16" cy="16" r="1.3"/></svg>',
    # diwali — a diya with three rays above the flame.
    "diwali": _SVG_OPEN + '<path d="M6 21 H26 Q16 28 6 21 Z"/>'
              '<path d="M16 20 C13 16.5 16 14 16 10.5 C16 14 19 16.5 16 20 Z"/>'
              '<path d="M16 4 V6.5 M10 6.5 L11.5 8.5 M22 6.5 L20.5 8.5"/></svg>',
    # annual_report: a 4-point star inside a circle (New Year, no festival art).
    "annual_report": _SVG_OPEN + '<circle cx="16" cy="16" r="11"/>'
                     '<path d="M16 8 Q17 15 24 16 Q17 17 16 24 Q15 17 8 16 Q15 15 16 8 Z"/></svg>',
    # vastu career — a compass: ring with a needle.
    "vastu_career": _SVG_OPEN + '<circle cx="16" cy="16" r="10"/>'
                    '<path d="M20 12 L17.5 18 L11.5 20.5 L14 14.5 Z"/></svg>',
    # relationship harmony vastu — a heart inside a ring.
    "relationship_harmony": _SVG_OPEN + '<circle cx="16" cy="16" r="11"/>'
                            '<path d="M16 21.5 C11 18 10 14.5 12.5 13 C14 12.2 15.5 12.8 16 14 C16.5 12.8 18 12.2 19.5 13 C22 14.5 21 18 16 21.5 Z"/></svg>',
    # numerology (Mulank) — a 3x3 grid of numbers, the classic numerology square.
    "numerology_mulank": _SVG_OPEN + '<rect x="6" y="6" width="20" height="20" rx="3"/>'
                         '<path d="M12.7 6 V26 M19.3 6 V26 M6 12.7 H26 M6 19.3 H26"/></svg>',
    "numerology_blueprint": _SVG_OPEN + '<rect x="6" y="6" width="20" height="20" rx="3"/>'
                             '<path d="M12.7 6 V26 M19.3 6 V26 M6 12.7 H26 M6 19.3 H26"/></svg>',
}

def _display_name(payload: dict) -> str:
    """Safe display name for any product. Milan reports have meta.p1/p2 and NO
    meta.name — indexing meta['name'] crashed the webhook mid-way for every
    milan payment (paid got marked, but user creation / WhatsApp / email never
    ran). Always use this instead of meta['name']."""
    meta = (payload or {}).get("meta") or {}
    if meta.get("name"):
        return meta["name"]
    if meta.get("p1") and meta.get("p2"):
        return f"{meta['p1']} & {meta['p2']}"
    return "ji"


def _mark_sent(rid: str, note: str = "auto: WhatsApp accepted"):
    """Auto-record 'sent' in dash_delivery so the dashboard doesn't show 'pending'
    for reports a WhatsApp sender actually accepted."""
    try:
        from dashboard.store import set_status
        set_status(db, rid, "sent", note)
    except Exception:
        pass


def _mark_failed(rid: str, reason: str):
    try:
        from dashboard.store import set_status
        set_status(db, rid, "failed", f"auto: WhatsApp failed {reason}"[:200])
    except Exception:
        pass


def _paid_amount(rid: str) -> tuple[int, str]:
    """(minor units, currency) actually charged for a report: its latest captured payment.
    (0, 'INR') for a free pass, an admin unlock with no payment, or any read error."""
    try:
        conn = db_v2.get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT amount_paise, currency FROM payments WHERE report_id=%s AND status='captured' "
                            "ORDER BY created_at DESC LIMIT 1", (rid,))
                row = cur.fetchone()
                if row:
                    return int(row[0] or 0), (row[1] or "INR")
        finally:
            conn.close()
    except Exception:
        pass
    return 0, "INR"


def _wa_params(rid: str, name: str, view_url: str, pdf_url: str, paid=None) -> list:
    """The 4 report_message template params, in order. Amount = what was actually charged
    (payments.amount_paise), so a free pass or an admin unlock with no payment is '0'.
    INR: '999' (the India template prints the ₹). USD: '$9.99' (the international template
    must NOT add its own currency sign; see AISENSY_CAMPAIGN_INTL in send_whatsapp_report)."""
    minor, currency = paid or _paid_amount(rid)
    return [name, markets.format_amount(minor, currency), view_url, pdf_url]


def _is_us_report(rid: str) -> bool:
    """True for a report made on a /us/ page (meta.market). A read error counts as not US, as before this check."""
    try:
        return markets.market_of(get_report(rid)) == markets.US
    except Exception:
        return False


def send_whatsapp_report(phone: str, rid: str, name: str, product: str = "marriage",
                         view_url: str | None = None) -> bool:
    """Fire-and-forget WhatsApp delivery after payment. Never raises; returns True only if sent.

    Sends the AiSensy report_message template (name, amount, view link, PDF link) via whatsapp_sender.
    Sender not configured = quiet skip. Configured but failed = dash_delivery 'failed'."""
    if not (phone and PUBLIC_BASE_URL):
        return False
    try:
        to = phone if phone.startswith("+") else "+91" + phone[-10:]
        view_url = view_url or f"{PUBLIC_BASE_URL}/report/{rid}"
        paid = _paid_amount(rid)
        extra = {}
        if paid[1] == "USD" or _is_us_report(rid):
            # Chosen by the REPORT's market too, not only the payment row: a free pass or an admin unlock on a /us/
            # report has no USD payment, and a failed payments read falls back to INR (audit 2026-12-22, finding 2).
            if paid[1] != "USD":
                paid = (0, "USD")
            # The India template says "Namaste ... ji" and "₹{{2}}", so a USD buyer gets their own template, named by
            # AISENSY_CAMPAIGN_INTL (owner sets it once a USD template is approved). Unset = skip; the email still goes.
            intl = (os.getenv("AISENSY_CAMPAIGN_INTL") or "").strip()
            if not intl:
                logger.info("[whatsapp] %s is a USD report and AISENSY_CAMPAIGN_INTL is not set: WhatsApp skipped", rid)
                return False
            extra["campaign"] = intl
        if whatsapp_sender.send_whatsapp(
                to, rid=rid, name=name,
                params=_wa_params(rid, name, view_url, f"{PUBLIC_BASE_URL}/report/{rid}.pdf", paid=paid), **extra):
            mid = whatsapp_sender.last_result().get("id")
            _mark_sent(rid, f"auto: AiSensy accepted {mid}" if mid else "auto: WhatsApp accepted")
            return True
        if whatsapp_sender.aisensy_ready():
            _mark_failed(rid, whatsapp_sender.last_result().get("error", "unknown"))
    except Exception as e:                            # delivery must never break the webhook
        logger.error("[whatsapp] send failed for %s: %s", rid, e)
    return False


def _full_report_html(payload: dict) -> str:
    """The exact HTML a user sees at /report/{rid} (milan v2 when applicable) —
    used for PDF rendering so the print output matches the on-screen report
    (action bars are print-hidden via CSS)."""
    if payload.get("product") == "milan":
        try:
            import milan_v2
            html = milan_v2.render_milan_v2(payload)
            if (payload.get("meta") or {}).get("lang") == "hi":
                import milan_hi
                html = milan_hi.localize(html)
            return html
        except Exception as e:
            logger.error("[v2] render failed for pdf: %s", e)      # fall through
    return _render_for(payload.get("product", "marriage"), payload)


def _pregenerate_pdf_task(rid: str):
    """Background task after payment: render the browser-quality PDF once and
    cache it, so the download button and the WhatsApp attachment are instant.
    Never raises; on failure the client falls back to the print dialog."""
    try:
        rec = get_report(rid)
        if not rec or not rec["paid"]:
            return
        payload = _refresh_current_period(rec["payload"])
        payload.setdefault("meta", {})["report_id"] = rid
        data = pdfgen.get_or_generate(rid, _full_report_html(payload))
        logger.info("[pdf] pregenerate %s -> %s", rid, "ok" if data else "FAILED")
    except Exception as e:
        logger.error("[pdf] pregenerate task failed for %s: %s", rid, e)

def _render_for(product, payload):
    if product == "milan":
        html = render_milan(payload)
        # v1 fallback path (?v2=0 or a v2 render failure): a Hindi buyer must
        # still get Devanagari — the v1 base is Hinglish and used to ship raw.
        if (payload.get("meta") or {}).get("lang") == "hi":
            try:
                import milan_hi
                html = milan_hi.localize(html)
            except Exception as e:
                logger.error("[milan_hi] v1 localize failed: %s", e)
        return html
    if product == "blueprint":
        if (payload.get("meta") or {}).get("lang") == "hi":
            from blueprint_hi_report import render_blueprint_hi
            return render_blueprint_hi(payload)
        return render_blueprint(payload)
    if product == "vyapar":
        html = render_vyapar(payload)
        # Devanagari business report for the /hi/business-growth funnel: the LLM
        # narrative is already Hindi (narrative.py meta.lang), the localizer
        # converts the static template text. Deterministic; never breaks the page.
        if (payload.get("meta") or {}).get("lang") == "hi":
            try:
                import vyapar_hi
                html = vyapar_hi.localize(html)
            except Exception as e:
                logger.error("[vyapar_hi] localize failed: %s", e)
        return html
    if product == "vidyarthi":
        return render_vidyarthi(payload)
    if product == "iq_test":
        import iq_test_report
        return iq_test_report.render_iq_test(payload)
    if product == "vastu_career":                # English-only for now; refuses segments whose copy is not approved
        import vastu_career_report
        return vastu_career_report.render_vastu_career(payload)
    if product == "relationship_harmony":        # English-only for now; /api/order stays closed (409) until the owner approves the rules and this report
        import relationship_harmony_report
        return relationship_harmony_report.render_relationship_harmony(payload)
    if product == "career_intelligence":
        if (payload.get("meta") or {}).get("lang") == "hi":     # bought on /hi/career-intelligence
            import career_intelligence_hi_report
            return career_intelligence_hi_report.render_career_intelligence_hi(payload)
        return career_intelligence_report.render_career_intelligence(payload)
    if product == "career_intelligence_v2":
        return career_intelligence_report.render_career_intelligence(payload)
    if product == "diwali":                      # English-only (Hindi later)
        import diwali_report
        return diwali_report.render_diwali(payload)
    if product == "annual_report":               # English-only (Hindi twin later); lazy import
        import annual_report
        return annual_report.render_annual(payload)
    if product == "career_growth":
        html = career_growth_report.render_career_growth(payload)
        if (payload.get("meta") or {}).get("lang") == "hi":
            try:
                import career_growth_hi
                html = career_growth_hi.localize(html)
            except Exception as e:
                logger.error("[career_growth_hi] localize failed: %s", e)
        return html
    html = render_report_v2(payload)
    # Devanagari marriage report for the /hi/marriage funnel (deterministic localizer)
    if (payload.get("meta") or {}).get("lang") == "hi":
        try:
            import shaadi_hi
            html = shaadi_hi.localize(html)
        except Exception as e:
            logger.error("[shaadi_hi] localize failed: %s", e)
    return html


def email_report(to_addr, rid, payload):        # (#7) fire-and-forget; never raises
    try:
        html = _render_for(payload.get("product", "marriage"), payload)
        pdf = delivery.html_to_pdf(html)
        link = f"{PUBLIC_BASE_URL}/report/{rid}" if PUBLIC_BASE_URL else ""
        if markets.market_of({"payload": payload}) == markets.US:     # /us/ buyers: English, no Hindi greeting
            name = (_display_name(payload) or "").strip() or "there"
            body = (f"Hi {name},\n\nThank you for your purchase. Your Axtroshastra report is ready:\n{link}\n\n"
                    + ("The PDF is attached." if pdf else "You can download the PDF from that page.")
                    + " Keep this link: it is private to you.\n\n"
                    "Questions? Reply to this email or write to support@axtroshastra.com.\n\nAxtroshastra")
        else:
            body = f"Namaste! Aapki Axtroshastra report ready hai: {link}"
        delivery.send_email(to_addr, "Your Axtroshastra Report", body, pdf)
    except Exception as e:
        logger.error("email_report failed for %s: %s", rid, e)


RZP_KEY = os.getenv("RAZORPAY_KEY_ID", "")
RZP_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "")
RZP_WEBHOOK_SECRET = os.getenv("RAZORPAY_WEBHOOK_SECRET", "")
# International (USD) Razorpay account for the /us/ pages — see markets.py and docs/usd-pages-plan.md.
RZP_INTL_KEY = os.getenv("RAZORPAY_INTL_KEY_ID", "")
RZP_INTL_SECRET = os.getenv("RAZORPAY_INTL_KEY_SECRET", "")
RZP_INTL_WEBHOOK_SECRET = os.getenv("RAZORPAY_INTL_WEBHOOK_SECRET", "")
import markets
import explore_block
import demo_guard
DEMO_MODE = demo_guard.enforce(os.getenv("DEMO_MODE") == "1")   # forced OFF when this looks like production (live key, public URL, Elastic Beanstalk...)
STATS_KEY = os.getenv("STATS_KEY", "")    # gates /api/stats and /api/make_pass admin routes
PRICE_PAISE = 49900                       # ₹499 — server-side only, never trust client
MILAN_PRICE_PAISE = 49900                 # ₹499 (MRP ₹999) — milan landing price (/milan and /match funnels) (owner, 15 Dec 2026)
CAREER_INTEL_PRICE_PAISE = 49900          # ₹499 — Career Intelligence report
CAREER_INTEL_V2_PRICE_PAISE = 49900       # ₹499 — Career Intelligence v2
CAREER_INTEL_V4_PRICE_PAISE = 99900       # ₹999 (full MRP, no discount) — Career Intelligence v4 page, EN + HI (owner, 28 Dec 2026)
_CAREER_INTEL_V4_VARIANTS = ("/en/career-intelligence-v4", "/hi/career-intelligence-v4")
VYAPAR_PRICE_PAISE = 49900                # ₹499 (MRP ₹999) — Business Growth (vyapar), EN + HI (owner, 26 Dec 2026; was ₹199)
_MILAN_VARIANTS = ("/milan", "/match", "/en/compatibility", "/hi/compatibility")
MARRIAGE_V4_PRICE_PAISE = 19900           # ₹199 — marriage-v4 price variant
MARRIAGE_V2_PRICE_PAISE = 49900           # ₹499 (MRP ₹999) — marriage-v2, EN + HI (owner, 15 Dec 2026)
LIFE_BLUEPRINT_PRICE_PAISE = 99900        # ₹999 — Life Blueprint, every page except v2
LIFE_BLUEPRINT_V2_PRICE_PAISE = 49900     # ₹499 (MRP ₹999) — life-blueprint-v2, EN + HI (owner, 30 Dec 2026; was ₹999)
IQ_TEST_PRICE_PAISE = 4900                # ₹49 — IQ Test report
DIWALI_PRICE_PAISE = 29900                # ₹299 — Diwali Wealth & Prosperity Report (by product, never by variant)
ANNUAL_PRICE_PAISE = 49900                # ₹499 — Annual Report (struck from ₹999 on the page only); by product, never by variant
VASTU_CAREER_PRICE_PAISE = 49900          # ₹499 (MRP ₹999) — Vastu Career Report (owner, 26 Dec 2026; was ₹99); by product, never by variant
RELATIONSHIP_HARMONY_PRICE_PAISE = 49900  # ₹499 (MRP ₹999) — Relationship Harmony Vastu Report (owner, 26 Dec 2026; was ₹299, ₹99 at launch); by product, never by variant
# Products whose payments the shared routes verify strictly (captured, in INR, the exact amount of an order WE created for the report).
_PAYMENT_GUARDED_PRICES = {"vastu_career": VASTU_CAREER_PRICE_PAISE, "relationship_harmony": RELATIONSHIP_HARMONY_PRICE_PAISE}
_LIFE_BLUEPRINT_VARIANTS = ("/en/life-blueprint", "/hi/life-blueprint", "/en/life-blueprint-v2", "/hi/life-blueprint-v2",
                             "/jeevan", "/en/jeevan", "/hi/jeevan")


def _is_mulank_report(rec) -> bool:
    """Mulank reports are paid ONLY through the dedicated /api/mulank/* flow (amount, currency,
    captured-status and eligibility are verified there). Every shared path below skips them."""
    return (rec or {}).get("product") == mulank_payment.PRODUCT


def _order_amount_paise(rec: dict) -> int:
    """The price actually charged for a report, by product then funnel variant.
    Single source for both order creation and the server-side purchase-tracking value."""
    payload = rec.get("payload") or {}
    product = rec.get("product") or payload.get("product") or ""
    if product == "iq_test":
        return IQ_TEST_PRICE_PAISE
    if product == "vastu_career":             # explicit: never rely on the PRICE_PAISE fall-through
        return VASTU_CAREER_PRICE_PAISE
    if product == "relationship_harmony":     # explicit: never rely on the PRICE_PAISE fall-through
        return RELATIONSHIP_HARMONY_PRICE_PAISE
    if product == "diwali":
        return DIWALI_PRICE_PAISE
    if product == "annual_report":            # explicit: never rely on the PRICE_PAISE fall-through
        return ANNUAL_PRICE_PAISE
    if product == "career_intelligence_v2":
        return CAREER_INTEL_V2_PRICE_PAISE
    if product == "career_intelligence":
        if ((payload.get("meta") or {}).get("variant") or "") in _CAREER_INTEL_V4_VARIANTS:
            return CAREER_INTEL_V4_PRICE_PAISE
        return CAREER_INTEL_PRICE_PAISE
    if product == "vyapar":
        return VYAPAR_PRICE_PAISE
    variant = (payload.get("meta") or {}).get("variant") or ""
    if variant in _MILAN_VARIANTS:
        return MILAN_PRICE_PAISE
    if variant in ("/en/life-blueprint-v2", "/hi/life-blueprint-v2"):   # before the shared Life Blueprint price below
        return LIFE_BLUEPRINT_V2_PRICE_PAISE
    if variant in _LIFE_BLUEPRINT_VARIANTS:
        return LIFE_BLUEPRINT_PRICE_PAISE
    if variant in ("/en/marriage-v4", "/hi/marriage-v4"):
        return MARRIAGE_V4_PRICE_PAISE
    if variant in ("/en/marriage-v2", "/hi/marriage-v2"):
        return MARRIAGE_V2_PRICE_PAISE
    return PRICE_PAISE


def _order_price(rec: dict) -> tuple[int, str]:
    """(amount in minor units, currency) a report is sold at. A report from a /us/ page is sold in
    USD on the international account (markets.USD_PRICES); everything else is the INR price above.
    Raises 409 for a US report whose product has no USD price: never fall back to INR for it."""
    if markets.market_of(rec) == markets.US:
        product = rec.get("product") or (rec.get("payload") or {}).get("product") or ""
        cents = markets.usd_price(product)
        if cents is None:
            raise HTTPException(409, "not_available")
        return cents, "USD"
    return _order_amount_paise(rec), "INR"


def _tracking_price(rec: dict) -> tuple[float, str]:
    """(value, currency) for ad-platform events, in major units. Never raises."""
    try:
        minor, currency = _order_price(rec)
    except HTTPException:
        return 0.0, "USD"
    return minor / 100, currency


def _valid_admin_key(key: str) -> bool:
    """Constant-time check for the admin key; always False when unset."""
    return bool(STATS_KEY) and hmac.compare_digest(key or "", STATS_KEY)

_rzp = None
def rzp_client():
    global _rzp
    if _rzp is None:
        if not (RZP_KEY and RZP_SECRET):
            raise HTTPException(503, "Payment not configured")
        import razorpay
        _rzp = razorpay.Client(auth=(RZP_KEY, RZP_SECRET))
    return _rzp


_rzp_intl = None
def rzp_intl_client():
    """The international (USD) account's client. 503 until its keys are set."""
    global _rzp_intl
    if _rzp_intl is None:
        if not (RZP_INTL_KEY and RZP_INTL_SECRET):
            raise HTTPException(503, "Payment not configured")
        import razorpay
        _rzp_intl = razorpay.Client(auth=(RZP_INTL_KEY, RZP_INTL_SECRET))
    return _rzp_intl


def _rzp_for(account: str):
    """Client for an account. India keeps calling rzp_client() so its existing callers and stubs are unchanged."""
    return rzp_intl_client() if account == markets.INTL_ACCOUNT else rzp_client()


def _rzp_key_secret(account: str) -> tuple[str, str]:
    return (RZP_INTL_KEY, RZP_INTL_SECRET) if account == markets.INTL_ACCOUNT else (RZP_KEY, RZP_SECRET)

# ----------------------------------------------------------------- storage
DB_PATH = os.getenv("DB_PATH", os.path.join(BASE, "data", "reports.db"))
os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
_lock = threading.Lock()
_demo_reports: dict = {}

def db():
    conn = dbcompat.connect()
    conn.execute("""CREATE TABLE IF NOT EXISTS reports(
        id TEXT PRIMARY KEY, payload TEXT NOT NULL, paid INTEGER DEFAULT 0,
        order_id TEXT, payment_id TEXT, phone TEXT, created_at TEXT)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS passes(
        token TEXT PRIMARY KEY, used INTEGER DEFAULT 0, created_at TEXT)""")
    return conn


def _demo_save(rid, report, phone=None):
    """DEMO_MODE fallback: stash the report in-memory when MySQL is unavailable."""
    _demo_reports[rid] = {"payload": report, "paid": 0, "order_id": None,
                          "phone": phone, "user_phone": phone,
                          "product": report.get("product", "")}


def get_report(rid):
    # v2 (Piece 5): read the report from the v2 tables, reshaped by reports_v2 into
    # the SAME bundle this function always returned {payload,paid,order_id,phone,
    # user_phone}, so its ~12 callers are unchanged.
    if DEMO_MODE and rid in _demo_reports:
        return _demo_reports[rid]
    try:
        conn = db_v2.get_conn()
        try:
            return reports_v2.read_report(conn, rid)
        finally:
            conn.close()
    except Exception:
        if DEMO_MODE:
            return _demo_reports.get(rid)
        raise

def save_narrative(rid, narr: dict):
    """Merge the LLM-written prose into the stored report_data so the renderer can
    read it (report_data['narrative']). Re-reads the row under the lock so we don't
    clobber a concurrent update, and is a no-op for empty output. v2: report_data
    JSON (there is no `payload` column) — mirrors reports_v2.store_attribution."""
    if not narr:
        return
    with _lock:
        conn = db_v2.get_conn()
        try:
            rec = db_v2.get_report(conn, rid)
            if not rec:
                return
            data = rec.get("report_data") or {}
            data["narrative"] = narr
            with conn.cursor() as c:
                c.execute("UPDATE reports SET report_data=%s WHERE id=%s",
                          (json.dumps(data), rid))
            conn.commit()
        finally:
            conn.close()

def _generate_narrative_task(rid):
    """Background: turn the computed report into creative prose and cache it on the
    payload. Env-gated inside narrative.generate_narrative (no-op when disabled);
    never raises, so it can't affect payment/delivery."""
    try:
        rec = get_report(rid)
        if rec:
            narr = narrative.generate_narrative(rec["payload"])   # annual_report returns {} (no LLM)
            if (rec["payload"] or {}).get("product") == "diwali":
                # Diwali's progress screen polls /api/report/{rid} until report.narrative
                # exists. With AI off/failed the bank text IS the final text, so mark the
                # text step done either way (the renderer never reads "_ready").
                narr = {**narr, "_ready": "1"}
                failed = (narrative.last_generation or {}).get("fallback_groups")
                if failed:   # bank text shipped for these groups — keep it visible (O-10 4)
                    narr["_fallback"] = ",".join(failed)
            elif (rec["payload"] or {}).get("product") == "annual_report":
                # annual: AI prose off, deterministic text is complete; add _generate_annual in narrative.py when wanted.
                # No LLM call: just mark the text step done so the progress page (polls report.narrative) moves on.
                narr = {"_ready": "1"}
            save_narrative(rid, narr)
            if narrative.last_generation:
                try:
                    from dashboard.store import llm_log_add
                    llm_log_add(db, rid, narrative.last_generation)
                except Exception:
                    pass
    except Exception as e:
        logger.error("[narrative] task failed for %s: %s", rid, e)

# ----------------------------------------------------------------- geocode
# geocoding lives in geocoding.py: cache -> CITIES_IN -> external -> Delhi fallback (#1)
# v2 (Piece 5 / 5c): the v1 module-load table creation is gone — every table is
# provisioned by db/schema_v2.sql. (payments.ensure_tables still exists for the
# legacy test suite; it just isn't called on boot any more.)

# ----------------------------------------------------------------- models
# Whole HTML tags/comments only ("<b>x</b>" -> "x"); a word in brackets like "<Maa>" is not a
# tag, so only its brackets go ("From Maa with love"). "<3" keeps its "3".
_GIFT_TAG = re.compile(r"<!--.*?-->|<[!/?]?[A-Za-z][^<>]*>", re.S)   # any tag-shaped run; "a < b", "<3" survive
_GIFT_JUNK = re.compile(r"[\x00-\x08\x0b-\x1f\x7f<>]")   # keeps \n; controls/stray brackets out


class KundliIn(BaseModel):
    name: str
    dob: str
    tob: str | None = None
    time_quality: str = "T0"
    time_band: str | None = None
    place: str
    lat: float | None = None
    lon: float | None = None
    tz: str | None = None
    gender: str | None = None
    variant: str | None = None
    email: str | None = None
    phone: str | None = None           # main-form funnels (marriage-v2/v3, business-growth) send it
                                       # here so the account/lead is created at submit (popup funnels
                                       # omit it and attach the user later at /api/order)
    captcha_token: str | None = None
    product: str = "marriage"          # marriage | blueprint | vidyarthi | vyapar | career_growth | career_intelligence | career_intelligence_v2
    stage: str | None = None           # vidyarthi only: 10th | 12th | college | postgrad
    field: str | None = None           # vidyarthi only: set when stage is college/postgrad
    employment_situation: str | None = None  # career_growth only: personalization, never affects scoring
    experience: str | None = None            # career_growth only: personalization, never affects scoring
    consent_ts: str | None = None            # ISO timestamp when Terms/Privacy was accepted
    consent_v: str | None = None             # policy version tag (e.g. "2026-09")
    work_type: str | None = None             # diwali only: job | business | student | home
    steering: str | None = None              # diwali only: area picked first, or None = skipped
    gift_mode: str | None = None             # diwali only: self | gift
    giver_name: str | None = None            # diwali gift only: printed on the gift page
    gift_message: str | None = None          # diwali gift only: printed on the gift page;
                                             # never sent to the AI or to ad tracking

    @field_validator("giver_name", "gift_message")
    @classmethod
    def _gift_text(cls, v, info):
        """Plain text only: drop whole tags, control characters and stray angle
        brackets, then enforce the same limits the form enforces (40 / 200)."""
        if v is None:
            return None
        v = _GIFT_JUNK.sub("", _GIFT_TAG.sub("", v).replace("\t", " ")).strip()
        limit = 40 if info.field_name == "giver_name" else 200
        if len(v) > limit:
            raise ValueError(f"{info.field_name} must be at most {limit} characters")
        return v

    @field_validator("time_quality")
    @classmethod
    def _tq(cls, v):
        if v not in ("T0", "T1", "T2", "T3"): raise ValueError("bad time_quality")
        return v

BAND_MID = {"subah": "07:00", "din": "13:00", "shaam": "19:00", "raat": "01:00"}

# ----------------------------------------------------------------- routes
PAGES_DIR = os.path.join(BASE, "pages")

# ----------------------------------------------------------------- site nav
# A self-contained hamburger menu injected into every served HTML page. Classes
# are `axs-nav-` prefixed and all styles are scoped/inline so it cannot clash with
# any page's own CSS. Injected right after <body> by _inject_nav().
NAV_LINKS = [
    ("Home", "/"),
    ("Celebrity Kundlis", "/en/celebrity-horoscope"),
    ("Login / My Account", "/account"),
    ("About Us", "/about"),
    ("Privacy Policy", "/privacy"),
    ("Terms of Use", "/terms"),
    ("Blogs", "/blog"),
]
# Devanagari nav for /hi/* pages. Only "Home" changes destination (-> /hi, the
# Hindi homepage) so navigation stays in-language; the support pages are
# English-only for now, so their links still point at the English versions.
NAV_LINKS_HI = [
    ("होम", "/hi"),
    ("सेलिब्रिटी कुंडली", "/en/celebrity-horoscope"),
    ("लॉगिन / मेरा अकाउंट", "/account"),
    ("हमारे बारे में", "/about"),
    ("प्राइवेसी पॉलिसी", "/privacy"),
    ("नियम व शर्तें", "/terms"),
    ("ब्लॉग", "/blog"),
]

def _nav_html(lang: str = "en") -> str:
    links = NAV_LINKS_HI if lang == "hi" else NAV_LINKS
    if lang != "hi" and os.getenv("NAV_NUMEROLOGY", "") == "1":      # owner-approved nav entry; off unless the owner sets it
        links = links[:2] + [("Numerology Report", "/en/numerology")] + links[2:]
    menu = "मेन्यू" if lang == "hi" else "Menu"
    items = "".join(
        f'<a href="{href}" class="axs-nav-item">{label}</a>' for label, href in links
    )
    return (
        '<div id="axs-nav">'
        '<button class="axs-nav-btn" aria-label="Menu" '
        'onclick="document.getElementById(\'axs-nav\').classList.toggle(\'open\')">'
        '<span></span><span></span><span></span></button>'
        '<div class="axs-nav-backdrop" '
        'onclick="document.getElementById(\'axs-nav\').classList.remove(\'open\')"></div>'
        '<nav class="axs-nav-panel">'
        f'<div class="axs-nav-head">{menu}</div>'
        + items +
        '</nav></div>'
        '<style>'
        '#axs-nav .axs-nav-btn{position:fixed;top:14px;right:14px;z-index:9998;'
        'width:44px;height:44px;border:0;border-radius:11px;background:rgba(21,28,57,.92);'
        'display:flex;flex-direction:column;justify-content:center;align-items:center;'
        'gap:4px;cursor:pointer;box-shadow:0 2px 8px rgba(0,0,0,.18)}'
        '#axs-nav .axs-nav-btn span{width:20px;height:2px;background:#E4B04A;border-radius:2px}'
        '#axs-nav .axs-nav-backdrop{position:fixed;inset:0;z-index:9998;background:rgba(10,12,24,.5);'
        'opacity:0;pointer-events:none;transition:opacity .2s}'
        '#axs-nav.open .axs-nav-backdrop{opacity:1;pointer-events:auto}'
        '#axs-nav .axs-nav-panel{position:fixed;top:0;right:0;z-index:9999;height:100%;width:270px;'
        'max-width:82vw;background:#151C39;color:#F3EFE4;transform:translateX(100%);'
        'transition:transform .22s ease;box-shadow:-8px 0 24px rgba(0,0,0,.25);'
        'padding:22px 0;font-family:-apple-system,BlinkMacSystemFont,\'Segoe UI\',Roboto,sans-serif}'
        '#axs-nav.open .axs-nav-panel{transform:translateX(0)}'
        '#axs-nav .axs-nav-head{font-size:12px;letter-spacing:.16em;text-transform:uppercase;'
        'color:#E4B04A;font-weight:700;padding:6px 24px 14px}'
        '#axs-nav .axs-nav-item{display:block;padding:14px 24px;color:#F3EFE4;text-decoration:none;'
        'font-size:15.5px;border-top:1px solid rgba(255,255,255,.07)}'
        '#axs-nav .axs-nav-item:active{background:rgba(255,255,255,.06)}'
        '@media print{#axs-nav{display:none}}'
        '</style>'
    )

def _inject_nav(html: str, lang: str = "en") -> str:
    """Insert the hamburger nav right after the opening <body> tag. If for some
    reason there's no <body>, return the html unchanged (never break a page)."""
    import re
    nav = _nav_html(lang)
    new_html, n = re.subn(r"(<body[^>]*>)", lambda m: m.group(1) + nav,
                          html, count=1, flags=re.IGNORECASE)
    return new_html if n else html


def _inject_footer_link(html: str, lang: str = "en") -> str:
    """Add "Celebrity Kundlis" to the footer link row of every served page.

    Done server-side rather than by editing 50 footers by hand: every page's
    footer carries an `<a href="/blog">` in the same About/Privacy/Terms/Blog
    row, so we anchor to that and insert directly after it, inheriting whatever
    inline style that row already uses (the styles differ per page). Idempotent
    - a page that already links the index is left alone, so this can never
    double-insert. The guard must match `href="/en/celebrity-horoscope"`
    EXACTLY: a bare substring test for "/en/celebrity-horoscope" also matches every
    /en/celebrity-horoscope/<slug>-kundli link, so it skipped all 9 celebrity
    pages - which is why they shipped without the footer link the first time. Never raises: a footer we can't parse just goes
    unchanged rather than breaking the page."""
    try:
        if not html:
            return html
        import re
        # Skip if the page already points at the index - either via a real link,
        # or via its own canonical (which is how the index page itself opts out,
        # so it never grows a footer link pointing at itself).
        if re.search(r'href="(?:https?://[^"]*)?/en/celebrity-horoscope"', html):
            return html
        label = "सेलिब्रिटी कुंडली" if lang == "hi" else "Celebrity Kundlis"
        # Reuse the /blog anchor's own style attribute so the new link matches
        # the row it joins, whatever palette that particular page uses.
        m = re.search(r'<a\s+href="/blog"([^>]*)>.*?</a>', html, re.IGNORECASE | re.DOTALL)
        if m:
            return html[:m.end()] + f' \u00b7 <a href="/en/celebrity-horoscope"{m.group(1)}>{label}</a>' + html[m.end():]

        # Shape 2: celebrity kundli pages have NO <footer> element at all - they end
        # with a `<p class="foot">` attribution paragraph. Insert a link row above it,
        # styled with the page's own CSS vars so it themes in both skins.
        m = re.search(r'<p class="foot"', html, re.IGNORECASE)
        if m:
            row = ('<p style="text-align:center;margin:0 0 18px;font-size:14px">'
                   f'<a href="/en/celebrity-horoscope" style="color:var(--acc);font-weight:700;'
                   f'text-decoration:none">\u2190 All {label}</a></p>')
            return html[:m.start()] + row + html[m.start():]
        return html
    except Exception as e:
        logger.error("[footer] celebrity link injection failed: %s", e)
        return html


# Single source for the GA4 + Meta Pixel + Microsoft Clarity <head> block. The
# static marketing pages under pages/*.html embed this exact snippet by hand;
# the pages we build/serve in Python (the report page, /account, /login) never
# had it, so those were invisible to all three trackers. _inject_tracking below
# adds it to those — idempotently, so a page that already carries it is skipped
# and never double-fires. Keep the three IDs in sync with the pages/*.html copy.
_TRACKING_HEAD = """
<!-- Analytics (injected server-side for pages without the hardcoded block) -->
<script async src="https://www.googletagmanager.com/gtag/js?id=G-NKRQM1HJ97"></script>
<script>
window.dataLayer = window.dataLayer || [];
function gtag(){dataLayer.push(arguments);}
gtag('js', new Date());
gtag('config', 'G-NKRQM1HJ97');
gtag('config', 'AW-18380046629');
</script>
<script>
!function(f,b,e,v,n,t,s){if(f.fbq)return;n=f.fbq=function(){n.callMethod?
n.callMethod.apply(n,arguments):n.queue.push(arguments)};if(!f._fbq)f._fbq=n;
n.push=n;n.loaded=!0;n.version='2.0';n.queue=[];t=b.createElement(e);t.async=!0;
t.src=v;s=b.getElementsByTagName(e)[0];s.parentNode.insertBefore(t,s)}(window,
document,'script','https://connect.facebook.net/en_US/fbevents.js');
fbq('init', '1133766182500475');
fbq('track', 'PageView');
</script>
<script type="text/javascript">
(function(c,l,a,r,i,t,y){
    c[a]=c[a]||function(){(c[a].q=c[a].q||[]).push(arguments)};
    t=l.createElement(r);t.async=1;t.src="https://www.clarity.ms/tag/"+i;
    y=l.getElementsByTagName(r)[0];y.parentNode.insertBefore(t,y);
})(window, document, "clarity", "script", "xkbm56cwzh");
</script>
"""



# ---------------------------------------------------------------- LinkedIn ---
# The Insight Tag + the funnel conversions fired off it. Kept separate from
# _TRACKING_HEAD above because it must be injected AFTER the Meta block: the
# funnel bridge below wraps window.fbq, so fbq has to already exist when it runs.
#
# Conversion ids come from Campaign Manager (Analyze -> Conversion tracking) via
# env, and each one is independently dormant: an unset id simply never fires, so
# shipping this with nothing configured is a no-op. Partner id defaults to the
# live account; set LINKEDIN_PARTNER_ID="" to disable LinkedIn entirely.
LINKEDIN_PARTNER_ID = os.getenv("LINKEDIN_PARTNER_ID", "10777105").strip()
# Maps the Meta Pixel event the funnel pages ALREADY fire -> LinkedIn conversion.
_LINKEDIN_CONV = {k: v for k, v in {
    "Lead": os.getenv("LINKEDIN_CONV_LEAD", "").strip(),                  # form filled
    "InitiateCheckout": os.getenv("LINKEDIN_CONV_CHECKOUT", "").strip(),  # checkout opened
    "Purchase": os.getenv("LINKEDIN_CONV_PURCHASE", "").strip(),          # paid
}.items() if v}
# Fired on page load, but ONLY on a funnel landing page - see _is_funnel_page.
_LINKEDIN_CONV_LANDING = os.getenv("LINKEDIN_CONV_LANDING", "").strip()

# A page is a "landing" page if it can actually produce the next funnel step,
# i.e. it fires the Meta Lead event. Detected from the page's own markup rather
# than a hand-maintained path list, for the same reason the bridge below reads
# fbq instead of editing 17 files: a new funnel page is covered automatically,
# and a content page can never drift into counting as an ad landing.
_FUNNEL_PAGE_MARKER = "fbq('track','Lead'"


def _is_funnel_page(html: str) -> bool:
    """True for the 17 product landing pages, False for the report page,
    /account, /login, the blog, the celebrity pages and the legal pages.

    WHY THIS EXISTS: the Landing conversion originally fired on every page the
    app served, so a single buyer counted twice - once on the real landing page
    and again when the post-payment redirect loaded /report/<id>. That inflated
    the top of the funnel and made Landing -> Form Filled read far worse than it
    was. Landing now fires only where a Lead is possible, which is exactly the
    set of pages the ads point at."""
    return _FUNNEL_PAGE_MARKER in (html or "")


def _linkedin_head(is_funnel_page: bool = False) -> str:
    """The Insight Tag base code plus a bridge that mirrors the funnel to it.

    HOW THE FUNNEL IS WIRED (and why there is no per-page markup)
        Every funnel page already fires the Meta Pixel at exactly the four points
        we care about - PageView / Lead / InitiateCheckout / Purchase - so rather
        than hand-editing the same three lines into 17 landing pages (and every
        future one), this wraps window.fbq once and re-emits the matching
        LinkedIn conversion. Pages need no changes at all.

        THE TRADE-OFF: LinkedIn conversions now ride on the Meta Pixel calls. If
        the Pixel is ever removed from a page, that page silently stops
        reporting to LinkedIn too. If Meta is ever dropped site-wide, replace
        this bridge with explicit lintrk() calls at the same four points.

        Note fbq's stub is defined synchronously by the Meta snippet, so the
        bridge still works when connect.facebook.net itself is blocked - the
        calls queue on the stub and we read them on the way past.

    DEDUPLICATION
        Meta's Lead/Purchase fires already carry {eventID: REPORT_ID}. We reuse
        that same id as LinkedIn's event_id, which is what lets LinkedIn discard
        the server-side Conversions API copy of a sale it already saw in the
        browser (see tracking.py).
    """
    if not LINKEDIN_PARTNER_ID:
        return ""
    # The base tag still loads on EVERY page - retargeting audiences, click
    # attribution and the li_fat_id capture all depend on site-wide coverage.
    # Only the Landing *conversion* is scoped.
    landing = _LINKEDIN_CONV_LANDING if is_funnel_page else ""
    return """
<!--AXLI-START-->
<!-- LinkedIn Insight Tag + funnel bridge (injected server-side; ids from env) -->
<script type="text/javascript">
_linkedin_partner_id = "%(pid)s";
window._linkedin_data_partner_ids = window._linkedin_data_partner_ids || [];
window._linkedin_data_partner_ids.push(_linkedin_partner_id);
</script>
<script type="text/javascript">
(function(l) {
if (!l){window.lintrk = function(a,b){window.lintrk.q.push([a,b])};
window.lintrk.q=[]}
var s = document.getElementsByTagName("script")[0];
var b = document.createElement("script");
b.type = "text/javascript";b.async = true;
b.src = "https://snap.licdn.com/li.lms-analytics/insight.min.js";
s.parentNode.insertBefore(b, s);})(window.lintrk);
</script>
<noscript>
<img height="1" width="1" style="display:none;" alt="" src="https://px.ads.linkedin.com/collect/?pid=%(pid)s&fmt=gif" />
</noscript>
<script type="text/javascript">
(function(){
  var CONV = %(conv)s;          /* Meta event name -> LinkedIn conversion id */
  var LANDING = %(landing)s;    /* fired on page load, "" when unconfigured */
  function fire(id, eventId){
    if(!id || !window.lintrk) return;
    var p = {conversion_id: Number(id)};
    if(eventId) p.event_id = String(eventId);
    try{ window.lintrk('track', p); }catch(e){}
  }
  if(LANDING) fire(LANDING, null);
  function bridge(){
    var orig = window.fbq;
    if(typeof orig !== 'function' || orig.__axLi) return;
    var wrapped = function(){
      try{
        if(arguments[0] === 'track'){
          var id = CONV[arguments[1]];
          /* 4th arg is Meta's {eventID: rid} on Lead/InitiateCheckout/Purchase. */
          if(id) fire(id, arguments[3] && arguments[3].eventID);
        }
      }catch(e){}
      return orig.apply(this, arguments);
    };
    for(var k in orig){ try{ wrapped[k] = orig[k]; }catch(e){} }
    wrapped.__axLi = 1;
    window.fbq = wrapped;
  }
  bridge();
  /* Re-run in case fbevents.js loads late and hands back a fresh fbq. Guarded
     by __axLi above, so re-running is harmless. */
  document.addEventListener('DOMContentLoaded', bridge);
  window.addEventListener('load', bridge);
  /* li_fat_id is LinkedIn's click id, appended to the landing URL when enhanced
     conversion tracking is on. Park it in a first-party cookie so /api/order
     can read it server-side - it is the ONLY identifier that can attribute a
     phone-only buyer, since LinkedIn accepts no hashed phone. */
  try{
    var m = location.search.match(/[?&]li_fat_id=([^&#]+)/);
    if(m && m[1]) document.cookie = 'ax_li_fat=' + m[1] +
      ';path=/;max-age=7776000;SameSite=Lax' +
      (location.protocol === 'https:' ? ';Secure' : '');
  }catch(e){}
})();
</script>
<!--AXLI-END-->
""" % {"pid": LINKEDIN_PARTNER_ID,
       "conv": json.dumps(_LINKEDIN_CONV),
       "landing": json.dumps(landing)}


def _inject_linkedin(html: str) -> str:
    """Add the Insight Tag before </head>. Idempotent on the insight.min.js src,
    so a page that ever hardcodes the tag is left alone. Never raises."""
    try:
        if not html or "snap.licdn.com" in html or not LINKEDIN_PARTNER_ID:
            return html
        block = _linkedin_head(_is_funnel_page(html))
        if not block:
            return html
        import re
        new_html, n = re.subn(r"(</head>)", lambda m: block + m.group(1),
                              html, count=1, flags=re.IGNORECASE)
        if n:
            return new_html
        new_html, n = re.subn(r"(<body[^>]*>)", lambda m: m.group(1) + block,
                              html, count=1, flags=re.IGNORECASE)
        return new_html if n else html
    except Exception as e:
        logger.error("[linkedin] injection failed: %s", e)
        return html


def _inject_ga_meta_clarity(html: str) -> str:
    """Add GA4 + Meta Pixel + Clarity to a page's <head> when it isn't already
    there. Idempotent: skips any page already loading the Clarity tag, so the
    hardcoded pages/*.html copies are left untouched (no double page_view /
    PageView). Inserts before </head>; if a page somehow has no </head>, falls
    back to just after <body> so tracking still loads. Never raises."""
    try:
        if not html or "clarity.ms/tag" in html:
            return html
        import re
        new_html, n = re.subn(r"(</head>)", lambda m: _TRACKING_HEAD + m.group(1),
                              html, count=1, flags=re.IGNORECASE)
        if n:
            return new_html
        new_html, n = re.subn(r"(<body[^>]*>)", lambda m: m.group(1) + _TRACKING_HEAD,
                              html, count=1, flags=re.IGNORECASE)
        return new_html if n else html
    except Exception as e:
        logger.error("[tracking] injection failed: %s", e)
        return html


# First-party beacon: POSTs page_view + the funnel milestones to /api/event, so
# our own analytics (events_v2) no longer depends on GA4 being reachable. Wraps
# window.gtag once (like the LinkedIn bridge wraps fbq) to mirror the four funnel
# gtag('event', ...) calls the pages already fire, then always defers to the
# original gtag. Fully try/catch-wrapped so it can NEVER break gtag/fbq/the page.
_BEACON_SCRIPT = """
<!-- First-party analytics beacon (injected server-side) -->
<script>/* ax_beacon */
(function(){
  try{
    function send(name, extra){
      try{
        var body = {event:name, page_url: location.pathname + location.search};
        if(extra){ for(var k in extra){ if(extra[k]!==undefined && extra[k]!==null) body[k]=extra[k]; } }
        var json = JSON.stringify(body);
        if(navigator.sendBeacon){
          navigator.sendBeacon('/api/event', new Blob([json], {type:'application/json'}));
        }else{
          fetch('/api/event', {method:'POST', headers:{'Content-Type':'application/json'},
            body:json, keepalive:true, credentials:'same-origin'});
        }
      }catch(e){}
    }
    send('page_view');
    // page-specific engagement (scroll depth, button clicks): axEvent('button_click', 'label')
    window.axEvent = function(name, label){ send(name, {label:label}); };
    var MAP = {form_start:1, generate_lead:1, begin_checkout:1, purchase:1};
    var orig = window.gtag;
    window.gtag = function(){
      try{
        if(arguments[0]==='event' && MAP[arguments[1]]){
          var p = arguments[2] || {};
          var extra = {};
          if(p.value!==undefined && p.value!==null) extra.value_paise = Math.round(p.value*100);
          if(p.currency) extra.currency = p.currency;
          if(p.transaction_id) extra.report_id = p.transaction_id;
          send(arguments[1], extra);
        }
      }catch(e){}
      if(typeof orig==='function') return orig.apply(this, arguments);
    };
  }catch(e){}
})();
</script>
"""


def _inject_beacon(html: str) -> str:
    """Add the first-party beacon before </head>. Own idempotency guard (the
    'ax_beacon' marker) SEPARATE from the clarity guard, because the hardcoded
    funnel pages already carry clarity and would otherwise never get the beacon.
    Never raises."""
    try:
        if not html or "ax_beacon" in html:
            return html
        import re
        new_html, n = re.subn(r"(</head>)", lambda m: _BEACON_SCRIPT + m.group(1),
                              html, count=1, flags=re.IGNORECASE)
        if n:
            return new_html
        new_html, n = re.subn(r"(<body[^>]*>)", lambda m: m.group(1) + _BEACON_SCRIPT,
                              html, count=1, flags=re.IGNORECASE)
        return new_html if n else html
    except Exception as e:
        logger.error("[beacon] injection failed: %s", e)
        return html


def _inject_oaiq(html: str) -> str:
    """Add the OpenAI Ads (OAIQ) pixel to a page's <head>. Idempotent: skips any
    page already loading the OAIQ SDK. Set OAIQ_PIXEL_ID="" to disable."""
    if not OAIQ_PIXEL_ID:
        return html
    try:
        if not html or "oaiq.min.js" in html:
            return html
        snippet = ('<script>!function(w,d,s,u){if(w.oaiq)return;var q=function()'
                   '{q.q.push(arguments)};q.q=[];w.oaiq=q;var j=d.createElement(s);'
                   'j.async=1;j.src=u;var f=d.getElementsByTagName(s)[0];'
                   'f.parentNode.insertBefore(j,f)}(window,document,"script",'
                   '"https://bzrcdn.openai.com/sdk/oaiq.min.js");'
                   'oaiq("init",{pixelId:"' + OAIQ_PIXEL_ID + '"});</script>\n')
        import re
        new_html, n = re.subn(r"(</head>)", lambda m: snippet + m.group(1),
                              html, count=1, flags=re.IGNORECASE)
        if n:
            return new_html
        new_html, n = re.subn(r"(<body[^>]*>)", lambda m: m.group(1) + snippet,
                              html, count=1, flags=re.IGNORECASE)
        return new_html if n else html
    except Exception as e:
        logger.error("[oaiq] injection failed: %s", e)
        return html


def _inject_x_pixel(html: str) -> str:
    """Add the X (Twitter) pixel + funnel bridge + twclid capture. Idempotent:
    skips any page already loading the X UWT SDK. Set X_PIXEL_ID="" to disable.

    The funnel bridge wraps window.gtag (like the Google Ads bridge and the
    beacon), because gtag is the call that carries value/currency on every page:
    form_start / generate_lead / begin_checkout / purchase fire the matching X
    event with zero per-page edits. Lead sends a flat Rs.1 (a lead is free; same
    as the Google Ads lead conversion). It wraps once (closure flag, not a flag
    on the function) because the beacon re-wraps gtag after it without copying
    flags. Purchase also fires server-side via tracking._x_purchase;
    conversion_id = report id dedups the browser + server fires."""
    if not X_PIXEL_ID:
        return html
    try:
        if not html or "ads-twitter.com/uwt.js" in html:
            return html
        x_conv = json.dumps({
            "form_start": "tw-%s-rix15" % X_PIXEL_ID,
            "generate_lead": "tw-%s-rix0i" % X_PIXEL_ID,
            "begin_checkout": "tw-%s-rix0n" % X_PIXEL_ID,
            "purchase": "tw-%s-rix10" % X_PIXEL_ID,
        })
        snippet = (
            '<!-- X conversion tracking (injected server-side) -->\n'
            '<script>\n'
            '!function(e,t,n,s,u,a){e.twq||(s=e.twq=function(){s.exe?s.exe.apply(s,arguments):s.queue.push(arguments);\n'
            '},s.version=\'1.1\',s.queue=[],u=t.createElement(n),u.async=!0,u.src=\'https://static.ads-twitter.com/uwt.js\',\n'
            'a=t.getElementsByTagName(n)[0],a.parentNode.insertBefore(u,a))}(window,document,\'script\');\n'
            'twq(\'config\',\'' + X_PIXEL_ID + '\');\n'
            '(function(){\n'
            '  var XEV = ' + x_conv + ';\n'
            '  var done = 0;\n'
            '  function bridge(){\n'
            '    var orig = window.gtag;\n'
            '    if(done || typeof orig !== \'function\') return;\n'
            '    done = 1;\n'
            '    window.gtag = function(){\n'
            '      try{\n'
            '        var id = arguments[0] === \'event\' && XEV[arguments[1]];\n'
            '        if(typeof id === \'string\' && window.twq){\n'
            '          var a = arguments[2] || {}, p = {};\n'
            '          if(arguments[1] === \'generate_lead\'){ p.value = 1; p.currency = \'INR\'; }\n'
            '          else if(a.value != null){ p.value = a.value; p.currency = a.currency || \'INR\'; }\n'
            '          if(a.transaction_id) p.conversion_id = String(a.transaction_id);\n'
            '          twq(\'event\', id, p);\n'
            '        }\n'
            '      }catch(e){}\n'
            '      return orig.apply(this, arguments);\n'
            '    };\n'
            '  }\n'
            '  bridge();\n'
            '  document.addEventListener(\'DOMContentLoaded\', bridge);\n'
            '  window.addEventListener(\'load\', bridge);\n'
            '  try{\n'
            '    var m = location.search.match(/[?&]twclid=([^&#]+)/);\n'
            '    if(m && m[1]) document.cookie = \'ax_twclid=\' + m[1] +\n'
            '      \';path=/;max-age=7776000;SameSite=Lax\' +\n'
            '      (location.protocol === \'https:\' ? \';Secure\' : \'\');\n'
            '  }catch(e){}\n'
            '})();\n'
            '</script>\n'
        )
        import re
        new_html, n = re.subn(r"(</head>)", lambda m: snippet + m.group(1),
                              html, count=1, flags=re.IGNORECASE)
        if n:
            return new_html
        new_html, n = re.subn(r"(<body[^>]*>)", lambda m: m.group(1) + snippet,
                              html, count=1, flags=re.IGNORECASE)
        return new_html if n else html
    except Exception as e:
        logger.error("[x-pixel] injection failed: %s", e)
        return html


def _inject_gads_conversion(html: str) -> str:
    """Wrap window.gtag so purchase, generate_lead and begin_checkout events
    also fire Google Ads conversions. Dormant when GADS_CONVERSION_SEND_TO is empty."""
    if not GADS_CONVERSION_SEND_TO or "/__axGa" in html:
        return html
    import re
    snippet = (
        '<!-- Google Ads conversion bridge (injected server-side) -->\n'
        '<script>\n'
        '(function(){\n'
        '  var ST="' + GADS_CONVERSION_SEND_TO + '";\n'
        '  var LT="' + GADS_LEAD_SEND_TO + '";\n'
        '  var CT="' + GADS_CHECKOUT_SEND_TO + '";\n'
        '  function bridge(){\n'
        '    var orig=window.gtag;\n'
        '    if(typeof orig!=="function"||orig.__axGa) return;\n'
        '    var w=function(){\n'
        '      try{\n'
        '        if(arguments[0]==="event"&&arguments[2]){\n'
        '          if(arguments[1]==="purchase"){\n'
        '            orig("event","conversion",{send_to:ST,\n'
        '              value:arguments[2].value,currency:arguments[2].currency||"INR",\n'
        '              transaction_id:arguments[2].transaction_id||""});\n'
        '          }else if(arguments[1]==="generate_lead"){\n'
        '            orig("event","conversion",{send_to:LT,\n'
        '              value:1.0,currency:"INR"});\n'
        '          }else if(arguments[1]==="begin_checkout"){\n'
        '            orig("event","conversion",{send_to:CT,\n'
        '              value:arguments[2].value,currency:arguments[2].currency||"INR"});\n'
        '          }\n'
        '        }\n'
        '      }catch(e){}\n'
        '      return orig.apply(this,arguments);\n'
        '    };\n'
        '    w.__axGa=1;\n'
        '    window.gtag=w;\n'
        '  }\n'
        '  bridge();\n'
        '  document.addEventListener("DOMContentLoaded",bridge);\n'
        '})();\n'
        '</script>\n'
    )
    try:
        new_html, n = re.subn(r"(</head>)", snippet + r"\1",
                              html, count=1, flags=re.IGNORECASE)
        return new_html if n else html
    except Exception as e:
        logger.error("[gads] injection failed: %s", e)
        return html


TABOOLA_PIXEL_ID = os.getenv("TABOOLA_PIXEL_ID", "2122201").strip()


def _inject_taboola(html: str) -> str:
    """Add the Taboola pixel to a page's <head>. Idempotent: skips any page
    already loading the Taboola TFA script. Set TABOOLA_PIXEL_ID="" to disable."""
    if not TABOOLA_PIXEL_ID:
        return html
    try:
        if not html or "tb_tfa_script" in html:
            return html
        snippet = (
            '<!-- Taboola Pixel Code -->\n'
            '<script type="text/javascript">\n'
            '  window._tfa = window._tfa || [];\n'
            '  window._tfa.push({notify: \'event\', name: \'page_view\', id: '
            + TABOOLA_PIXEL_ID + '});\n'
            '  !function (t, f, a, x) {\n'
            '    if (!document.getElementById(x)) {\n'
            '      t.async = 1;t.src = a;t.id=x;f.parentNode.insertBefore(t, f);\n'
            '    }\n'
            '  }(document.createElement(\'script\'),\n'
            '  document.getElementsByTagName(\'script\')[0],\n'
            '  \'//cdn.taboola.com/libtrc/unip/' + TABOOLA_PIXEL_ID + '/tfa.js\',\n'
            '  \'tb_tfa_script\');\n'
            '</script>\n'
            '<!-- End of Taboola Pixel Code -->\n'
        )
        import re
        new_html, n = re.subn(r"(</head>)", lambda m: snippet + m.group(1),
                              html, count=1, flags=re.IGNORECASE)
        if n:
            return new_html
        new_html, n = re.subn(r"(<body[^>]*>)", lambda m: m.group(1) + snippet,
                              html, count=1, flags=re.IGNORECASE)
        return new_html if n else html
    except Exception as e:
        logger.error("[taboola] injection failed: %s", e)
        return html


def _inject_tracking(html: str) -> str:
    """All analytics for a served page: GA4 + Meta + Clarity, then Google Ads
    conversion bridge, then OAIQ, then X pixel, then LinkedIn, then our
    first-party beacon, then Taboola, then tawk.to live chat.

    Order matters — the Google Ads bridge wraps gtag (must exist first); LinkedIn
    goes in after the Meta block so its funnel bridge is parsed after window.fbq
    exists; X wraps gtag too, so it also needs gtag defined first; the
    beacon goes in LAST of the wrapping scripts so it wraps the gtag defined by
    _inject_ga_meta_clarity (or hardcoded in the page). Taboola is standalone
    (no wrapping) so it goes after the beacon. tawk.to is a body-end widget,
    independent of the analytics chain."""
    return _inject_taboola(_inject_beacon(_inject_linkedin(_inject_x_pixel(_inject_oaiq(_inject_gads_conversion(_inject_ga_meta_clarity(html)))))))


_TAWK_SCRIPT = (
    '<!--Start of Tawk.to Script-->\n'
    '<script type="text/javascript">\n'
    'var Tawk_API=Tawk_API||{}, Tawk_LoadStart=new Date();\n'
    '(function(){\n'
    'var s1=document.createElement("script"),s0=document.getElementsByTagName("script")[0];\n'
    's1.async=true;\n'
    "s1.src='https://embed.tawk.to/6b17fb2338747341d01be30c/1k9aqq1lp';\n"
    "s1.charset='UTF-8';\n"
    "s1.setAttribute('crossorigin','*');\n"
    's0.parentNode.insertBefore(s1,s0);\n'
    '})();\n'
    '</script>\n'
    '<!--End of Tawk.to Script-->\n'
)


def _inject_tawk(html: str) -> str:
    """Add tawk.to live chat widget before </body>. Idempotent: skips pages
    that already have the tawk.to snippet. Never raises."""
    try:
        if not html or "tawk.to" in html:
            return html
        import re
        new_html, n = re.subn(
            r"(</body>)", _TAWK_SCRIPT + r"\1",
            html, count=1, flags=re.IGNORECASE,
        )
        return new_html if n else html
    except Exception as e:
        logger.error("[tawk] injection failed: %s", e)
        return html


_FOOTER_DISCLAIMER_EN = (
    '<div style="margin-top:14px;padding-top:12px;border-top:1px solid #333B63;'
    'font-size:11px;line-height:1.55;color:#6B6D82;max-width:640px;margin-left:auto;margin-right:auto">'
    '<strong style="color:#8F92AB">Disclaimer:</strong> '
    'Axtroshastra provides computer-generated astrology reports based on classical '
    'Vedic Jyotish principles and planetary positions. Reports are provided for '
    'informational, cultural and entertainment purposes only and do not constitute '
    'professional advice, including legal, financial, investment, employment '
    'or matrimonial advice. Astrological interpretations, scores and timing windows '
    'are not guarantees or scientific predictions of future events. Users should '
    'exercise their own judgment and consult qualified professionals where appropriate. '
    'To the extent permitted by applicable law, Axtroshastra and its operators are '
    'not responsible for decisions or outcomes resulting from reliance on report '
    'content.</div>'
)

_FOOTER_DISCLAIMER_HI = (
    '<div style="margin-top:14px;padding-top:12px;border-top:1px solid #333B63;'
    'font-size:11px;line-height:1.55;color:#6B6D82;max-width:640px;margin-left:auto;margin-right:auto">'
    '<strong style="color:#8F92AB">अस्वीकरण:</strong> '
    'एक्स्ट्रोशास्त्र '
    'शास्त्रीय वैदिक '
    'ज्योतिष सिद्धांतों '
    'और ग्रह स्थितियों '
    'पर आधारित कंप्यूटर-'
    'जनित ज्योतिष रिपोर्ट '
    'प्रदान करता है। '
    'रिपोर्ट केवल सूचनात्मक, '
    'सांस्कृतिक और मनोरंजन '
    'उद्देश्यों के लिए हैं '
    'और पेशेवर सलाह नहीं हैं, '
    'जिसमें कानूनी, वित्तीय, '
    'निवेश, रोज़गार '
    'या वैवाहिक सलाह '
    'शामिल है। '
    'ज्योतिषीय व्याख्याएँ, '
    'अंक और समय '
    'अवधियाँ भविष्य '
    'की घटनाओं की गारंटी '
    'या वैज्ञानिक भविष्यवाणी '
    'नहीं हैं। '
    'उपयोगकर्ताओं को अपने '
    'विवेक का उपयोग करना चाहिए '
    'और जहाँ उचित हो '
    'योग्य पेशेवरों से '
    'परामर्श लेना चाहिए। '
    'लागू कानून द्वारा '
    'अनुमत सीमा तक, '
    'रिपोर्ट की सामग्री '
    'पर निर्भरता से उत्पन्न '
    'निर्णयों या परिणामों '
    'के लिए एक्स्ट्रोशास्त्र '
    'और इसके संचालक '
    'जिम्मेदार नहीं हैं।</div>'
)

_REPORT_DISCLAIMER_EN = (
    '<div style="max-width:430px;margin:32px auto 0;padding:20px 18px;'
    'background:#F8F5EC;border:1px solid #E7E0D2;border-radius:12px;'
    'font-size:12px;line-height:1.6;color:#6B6D82">'
    '<strong style="color:#23253B;font-size:13px">Disclaimer</strong>'
    '<p style="margin:10px 0 0">This report is a computer-generated interpretation based on '
    'classical Vedic Jyotish principles, including dasha and transit analysis. It is provided '
    'for informational, cultural and entertainment purposes only and is not a guarantee, '
    'prediction of a specific outcome, or professional advice.</p>'
    '<p style="margin:10px 0 0">Any timing, scores, indications or interpretations are '
    'approximate and should not be treated as fixed dates, certainties or assurances of '
    'future events.</p>'
    '<p style="margin:10px 0 0">This report does not constitute medical, legal, financial, '
    'investment, employment, matrimonial, psychological or any other professional advice. '
    'You should use your own judgment and, where appropriate, consult a qualified '
    'professional before making important decisions.</p>'
    '<p style="margin:10px 0 0">Axtroshastra does not guarantee the accuracy of any '
    'astrological interpretation or any particular outcome resulting from reliance on '
    'this report. To the extent permitted by applicable law, Axtroshastra and its operators '
    'shall not be responsible for decisions, actions, losses or consequences arising from '
    'reliance on the report.</p></div>'
)

_REPORT_DISCLAIMER_HI = (
    '<div style="max-width:430px;margin:32px auto 0;padding:20px 18px;'
    'background:#F8F5EC;border:1px solid #E7E0D2;border-radius:12px;'
    'font-size:12px;line-height:1.6;color:#6B6D82">'
    '<strong style="color:#23253B;font-size:13px">'
    'अस्वीकरण</strong>'
    '<p style="margin:10px 0 0">'
    'यह रिपोर्ट शास्त्रीय '
    'वैदिक ज्योतिष सिद्धांतों '
    'पर आधारित कंप्यूटर-'
    'जनित व्याख्या है, '
    'जिसमें दशा और गोचर '
    'विश्लेषण शामिल है। '
    'यह केवल सूचनात्मक, '
    'सांस्कृतिक और मनोरंजन '
    'उद्देश्यों के लिए है '
    'और किसी विशेष परिणाम '
    'की गारंटी, भविष्यवाणी '
    'या पेशेवर सलाह नहीं है।</p>'
    '<p style="margin:10px 0 0">'
    'कोई भी समय, अंक, संकेत '
    'या व्याख्याएँ अनुमानित '
    'हैं और इन्हें निश्चित '
    'तिथियों, निश्चितताओं '
    'या भविष्य की घटनाओं '
    'के आश्वासन के रूप में '
    'नहीं लिया जाना चाहिए।</p>'
    '<p style="margin:10px 0 0">'
    'यह रिपोर्ट चिकित्सा, '
    'कानूनी, वित्तीय, '
    'निवेश, रोज़गार, '
    'वैवाहिक, मनोवैज्ञानिक '
    'या किसी अन्य पेशेवर '
    'सलाह नहीं है। '
    'आपको अपने विवेक का '
    'उपयोग करना चाहिए और '
    'जहाँ उचित हो, महत्वपूर्ण '
    'निर्णय लेने से पहले '
    'योग्य पेशेवर से '
    'परामर्श लेना चाहिए।</p>'
    '<p style="margin:10px 0 0">'
    'एक्स्ट्रोशास्त्र '
    'किसी भी ज्योतिषीय '
    'व्याख्या की सटीकता '
    'या इस रिपोर्ट पर निर्भरता '
    'से उत्पन्न किसी विशेष '
    'परिणाम की गारंटी नहीं '
    'देता। लागू कानून '
    'द्वारा अनुमत सीमा तक, '
    'रिपोर्ट पर निर्भरता '
    'से उत्पन्न निर्णयों, '
    'कार्यों, हानि या '
    'परिणामों के लिए '
    'एक्स्ट्रोशास्त्र '
    'और इसके संचालक '
    'जिम्मेदार नहीं होंगे।</p></div>'
)


_CONSENT_CSS = (
    '<style>'
    '.ax-consent{margin:18px 0 14px;font-size:13px;line-height:1.5;'
    'padding:10px 12px;border-radius:8px;border:1.5px solid transparent;'
    'transition:border-color .2s,background .2s}'
    '.ax-consent.ax-err{border-color:#C93B2E;background:rgba(201,59,46,.06)}'
    '.ax-consent label{display:flex;align-items:flex-start;gap:8px;cursor:pointer}'
    '.ax-consent input[type=checkbox]{margin-top:3px;min-width:16px;min-height:16px;accent-color:#C93B2E}'
    '.ax-consent a{color:#C93B2E;text-decoration:underline}'
    '.ax-consent-err{color:#C93B2E;font-size:12px;font-weight:500;margin:6px 0 0 24px;display:none}'
    '@keyframes axShake{0%,100%{transform:translateX(0)}'
    '15%{transform:translateX(-6px)}30%{transform:translateX(5px)}'
    '45%{transform:translateX(-4px)}60%{transform:translateX(3px)}'
    '75%{transform:translateX(-2px)}}'
    '.ax-shake{animation:axShake .4s ease-in-out}'
    '</style>'
)

_CONSENT_EN = (
    '<div class="ax-consent">'
    '<label><input type="checkbox" id="axConsent">'
    '<span>I agree to the <a href="/terms" target="_blank">Terms of Service</a>, '
    '<a href="/privacy" target="_blank">Privacy Policy</a> '
    'and understand this is an astrology-based report. '
    'I also agree to receive WhatsApp messages about this report, including reminders if I leave it unfinished.</span></label>'
    '<p id="axConsentErr" class="ax-consent-err">'
    'Please accept the Terms of Service to continue.</p></div>'
)

# /us/ pages (<meta name="ax-market" content="us">): delivery is by email, WhatsApp only if a number is given, and the
# consent version is NOT in winback.CONSENT_VERSIONS, so no India-template reminder can reach them (audit 2026-12-22).
CONSENT_V_US = "2026-12-us"
_CONSENT_EN_US = (
    '<div class="ax-consent">'
    '<label><input type="checkbox" id="axConsent">'
    '<span>I agree to the <a href="/terms" target="_blank">Terms of Service</a>, '
    '<a href="/privacy" target="_blank">Privacy Policy</a> '
    'and understand this is an astrology-based report. '
    'I agree to receive emails about this report and, if I add a WhatsApp number, WhatsApp messages about it, '
    'including reminders if I leave it unfinished.</span></label>'
    '<p id="axConsentErr" class="ax-consent-err">'
    'Please accept the Terms of Service to continue.</p></div>'
)

_CONSENT_HI = (
    '<div class="ax-consent">'
    '<label><input type="checkbox" id="axConsent">'
    '<span>मैं <a href="/terms" target="_blank">सेवा की शर्तों</a>, '
    '<a href="/privacy" target="_blank">गोपनीयता नीति</a> '
    'से सहमत हूँ और समझता/समझती हूँ कि यह ज्योतिष-आधारित रिपोर्ट है। '
    'मैं इस रिपोर्ट के बारे में WhatsApp संदेश पाने के लिए भी सहमत हूँ, जिनमें रिपोर्ट अधूरी रह जाने पर याद दिलाने वाले संदेश शामिल हैं।</span></label>'
    '<p id="axConsentErr" class="ax-consent-err">'
    'कृपया आगे बढ़ने के लिए सेवा की शर्तें स्वीकार करें।</p></div>'
)

_CONSENT_JS = (
    '<script>'
    '(function(){'
    'var cb=document.getElementById("axConsent");'
    'var er=document.getElementById("axConsentErr");'
    'var wrap=cb?cb.closest(".ax-consent"):null;'
    'if(!cb||!er||!wrap)return;'
    'cb.addEventListener("change",function(){'
    'if(cb.checked){er.style.display="none";wrap.classList.remove("ax-err","ax-shake");}'
    '});'
    'document.addEventListener("submit",function(e){'
    'if(!cb||!er)return;'
    'var fm=e.target;'
    'if(!fm||!fm.contains(cb))return;'
    'if(!cb.checked){'
    'e.preventDefault();e.stopImmediatePropagation();'
    'er.style.display="block";'
    'wrap.classList.add("ax-err");'
    'wrap.classList.remove("ax-shake");'
    'void wrap.offsetWidth;'
    'wrap.classList.add("ax-shake");'
    'cb.scrollIntoView({behavior:"smooth",block:"center"});'
    '}'
    '},true);'
    'var _f=window.fetch;'
    'window.fetch=function(u,o){'
    'if(cb.checked&&o&&o.method&&o.method.toUpperCase()==="POST"'
    '&&typeof u==="string"&&(u.indexOf("/api/kundli")!==-1||u.indexOf("/api/milan")!==-1)){'
    'try{var b=JSON.parse(o.body);'
    'b.consent_ts=new Date().toISOString();'
    'b.consent_v="2026-12-wa";'   # this text covers WhatsApp reminders: winback.CONSENT_VERSIONS
    'o=Object.assign({},o,{body:JSON.stringify(b)});'
    '}catch(x){}'
    '}'
    'return _f.call(this,u,o);'
    '};'
    '})();'
    '</script>'
)


def _inject_consent_checkbox(html: str, lang: str = "en") -> str:
    """Inject Terms/Privacy consent checkbox before the CTA button on form pages."""
    try:
        if not html:
            return html
        if 'id="f-consent"' in html:
            return html
        import re
        m = re.search(r'(<button\s[^>]*class="btn"[^>]*type="submit"[^>]*>)', html)
        if not m:
            return html
        us = '<meta name="ax-market" content="us">' in html
        consent = _CONSENT_EN_US if us else (_CONSENT_HI if lang == "hi" else _CONSENT_EN)
        js = _CONSENT_JS.replace('b.consent_v="2026-12-wa"', 'b.consent_v="%s"' % CONSENT_V_US) if us else _CONSENT_JS
        insert = _CONSENT_CSS + consent
        html = html[:m.start()] + insert + html[m.start():]
        if '</body>' in html:
            html = html.replace('</body>', js + '</body>', 1)
        return html
    except Exception as e:
        logger.error("[consent-checkbox] injection failed: %s", e)
        return html


def _inject_footer_disclaimer(html: str, lang: str = "en") -> str:
    """Strip 'by Cultnuts' from footer and inject the legal disclaimer."""
    try:
        if not html:
            return html
        import re
        html = re.sub(r'\s*·\s*by Cultnuts', '', html)
        html = re.sub(r'\s*·\s*Cultnuts की तरफ़ से', '', html)
        disclaimer = _FOOTER_DISCLAIMER_HI if lang == "hi" else _FOOTER_DISCLAIMER_EN
        html = html.replace('</footer>', disclaimer + '\n</footer>')
        return html
    except Exception as e:
        logger.error("[footer-disclaimer] injection failed: %s", e)
        return html


def _serve_page_with_nav(path: str, lang: str = "en", transform=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = f.read()
        if transform:                                  # optional per-request edit of the page source (used by the Vastu option pages)
            raw = transform(raw)
        raw = explore_block.inject(raw, lang)          # "other reports" cards, only on pages carrying its markers
        return HTMLResponse(_inject_tracking(_inject_nav(
                _inject_consent_checkbox(
                    _inject_footer_disclaimer(
                        _inject_footer_link(raw, lang), lang), lang), lang)))
    except Exception as e:
        logger.error("[nav] failed to serve %s: %s", path, e)
        return FileResponse(path)


def _app_version() -> str:
    """Best-effort deployed commit SHA, so an external monitor can tell WHICH
    code is actually live (see backlog.md — ops-monitor should only test a
    feature once its commit is deployed, not merely merged). Read from an env
    var the deploy sets (APP_COMMIT / GIT_SHA / GIT_COMMIT), else a `.git-sha`
    file written at build time, else "unknown". Never raises."""
    for var in ("APP_COMMIT", "GIT_SHA", "GIT_COMMIT"):
        v = (os.getenv(var) or "").strip()
        if v:
            return v
    try:
        with open(os.path.join(BASE, ".git-sha"), encoding="utf-8") as fh:
            return fh.read().strip() or "unknown"
    except Exception:
        return "unknown"


@app.get("/healthz", include_in_schema=False)
def healthz():
    """Liveness probe: 200 if the DB is *reachable*. Kept cheap on purpose — this
    is the high-frequency ALB/EB probe, so it only opens a connection and runs a
    trivial query. For the deeper write-durability check use /healthz/db.

    Also returns `version` (the deployed commit SHA, or "unknown") so the ops
    monitor can gate feature tests on what is actually live."""
    try:
        with db() as c:
            c.execute("SELECT 1")
        return {"status": "ok", "version": _app_version()}
    except Exception as e:
        logger.error("healthz db check failed: %s", e)
        raise HTTPException(503, "db unavailable")


@app.get("/healthz/db", include_in_schema=False)
def healthz_db():
    """Deep readiness probe: proves the DB accepts a write AND that the write is
    *durable across connections* — the exact failure we hit once (writes returned
    200, committed, but a later read on a new connection 404'd). A plain SELECT 1
    or a same-connection read-after-write would NOT catch that, so we:
      1. INSERT a sentinel row and let the connection commit + close (via `with`),
      2. re-open a SEPARATE connection and read the row back,
      3. delete it.
    Any mismatch raises 503 loudly instead of the app silently accepting writes
    that never persist. Intended for monitoring/alerting + a scheduled check, NOT
    for the high-frequency ALB probe (that's /healthz)."""
    token = secrets.token_hex(8)
    now = datetime.utcnow().isoformat()
    try:
        # (1) write on one connection; `with` commits and closes on exit.
        with _lock, db() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS health_check(
                token TEXT PRIMARY KEY, ts TEXT)""")
            c.execute("INSERT INTO health_check(token, ts) VALUES(?,?)", (token, now))
        # (2) read back on a FRESH connection — this is what proves durability.
        with db() as c:
            row = c.execute("SELECT token FROM health_check WHERE token=?",
                            (token,)).fetchone()
        if not row or row[0] != token:
            raise RuntimeError("write not durable: sentinel missing on re-read")
    except HTTPException:
        raise
    except Exception as e:
        logger.error("healthz/db write self-check FAILED: %s", e)
        raise HTTPException(503, "db write self-check failed")
    finally:
        # (3) best-effort cleanup so the table stays tiny; never fails the probe.
        try:
            with _lock, db() as c:
                c.execute("DELETE FROM health_check WHERE token=?", (token,))
        except Exception as e:
            logger.warning("healthz/db cleanup failed for %s: %s", token, e)
    return {"status": "ok", "db": "write-read-verified"}


@app.get("/api/otp/health", include_in_schema=False)
def otp_health(key: str = ""):
    """Admin: verify the active OTP provider's credentials WITHOUT sending an SMS.
    For Message Central this mints (or reuses) an auth token, proving customerId +
    password/token are accepted; 503 if they aren't. Gated by STATS_KEY. Returns no
    secrets — safe to hit after a deploy to confirm the login OTP path is live."""
    if not _valid_admin_key(key):
        raise HTTPException(403, "forbidden")
    status = auth.provider_health()
    return JSONResponse(status, status_code=200 if status.get("ok") else 503)


@app.get("/", include_in_schema=False)
def landing():
    """English homepage."""
    for candidate in ("home.html", "shaadi.html"):
        path = os.path.join(PAGES_DIR, candidate)
        if os.path.exists(path):
            return _serve_page_with_nav(path, lang="en")
    return HTMLResponse("<h3 style='font-family:sans-serif;padding:40px'>Axtroshastra</h3>")


@app.get("/hi", include_in_schema=False)
def landing_hi():
    """Hindi (Devanagari) homepage — nav Home points back here to stay in-language."""
    path = os.path.join(PAGES_DIR, "home.hi.html")
    if os.path.exists(path):
        return _serve_page_with_nav(path, lang="hi")
    return RedirectResponse("/", status_code=302)


@app.get("/api/city-suggest", include_in_schema=False)
def city_suggest(q: str = "", market: str = ""):
    """Birth-place autosuggest. market=us (the /us/ pages) searches US places; anything else, India."""
    return {"results": gazetteer.suggest(q, 8, market="us" if market == markets.US else "in")}


@app.post("/api/event")
def api_event(inp: EventIn, request: Request):
    """First-party analytics beacon (Piece 4). Fire-and-forget: mints the visitor +
    visit cookies itself and records one event. A DB failure NEVER surfaces to the
    user — we log/swallow and still return 200 with the cookies set. Request parsing
    lives in beacon.py so it's importable + unit-testable without .env/RDS/DB."""
    if inp.event not in events_v2.VALID_EVENTS:
        raise HTTPException(422, "bad event")
    if inp.event in events_v2.LABELLED_EVENTS and not events_v2.valid_label(inp.label):
        raise HTTPException(422, "bad label")
    page_url = clean_page_url(inp.page_url)          # drops the one-time ?pass=<token> before anything is stored
    vid, is_new_vid, vis, is_new_vis, session = beacon_context(request, page_url)
    try:
        conn = db_v2.get_conn()
        try:
            events_v2.record_event(conn, visitor_id=vid, event_name=inp.event,
                visit_id=vis, report_id=inp.report_id, product=inp.product,
                page_url=page_url, sequence=inp.sequence, value_paise=inp.value_paise,
                currency=inp.currency, is_free_unlock=inp.is_free_unlock, session=session,
                label=inp.label if inp.event in events_v2.LABELLED_EVENTS else None)
            conn.commit()
        finally:
            conn.close()
    except Exception as e:
        logger.error("[beacon] event write failed (%s): %s", inp.event, e)
    resp = JSONResponse({"ok": True}, status_code=200)
    if is_new_vid:
        resp.set_cookie("ax_vid", vid, max_age=63072000, httponly=False,
                        samesite="lax", secure=auth.cookie_secure(), path="/")
    if is_new_vis:
        # ponytail: browser-close session (session cookie, no max-age). Upgrade to a
        # 30-min sliding window (store last-seen ts in the cookie, mint a new visit_id
        # on a >30-min gap) if session counts ever need to match GA.
        resp.set_cookie("ax_vis", vis, httponly=False,
                        samesite="lax", secure=auth.cookie_secure(), path="/")
    return resp


def _identify_visitor(conn, request, user_id):
    """Analytics stitch: link the anonymous beacon visitor (ax_vid cookie) to the
    now-known user and back-attribute their prior events (events_v2.identify). No-op
    when there's no user, no cookie, or no visitor row yet (the beacon may not have
    fired). Wrapped so it can NEVER break the calling route. Caller commits."""
    if not user_id:
        return
    vid = request.cookies.get("ax_vid")
    if not vid:
        return
    try:
        events_v2.identify(conn, vid, user_id)
    except Exception as e:
        logger.error("[identify] visitor stitch failed (user=%s): %s", user_id, e)


@app.post("/api/kundli")
def create_kundli(inp: KundliIn, request: Request, background_tasks: BackgroundTasks):
    if not captcha_ok(inp.captcha_token or "", ""):   # (#4)
        raise HTTPException(400, "captcha_failed")
    # A /us/ page sells in USD (markets.py). Only products with a USD price can start there, so a
    # USD buyer never reaches a checkout that has no USD price.
    market = markets.market_of_variant(inp.variant)
    if market == markets.US and markets.usd_price(inp.product) is None:
        raise HTTPException(422, "not_available")
    if inp.product == "diwali":                       # explicit errors, never a guessed default (§1)
        import diwali
        if inp.gender not in ("male", "female"):
            raise HTTPException(422, "gender must be male or female")
        if inp.work_type not in diwali.WORK_TYPES:
            raise HTTPException(422, "work_type required")
        if inp.steering and inp.steering not in diwali.STEERING:
            raise HTTPException(422, "bad steering")
        if inp.gift_mode not in (None, "", "self", "gift"):
            raise HTTPException(422, "bad gift_mode")
    if inp.product == "annual_report":                # own validation; Diwali's stays as above
        if inp.gender not in ("male", "female"):
            raise HTTPException(422, "gender must be male or female")
        if inp.work_type not in ("job", "business", "student", "home"):
            raise HTTPException(422, "work_type required")
        if inp.steering and inp.steering not in ("career", "money", "marriage", "luck", "strengths"):
            raise HTTPException(422, "bad steering")
        # annual only: bound every free-text field it stores or computes from (F5)
        if not inp.name.strip() or len(inp.name.strip()) > 60:
            raise HTTPException(422, "name must be 1 to 60 characters")
        if not inp.place.strip() or len(inp.place) > 120:
            raise HTTPException(422, "place must be 1 to 120 characters")
        if inp.lat is not None and not -90 <= inp.lat <= 90:
            raise HTTPException(422, "lat out of range")
        if inp.lon is not None and not -180 <= inp.lon <= 180:
            raise HTTPException(422, "lon out of range")
        if len(inp.dob) > 10 or len(inp.tob or "") > 8 or len(inp.tz or "") > 64:
            raise HTTPException(422, "bad date, time or timezone")
        if len(inp.phone or "") > 20 or len(inp.email or "") > 254 or len(inp.variant or "") > 64:
            raise HTTPException(422, "phone, email or variant too long")
        # annual only: reject what the shared parse below would turn into a 500 (R2-4)
        if inp.time_quality not in ("T0", "T1", "T2", "T3"):
            raise HTTPException(422, "bad time_quality")
        if inp.time_band not in (None, "", "subah", "din", "shaam", "raat"):
            raise HTTPException(422, "bad time_band")
        try:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", inp.dob):
                raise ValueError
            datetime.strptime(inp.dob, "%Y-%m-%d")
        except ValueError:
            raise HTTPException(422, "dob must be YYYY-MM-DD")
        if inp.time_quality in ("T0", "T1") or inp.tob:   # T2/T3 may omit tob, but a given one must parse
            try:
                if not re.fullmatch(r"\d{2}:\d{2}", inp.tob or ""):
                    raise ValueError
                datetime.strptime(inp.tob, "%H:%M")
            except ValueError:
                raise HTTPException(422, "tob must be HH:MM")
    if inp.time_quality in ("T0", "T1"):
        if not inp.tob: raise HTTPException(422, "tob required")
        tob = inp.tob
    elif inp.time_quality == "T2":
        tob = BAND_MID.get(inp.time_band or "", "13:00")
    else:
        tob = "12:00"
    local_dt = datetime.fromisoformat(f"{inp.dob}T{tob}:00")
    geo_source = "gazetteer"
    if inp.lat is not None and inp.lon is not None and inp.tz:
        lat, lon = inp.lat, inp.lon
        _off = gazetteer.tz_offset_hours(inp.tz, local_dt); tz = _off if _off is not None else 5.5
    else:
        _hit = gazetteer.suggest(inp.place or "", 2 if market == markets.US else 1,
                                 market="us" if market == markets.US else "in")
        _typed = (inp.place or "").strip().lower()
        if market == markets.US:
            # /us/: a typed name counts only when no other US/India place has it ("Springfield" is a dozen
            # places); a full label is unique by construction (gazetteer._mark_us_duplicates). Never a guess (§1).
            _name_ok = bool(_hit) and _hit[0]["name"].lower() == _typed and not (
                len(_hit) > 1 and _hit[1]["name"].lower() == _typed)
            _ok = _name_ok or (bool(_hit) and _hit[0]["label"].lower() == _typed)
        else:
            _ok = bool(_hit) and _hit[0]["name"].lower() == _typed
        if _ok:
            lat, lon = _hit[0]["lat"], _hit[0]["lon"]
            _off = gazetteer.tz_offset_hours(_hit[0]["tz"], local_dt); tz = _off if _off is not None else 5.5
            geo_source = "gazetteer-text"
        else:
            raise HTTPException(422, "city_not_selected")
    if inp.product == "blueprint":
        report = compute_blueprint(inp.name, inp.dob, tob, tz, lat, lon,
                                   time_quality=inp.time_quality)
    elif inp.product == "vyapar":
        report = compute_vyapar(inp.name, inp.dob, tob, tz, lat, lon,
                                time_quality=inp.time_quality)
    elif inp.product == "vidyarthi":
        report = compute_vidyarthi_report(inp.name, inp.dob, tob, tz, lat, lon,
                                          female=(inp.gender == "female"),
                                          time_quality=inp.time_quality,
                                          stage=inp.stage, field=inp.field)
    elif inp.product == "career_growth":
        report = career_growth_report.compute_career_growth(
            inp.name, inp.dob, tob, tz, lat, lon, gender=(inp.gender or "male"),
            place=inp.place or "", employment_situation=inp.employment_situation,
            experience=inp.experience, time_quality=inp.time_quality)
    elif inp.product == "career_intelligence":
        report = career_intelligence_report.compute_career_intelligence(
            inp.name, inp.dob, tob, tz, lat, lon, gender=(inp.gender or "male"),
            place=inp.place or "", time_quality=inp.time_quality)
    elif inp.product == "career_intelligence_v2":
        report = career_intelligence_report.compute_career_intelligence(
            inp.name, inp.dob, tob, tz, lat, lon, gender=(inp.gender or "male"),
            place=inp.place or "", time_quality=inp.time_quality)
    elif inp.product == "diwali":
        gift_on = inp.gift_mode == "gift"
        report = diwali.compute_diwali(
            inp.name, inp.dob, tob, tz, lat, lon, gender=inp.gender,
            work_type=inp.work_type, steering=inp.steering or None,
            time_quality=inp.time_quality, gift_on=gift_on,
            giver_name=inp.giver_name or "", gift_message=inp.gift_message or "",
            place=inp.place or "")
    elif inp.product == "annual_report":
        import annual
        try:
            report = annual.compute_annual({
                "name": inp.name, "dob": inp.dob, "tob": tob, "tz": tz, "lat": lat, "lon": lon,
                "gender": inp.gender, "work_type": inp.work_type, "steering": inp.steering or None,
                "time_quality": inp.time_quality, "place": inp.place or ""})
        except ValueError as e:
            raise HTTPException(422, str(e))
        report.setdefault("product", "annual_report")   # api checks read payload["product"]
    else:
        report = compute_report(name=inp.name, dob=inp.dob, tob=tob,
                                tz_offset_hours=tz, lat=lat, lon_geo=lon,
                                female=(inp.gender == "female"),
                                time_quality=inp.time_quality,
                                place=inp.place or "")
    report["meta"]["variant"] = (inp.variant or "direct")[:64]
    if market == markets.US:
        report["meta"]["market"] = markets.US     # read back by _order_price; India reports carry no key
    if inp.consent_ts:
        report["meta"]["consent_ts"] = inp.consent_ts
        report["meta"]["consent_v"] = inp.consent_v or "2026-09"
    # per-locale report language (Devanagari for /hi/* funnels); mirrors milan.
    if inp.product == "annual_report":
        report["meta"]["lang"] = "en"            # the paid report is English-only, also when bought on a /hi/ page
    elif inp.product == "career_intelligence":
        report["meta"]["lang"] = "hi" if (inp.variant or "").startswith("/hi/") else "en"
    elif inp.product != "diwali":                # diwali sets its own meta.lang ("en", English-only)
        report["meta"]["lang"] = "hi" if (inp.variant or "").startswith("/hi/") else "english"
    if inp.product == "career_growth" and report["meta"]["lang"] == "hi":
        import career_growth_hi
        report["teaser"] = career_growth_hi.translate_teaser(report["teaser"])
    if inp.product == "career_intelligence" and report["meta"]["lang"] == "hi":
        import career_intelligence_hi            # the free preview; the paid report is translated in _render_for
        report["teaser"] = career_intelligence_hi.translate_teaser(report["teaser"])
    if inp.product == "marriage" and report["meta"]["lang"] == "hi":
        # Additive Devanagari twins (moon_sign_hi, personality_hi, …) for the Hindi
        # preview cards; the English fields stay as they are for every other reader.
        try:
            import shaadi_hi
            report["teaser"].update(shaadi_hi.teaser_hi_twins(report["teaser"]))
        except Exception as e:
            logger.error("[shaadi_hi] teaser twins failed: %s", e)
    # Note: blueprint's teaser is deliberately NOT translated server-side —
    # pages/jeevan.hi.html already translates it client-side (TV_SIGN_HI,
    # TV_PLANET_HI, tvDashaHi, etc.), tested and working. Adding a second,
    # server-side translation here would risk double-translating the same
    # fields the client already expects in English (moon_sign_en, lagna_en).
    report["meta"]["geo_source"] = geo_source
    try:
        if report.get("chart") and inp.product not in ("diwali", "annual_report"):   # these teasers draw their own kundli
            report["teaser"]["chart_svg"] = north_chart_svg(report)
    except Exception:
        pass         # (#1) provenance

    report["meta"]["_birth"] = {"dob": inp.dob, "tob": tob, "tz": tz,
                                "lat": lat, "lon": lon,
                                "place": inp.place}   # (#8) for /api/deep + report cover
    # note: birth details live under the underscore-prefixed _birth so narrative.py's
    # PII scrub keeps them out of the LLM payload; the report cover reads them here.
    if inp.gender:
        report["meta"]["_gender"] = inp.gender   # stored only; same PII-scrub convention as _birth
    if inp.email:
        report["meta"]["_email"] = inp.email             # (#7)
    rid = secrets.token_urlsafe(12)
    # v2 (Piece 5): store the report + one subject. Main-form funnels
    # (marriage-v2/v3, business-growth) send `phone`, so the user/lead is created +
    # linked HERE at submit (same as milan). Popup funnels omit it -> user_id stays
    # NULL until the pre-payment popup attaches the user in the order flow.
    subject = {"role": "self", "name": inp.name, "gender": inp.gender,
               "dob": inp.dob, "tob": tob, "time_quality": inp.time_quality,
               "birth_place": inp.place, "birth_lat": lat, "birth_lon": lon,
               "birth_tz": tz}
    phone, phone_parts = inp.phone, None
    if market == markets.US:          # "+<cc> <number>": the country code is kept as typed (markets.intl_phone_parts)
        try:
            phone, phone_parts = None, markets.intl_phone_parts(inp.phone)
        except ValueError:
            raise HTTPException(422, "phone_invalid")
    conn = db_v2.get_conn()
    try:
        uid = reports_v2.save_report(conn, rid, report, [subject],
                                     product=(inp.product or "marriage"), phone=phone,
                                     email_only=(market == markets.US),   # /us/: WhatsApp optional
                                     phone_parts=phone_parts)
        _identify_visitor(conn, request, uid)   # main-form funnels attach the user at submit
        conn.commit()
    finally:
        conn.close()
    background_tasks.add_task(_meta_capi_task, "ViewContent", rid, _capi_request_ctx(request))   # teaser shown
    return {"report_id": rid, "teaser": report["teaser"]}


# ── IQ Test (non-astrology quiz product) ─────────────────────────────────

class IqTestIn(BaseModel):
    name: str
    age: int
    gender: str | None = None
    phone: str | None = None
    email: str | None = None
    captcha_token: str | None = None
    answers: list[int]
    time_taken_seconds: int
    consent_ts: str | None = None
    consent_v: str | None = None
    variant: str | None = None

@app.post("/api/iq-test")
def create_iq_test(inp: IqTestIn, request: Request, background_tasks: BackgroundTasks):
    if not captcha_ok(inp.captcha_token or "", ""):
        raise HTTPException(400, "captcha_failed")
    if not (16 <= inp.age <= 100):
        raise HTTPException(422, "age must be between 16 and 100")
    if len(inp.answers) != 20:
        raise HTTPException(422, "exactly 20 answers required")
    for a in inp.answers:
        if a not in (-1, 0, 1, 2, 3):
            raise HTTPException(422, "each answer must be 0-3 or -1 for unanswered")

    from iq_test import compute_iq_report
    report = compute_iq_report(inp.name, inp.age, inp.gender,
                               inp.answers, inp.time_taken_seconds)
    report["meta"]["variant"] = (inp.variant or "direct")[:64]
    report["meta"]["lang"] = "english"
    if inp.consent_ts:
        report["meta"]["consent_ts"] = inp.consent_ts
        report["meta"]["consent_v"] = inp.consent_v or "2026-09"
    if inp.email:
        report["meta"]["_email"] = inp.email

    rid = secrets.token_urlsafe(12)
    subject = {"role": "self", "name": inp.name, "gender": inp.gender,
               "dob": None, "tob": None, "time_quality": None,
               "birth_place": None, "birth_lat": None, "birth_lon": None,
               "birth_tz": None}
    try:
        conn = db_v2.get_conn()
        try:
            uid = reports_v2.save_report(conn, rid, report, [subject],
                                         product="iq_test", phone=inp.phone)
            _identify_visitor(conn, request, uid)
            conn.commit()
        finally:
            conn.close()
    except Exception:
        if not DEMO_MODE:
            raise
        logger.warning("[demo] MySQL unavailable — storing IQ report %s in memory", rid)
        _demo_save(rid, report, inp.phone)
    background_tasks.add_task(_meta_capi_task, "ViewContent", rid, _capi_request_ctx(request))   # teaser shown
    return {"report_id": rid, "teaser": report["teaser"]}


# ── Relationship Harmony Vastu Report (date-only: no birth place, no chart; spec docs/relationship-harmony-vastu-spec.md) ──

class RelationshipHarmonyIn(BaseModel):
    name: str | None = None
    partner_name: str | None = None
    dob: str | None = None                   # YYYY-MM-DD
    partner_dob: str | None = None           # YYYY-MM-DD
    bed_direction: str | None = None
    bed_flexibility: str | None = None
    phone: str | None = None                 # REQUIRED for this product (WhatsApp delivery)
    email: str | None = None
    captcha_token: str | None = None
    consent_ts: str | None = None
    consent_v: str | None = None
    variant: str | None = None
    website: str | None = None               # honeypot: real people never fill this


@app.post("/api/relationship-harmony")
def create_relationship_harmony(inp: RelationshipHarmonyIn, request: Request, background_tasks: BackgroundTasks):
    """Validate, compute the FREE teaser, save the lead and report, return {report_id, teaser}.
    Modelled on /api/vastu-career. The report id is secrets.token_urlsafe(12): opaque, no personal data (it is also the
    private access link). The teaser carries free data only; the fixes, colours and home corner stay locked."""
    import relationship_harmony_vastu as rhv
    if inp.website:
        raise HTTPException(400, "invalid")
    if not captcha_ok(inp.captcha_token or "", ""):
        raise HTTPException(400, "captcha_failed")
    digits = re.sub(r"\D", "", inp.phone or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if not re.fullmatch(r"[6-9]\d{9}", digits):
        raise HTTPException(422, {"field": "phone", "message": "Please enter a valid 10-digit Indian mobile number."})
    phone = "+91" + digits
    try:
        report = rhv.compute_relationship_harmony(inp.name, inp.partner_name, inp.dob, inp.partner_dob,
                                                  inp.bed_direction, inp.bed_flexibility)
    except rhv.RhvInputError as e:
        raise HTTPException(422, e.detail())
    report["meta"]["variant"] = (inp.variant or "direct")[:64]
    if inp.consent_ts:
        report["meta"]["consent_ts"] = inp.consent_ts
        report["meta"]["consent_v"] = inp.consent_v or "2026-11"
    if inp.email:
        report["meta"]["_email"] = inp.email

    rid = secrets.token_urlsafe(12)
    subject = {"role": "self", "name": report["meta"]["name"], "gender": None,
               "dob": report["meta"]["dob"], "tob": None, "time_quality": None,
               "birth_place": None, "birth_lat": None, "birth_lon": None, "birth_tz": None}
    try:
        conn = db_v2.get_conn()
        try:
            uid = reports_v2.save_report(conn, rid, report, [subject], product="relationship_harmony", phone=phone)
            _identify_visitor(conn, request, uid)
            conn.commit()
        finally:
            conn.close()
    except Exception:
        if not DEMO_MODE:
            raise
        logger.warning("[demo] MySQL unavailable — storing Relationship Harmony report %s in memory", rid)
        _demo_save(rid, report, phone)
    background_tasks.add_task(_meta_capi_task, "ViewContent", rid, _capi_request_ctx(request))   # teaser shown
    return {"report_id": rid, "teaser": report["teaser"]}


# ── Vastu Career Report (date-only: no birth place, no chart; spec docs/vastu-career-report-spec.md) ──

class VastuCareerIn(BaseModel):
    name: str | None = None
    dob: str | None = None                   # YYYY-MM-DD
    segment: str | None = None
    desk_direction: str | None = None
    desk_flexibility: str | None = None
    door_direction: str | None = None
    phone: str | None = None
    email: str | None = None
    captcha_token: str | None = None
    consent_ts: str | None = None
    consent_v: str | None = None
    variant: str | None = None
    website: str | None = None               # honeypot: real people never fill this


@app.post("/api/vastu-career")
def create_vastu_career(inp: VastuCareerIn, request: Request, background_tasks: BackgroundTasks):
    """Validate, compute the FREE teaser, save the lead and report, return {report_id, teaser}.
    Modelled on /api/iq-test. The report id is secrets.token_urlsafe(12): opaque, no personal data (it is also the
    private access link). The teaser carries free data only; the fixes and the five segment cards stay locked."""
    import vastu_career
    if inp.website:
        raise HTTPException(400, "invalid")
    if not captcha_ok(inp.captcha_token or "", ""):
        raise HTTPException(400, "captcha_failed")
    phone = None
    if inp.phone:
        digits = re.sub(r"\D", "", inp.phone)
        if len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]
        if len(digits) == 11 and digits.startswith("0"):
            digits = digits[1:]
        if not re.fullmatch(r"[6-9]\d{9}", digits):
            raise HTTPException(422, {"field": "phone", "message": "Please enter a valid 10-digit Indian mobile number."})
        phone = "+91" + digits
    try:
        report = vastu_career.compute_vastu_career(inp.name, inp.dob, inp.segment, inp.desk_direction,
                                                   inp.desk_flexibility, inp.door_direction)
    except vastu_career.VastuInputError as e:
        raise HTTPException(422, e.detail())
    report["meta"]["variant"] = (inp.variant or "direct")[:64]
    if inp.consent_ts:
        report["meta"]["consent_ts"] = inp.consent_ts
        report["meta"]["consent_v"] = inp.consent_v or "2026-11"
    if inp.email:
        report["meta"]["_email"] = inp.email

    rid = secrets.token_urlsafe(12)
    subject = {"role": "self", "name": report["meta"]["name"], "gender": None,
               "dob": report["meta"]["dob"], "tob": None, "time_quality": None,
               "birth_place": None, "birth_lat": None, "birth_lon": None, "birth_tz": None}
    try:
        conn = db_v2.get_conn()
        try:
            uid = reports_v2.save_report(conn, rid, report, [subject], product="vastu_career", phone=phone)
            _identify_visitor(conn, request, uid)
            conn.commit()
        finally:
            conn.close()
    except Exception:
        if not DEMO_MODE:
            raise
        logger.warning("[demo] MySQL unavailable — storing Vastu report %s in memory", rid)
        _demo_save(rid, report, phone)
    background_tasks.add_task(_meta_capi_task, "ViewContent", rid, _capi_request_ctx(request))   # teaser shown
    return {"report_id": rid, "teaser": report["teaser"]}


class OrderIn(BaseModel):
    """Body of POST /api/order. `phone`/`email` come from the pre-payment
    contact popup: phone is the buyer's WhatsApp/account number (stored in
    reports.user_phone), email feeds meta._email for the PDF copy.
    `fbc`/`fbp` are the Meta click/browser cookies forwarded by the checkout
    JS so the server-side CAPI Purchase can attribute to the right ad click."""
    report_id: str | None = None
    pass_token: str | None = Field(default=None, alias="pass")
    phone: str | None = None
    email: str | None = None
    fbc: str | None = None
    fbp: str | None = None
    model_config = {"populate_by_name": True, "extra": "ignore"}


def _deliver_diwali_task(rid: str, wa_phone: str, name: str) -> None:
    """Diwali only (bugs.md #1): AI text, then drop any stale PDF and build it from the final
    text, THEN the report WhatsApp (send_whatsapp_report). Sequential on purpose; each step
    never raises, so a failed step can't block the next. The old instant 'being prepared' text
    and 120s 'still on its way' nudge are gone: the one approved template says 'report is ready',
    so it is sent once, at the end (owner can re-add a separate 'preparing' template later)."""
    _generate_narrative_task(rid)
    pdfgen.invalidate(rid)
    _pregenerate_pdf_task(rid)
    if wa_phone:
        send_whatsapp_report(wa_phone, rid, name, "diwali")


def _deliver_annual_task(rid: str, wa_phone: str, name: str) -> None:
    """Annual Report: same order as Diwali. Text step (deterministic, no AI) -> drop stale PDF ->
    build it -> report WhatsApp (send_whatsapp_report), sent once. wa_phone is the POPUP number
    only (§1)."""
    _generate_narrative_task(rid)
    pdfgen.invalidate(rid)
    _pregenerate_pdf_task(rid)
    if wa_phone:
        send_whatsapp_report(wa_phone, rid, name, "annual_report")


def _capi_request_ctx(request) -> dict:
    """Browser context for a Meta CAPI event, read while the request is still live (a
    background task must not touch `request`). Never raises."""
    try:
        ip = (request.headers.get("x-forwarded-for", "").split(",")[0].strip()
              or (request.client.host if request.client else ""))
        ref = request.headers.get("referer", "") or ""
        fbc = request.cookies.get("_fbc", "")
        if not fbc and "fbclid=" in ref:   # Pixel blocked/late: build fbc from the ad click id (Meta's documented format)
            import urllib.parse
            clid = urllib.parse.parse_qs(urllib.parse.urlsplit(ref).query).get("fbclid", [""])[0]
            if clid:
                fbc = f"fb.1.{int(time.time() * 1000)}.{clid}"
        return {"ua": request.headers.get("user-agent", ""), "ip": ip,
                "site": tracking.meta_site(request.headers.get("host")),
                "fbc": fbc, "fbp": request.cookies.get("_fbp", ""),
                # the funnel page the event happened on; clean_page_url drops a one-time ?pass= token
                "source_url": clean_page_url(ref) if ref.startswith(("https://", "http://")) else ""}
    except Exception:
        return {}


def _meta_capi_task(event_name: str, rid: str, ctx: dict | None = None, *,
                    order_id: str | None = None) -> None:
    """Background task: send one Meta Conversions API funnel event (ViewContent / AddToCart /
    InitiateCheckout) for report `rid`. event_id = rid, so Meta counts each event once per
    report however often the page retries. Value = the product's real price; match keys
    (phone, email, first name, DOB, gender) come from the stored report and are hashed in
    tracking.py. No-op unless the site's token is set. Never raises."""
    if not tracking.meta_dest((ctx or {}).get("site"))[1]:
        return
    try:
        conn = db_v2.get_conn()
        try:
            rec = reports_v2.read_report(conn, rid)
            subj = reports_v2.first_subject(conn, rid) if rec else {}
        finally:
            conn.close()
        if not rec:
            return
        meta = (rec.get("payload") or {}).get("meta") or {}
        ctx = ctx or {}
        value, currency = _tracking_price(rec)
        tracking.send_meta_event(
            event_name, rid, value=value, currency=currency,
            order_id=order_id or rid, source_url=ctx.get("source_url") or None, site=ctx.get("site"),
            user_data=tracking.meta_user_data(
                phone=rec.get("user_phone") or "", email=meta.get("_email") or "",
                first_name=subj.get("name") or meta.get("name") or meta.get("p1") or "",
                dob=subj.get("dob") or (meta.get("_birth") or {}).get("dob") or "",
                gender=subj.get("gender") or meta.get("_gender") or "",
                fbc=ctx.get("fbc") or meta.get("_fbc"), fbp=ctx.get("fbp") or meta.get("_fbp"),
                client_user_agent=ctx.get("ua") or meta.get("_ua"),
                client_ip_address=ctx.get("ip") or meta.get("_ip")))
    except Exception as e:
        logger.error("[capi] %s failed for %s: %s", event_name, rid, e)


def _capi_subject(rid: str) -> dict:
    """{name, gender, dob} of the report's main person for the Purchase match keys; {} on any error."""
    try:
        conn = db_v2.get_conn()
        try:
            return reports_v2.first_subject(conn, rid)
        finally:
            conn.close()
    except Exception:
        return {}


def _deliver_paid_report(rid: str, *, popup_phone: str = "", pay_phone: str = "",
                         pay_email: str = "", background=None, free_pass: bool = False) -> None:
    """Shared 'the report is paid -> deliver it' path (Piece 5, 5b). Used by the
    webhook, the /api/verify fallback, the reconcile recovery net, AND the free-pass
    unlock — one place so the money/delivery rules can't drift across copies.

    WhatsApp goes to `popup_phone` ONLY — the number the buyer typed into the
    pre-payment popup / order form. It is NEVER derived from the report's user row,
    because on an orphan (missed-popup) capture the user may have been attached from
    Razorpay's payment contact, and CLAUDE.md §1 forbids delivering to that number.
    `pay_phone` (Razorpay's contact) is used ONLY as a CAPI match fallback, never for
    delivery. When `popup_phone` is empty (a real orphan), WhatsApp is skipped, exactly
    as v1 did.

    Runs: cache the PDF, generate the narrative, WhatsApp (popup only), email the PDF
    copy, and fire the server-side CAPI purchase backstop. `background` schedules the
    heavy steps; else they run synchronously (reconcile's daemon thread). Never raises."""
    rec = get_report(rid)
    if not rec:
        return
    payload = rec["payload"] or {}
    meta = payload.get("meta") or {}
    name = _display_name(payload)
    product = payload.get("product", "marriage")
    wa_phone = popup_phone or ""     # POPUP number ONLY — never Razorpay's contact (§1)
    form_email = meta.get("_email")

    def _run(fn, *a, **kw):
        if background is not None:
            background.add_task(fn, *a, **kw)
        else:
            try:
                fn(*a, **kw)
            except Exception as e:
                logger.error("[deliver] %s failed for %s: %s",
                             getattr(fn, "__name__", fn), rid, e)

    if product == "diwali":                    # text -> PDF -> WhatsApp, in that order
        _run(_deliver_diwali_task, rid, wa_phone, name)
    elif product == "annual_report":
        _run(_deliver_annual_task, rid, wa_phone, name)
    else:
        _run(_pregenerate_pdf_task, rid)       # PDF first so WhatsApp can attach it
        _run(_generate_narrative_task, rid)
        if wa_phone:
            _run(send_whatsapp_report, wa_phone, rid, name, product)
    if not wa_phone:
        logger.info("[deliver] %s has no popup number — paid + generated, "
                    "WhatsApp skipped", rid)
    if form_email:
        _run(email_report, form_email, rid, payload)
    # Server-side Purchase -> Meta CAPI + GA4 MP (dormant unless keys set). The
    # backstop for the browser Pixel/gtag fire; event_id/transaction_id = rid dedups
    # it against the client fire. NEVER for a free-pass unlock: that is not a sale
    # (tracking.track_purchase: "Do NOT call for free-pass unlocks"; CLAUDE.md section 13).
    if not free_pass:
        subj = _capi_subject(rid) if tracking.meta_enabled() else {}
        _run(tracking.track_purchase, rid, *_tracking_price(rec),
             (wa_phone or pay_phone), (pay_email or form_email or ""),
             fbc=meta.get("_fbc"), fbp=meta.get("_fbp"),
             client_user_agent=meta.get("_ua"), client_ip_address=meta.get("_ip"),
             li_fat_id=meta.get("_li_fat_id"), twclid=meta.get("_twclid"),
             first_name=subj.get("name") or meta.get("name") or meta.get("p1") or "",
             dob=subj.get("dob") or (meta.get("_birth") or {}).get("dob") or "",
             gender=subj.get("gender") or meta.get("_gender") or "",
             order_id=rec.get("order_id") or None, site=meta.get("_site"))


@app.post("/api/order")
def create_order(body: OrderIn, request: Request, background_tasks: BackgroundTasks):
    rid = body.report_id
    conn = db_v2.get_conn()
    try:
        rec = reports_v2.read_report(conn, rid)
        if not rec or _is_mulank_report(rec):
            raise HTTPException(404, "report not found")
        if (rec.get("product") or (rec.get("payload") or {}).get("product")) == "vastu_career":
            import vastu_career                       # only segments whose copy the owner approved can be bought
            if ((rec.get("payload") or {}).get("meta") or {}).get("segment") not in vastu_career.READY_SEGMENTS:
                raise HTTPException(409, "not_available")
        if (rec.get("product") or (rec.get("payload") or {}).get("product")) == "relationship_harmony":
            import relationship_harmony_vastu         # nothing can be bought until the owner approves the rules and the 16-card report exists
            if not relationship_harmony_vastu.READY_FOR_SALE:
                raise HTTPException(409, "not_available")
            # Two simultaneous orders for one report (a double tap, two tabs) must not both mint a Razorpay order. A MySQL ADVISORY
            # lock (not a row lock) serialises them: a waiter holds no row locks, so it cannot deadlock with attach_user and friends
            # (a row lock on `reports` did, in the DB tests). It is tied to this connection, so conn.close() always releases it.
            with conn.cursor() as cur:
                cur.execute("SELECT GET_LOCK(%s, 20)", ("rhv_order:" + rid,))
                got = cur.fetchone()
            if not got or got[0] != 1:
                raise HTTPException(503, "busy, please try again")
        # Persist the popup contact FIRST — even for retries/free passes — so the
        # capture path prefers the typed WhatsApp number over Razorpay's contact.
        # attach_user creates/links the user (the LEAD is identified here — this is
        # where the solo funnel's user finally gets attached). Never break checkout.
        user_phone = rec.get("user_phone") or ""
        if body.phone or body.email:
            try:
                if markets.market_of(rec) == markets.US:      # /us/: WhatsApp optional, "+<cc> <number>"
                    try:
                        parts = markets.intl_phone_parts(body.phone)
                    except ValueError:
                        parts = None                          # never guessed into an Indian number
                    user_phone = reports_v2.attach_user(conn, rid, None, body.email, email_only=True,
                                                        phone_parts=parts) or user_phone
                else:
                    user_phone = reports_v2.attach_user(conn, rid, body.phone, body.email) or user_phone
            except Exception as e:
                logger.error("[contact] persist failed for %s: %s", rid, e)
        # Ad attribution (Meta fbc/fbp + LinkedIn li_fat_id + X twclid + UA/IP)
        # into the report body so the server-side CAPI Purchase can attribute the
        # click. li_fat_id and twclid come from cookies so they work on every
        # funnel page with no checkout edits.
        capi_ctx = _capi_request_ctx(request)
        try:
            reports_v2.store_attribution(   # the page sends fbc/fbp; fall back to the cookies if it did not
                conn, rid, fbc=body.fbc or capi_ctx.get("fbc"), fbp=body.fbp or capi_ctx.get("fbp"),
                ua=request.headers.get("user-agent", ""),
                ip=(request.headers.get("x-forwarded-for", "").split(",")[0].strip()
                    or (request.client.host if request.client else "")),
                li_fat_id=request.cookies.get("ax_li_fat", ""),
                twclid=request.cookies.get("ax_twclid", ""),
                site=tracking.meta_site(request.headers.get("host")))
        except Exception as e:
            logger.error("[attribution] persist failed for %s: %s", rid, e)
        conn.commit()   # contact + attribution persist even on retries/free passes

        if rec["paid"]:                              # already paid -> skip checkout
            return {"already_paid": True}

        # A v2 payment REQUIRES a user (payments.user_id NOT NULL). The popup number
        # is mandatory, so the user is attached by now; if it truly never was, we
        # can't take a payment — fail cleanly rather than hit a DB constraint.
        urec = db_v2.get_report(conn, rid)
        uid = urec.get("user_id") if urec else None
        if not uid:
            raise HTTPException(400, "contact_required")
        _identify_visitor(conn, request, uid)   # popup funnels attach the user here at order

        tok = (body.pass_token or "").strip()
        if not tok:   # a free-pass unlock is a tester, not a shopper: no AddToCart / InitiateCheckout
            background_tasks.add_task(_meta_capi_task, "AddToCart", rid, capi_ctx)   # popup confirmed, unlock tapped
        if tok:
            if payments_v2.redeem_free_pass(conn, token=tok, report_id=rid, user_id=uid):
                # popup number = the order-popup user (uid) — genuine popup contact.
                popup_phone = reports_v2.user_phone(conn, uid)
                conn.commit()
                # A free-pass unlock is a real paid report -> same delivery as paid.
                _deliver_paid_report(rid, popup_phone=popup_phone, background=background_tasks, free_pass=True)
                return {"free": True}
            conn.rollback()
            return {"error": "invalid_pass"}

        amount_paise, currency = _order_price(rec)
        if currency == "USD":
            # /us/ report: a USD order on the international account. The payment row records the currency,
            # which is how verify / reconcile / refund later find the account that owns this order.
            order = rzp_intl_client().order.create({
                "amount": amount_paise, "currency": "USD",
                "receipt": rid, "notes": {"report_id": rid}})
            if int(order.get("amount") or 0) != amount_paise or order.get("currency") != "USD":
                logger.error("[order] international order amount/currency differs from request rid=%s", rid)
                raise HTTPException(502, "payment setup failed")
            payments_v2.record_order(conn, rid, uid, amount_paise, order["id"], currency="USD")
            conn.commit()
            background_tasks.add_task(_meta_capi_task, "InitiateCheckout", rid, capi_ctx, order_id=order["id"])
            return {"razorpay_order_id": order["id"], "amount": amount_paise,
                    "currency": "USD", "key_id": RZP_INTL_KEY}
        if (rec.get("product") or (rec.get("payload") or {}).get("product")) == "relationship_harmony":
            # Relationship Harmony only: a repeat click must not mint a new Razorpay order each time. Reuse this report's own
            # unpaid order when it is for the same amount in INR and was made within the last RHV_ORDER_REUSE_HOURS (2). A paid
            # report never gets here (already_paid above) and a free-pass row has no order id, so neither can be reused.
            # Audit rounds 1 and 2 (and the DB test run): the advisory lock taken above already serialises same-report callers. Commit what
            # is pending (the visitor identification must persist even when we return early), then read in READ COMMITTED so every read
            # sees the latest commit and not the older snapshot this connection holds. No row locks and no gap locks are taken here.
            # Re-check "paid": a webhook may have settled the report since the check above.
            conn.commit()
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")     # applies to the next transaction only
                cur.execute("SELECT status FROM reports WHERE id=%s", (rid,))
                locked = cur.fetchone()
                if locked and locked[0] == "paid":
                    conn.rollback()
                    return {"already_paid": True}
                cur.execute("SELECT razorpay_order_id FROM payments WHERE report_id=%s AND status='created' AND currency='INR' "
                            "AND amount_paise=%s AND razorpay_order_id IS NOT NULL "
                            "AND created_at >= (NOW() - INTERVAL 2 HOUR) ORDER BY created_at DESC LIMIT 1", (rid, amount_paise))
                reuse = cur.fetchone()
            if reuse:
                conn.rollback()                      # nothing was written in this transaction; the advisory lock goes with conn.close()
                background_tasks.add_task(_meta_capi_task, "InitiateCheckout", rid, capi_ctx, order_id=reuse[0])
                return {"razorpay_order_id": reuse[0], "amount": amount_paise, "currency": "INR", "key_id": RZP_KEY}
        order = rzp_client().order.create({
            "amount": amount_paise, "currency": "INR",
            "receipt": rid, "notes": {"report_id": rid}})
        payments_v2.record_order(conn, rid, uid, amount_paise, order["id"])
        conn.commit()
        background_tasks.add_task(_meta_capi_task, "InitiateCheckout", rid, capi_ctx, order_id=order["id"])   # Razorpay opens next
        return {"razorpay_order_id": order["id"], "amount": order["amount"],
                "currency": "INR", "key_id": RZP_KEY}
    finally:
        conn.close()


def _paid_product_problem(conn, rid: str, *, product, status, amount, currency, order_id):
    """Vastu Career and Relationship Harmony only (as Numerology does for its own routes; the shared routes trust notes.report_id): a
    payment may unlock the report only if Razorpay says it is captured, in INR, for an order WE created for this report, and for exactly the
    amount stored on that order (the server price when the order was made, so a price change never strands a payment already in flight).
    Returns None when everything matches, else a short reason (never shown to a customer)."""
    if product not in _PAYMENT_GUARDED_PRICES:
        return "unguarded_product"            # caller bug: only call this for a guarded product
    if status in ("created", "authorized"):
        return "not_captured"                 # still pending: verify tells the page to wait, the webhook settles it when it is captured
    if status != "captured":
        return "bad_status"                   # refunded, failed or unknown: never unlocks
    if currency != "INR":
        return "amount_or_currency_mismatch"
    if not order_id:
        return "no_order_id"
    with conn.cursor() as cur:
        cur.execute("SELECT amount_paise FROM payments WHERE razorpay_order_id=%s AND report_id=%s AND currency='INR' "
                    "ORDER BY created_at LIMIT 1", (order_id, rid))
        row = cur.fetchone()
    if not row:
        return "order_not_ours"
    if int(amount or 0) <= 0 or int(amount or 0) != int(row[0] or 0):
        return "amount_or_currency_mismatch"
    return None


def _market_payment_problem(conn, rid: str, urec, *, account, status, amount, currency, order_id):
    """Which-account and USD checks for a payment about to unlock a report. Returns None when it may
    proceed, else a short reason (logged, never shown to a customer).

    * The international account only ever pays for /us/ reports, and a /us/ report is only ever paid on
      the international account: anything else is refused, whichever way round.
    * A /us/ report is checked strictly, like the guarded INR products: captured, in USD, for an order WE
      created for this report in USD, and for exactly the amount stored on that order (the price when the
      order was made, so a later price change never strands a payment already in flight; §13).
    India reports on the India account return None here: their existing rules apply unchanged."""
    us = markets.market_of(urec) == markets.US
    if us != (account == markets.INTL_ACCOUNT):
        return "wrong_account"
    if not us:
        return None
    if status in ("created", "authorized"):
        return "not_captured"
    if status != "captured":
        return "bad_status"
    if currency != "USD":
        return "amount_or_currency_mismatch"
    if not order_id:
        return "no_order_id"
    with conn.cursor() as cur:
        cur.execute("SELECT amount_paise FROM payments WHERE razorpay_order_id=%s AND report_id=%s AND currency='USD' "
                    "ORDER BY created_at LIMIT 1", (order_id, rid))
        row = cur.fetchone()
    if not row:
        return "order_not_ours"
    if int(amount or 0) <= 0 or int(amount or 0) != int(row[0] or 0):
        return "amount_or_currency_mismatch"
    return None


@app.post("/api/webhook")
async def razorpay_webhook(request: Request, background_tasks: BackgroundTasks):
    """India account's Razorpay webhook (INR)."""
    return await _handle_razorpay_webhook(request, background_tasks, RZP_WEBHOOK_SECRET, markets.INDIA_ACCOUNT)


@app.post("/api/webhook/intl")
async def razorpay_webhook_intl(request: Request, background_tasks: BackgroundTasks):
    """International account's Razorpay webhook (USD, /us/ pages). Own secret: RAZORPAY_INTL_WEBHOOK_SECRET."""
    return await _handle_razorpay_webhook(request, background_tasks, RZP_INTL_WEBHOOK_SECRET, markets.INTL_ACCOUNT)


async def _handle_razorpay_webhook(request: Request, background_tasks: BackgroundTasks, secret: str, account: str):
    body = await request.body()
    sig = request.headers.get("X-Razorpay-Signature", "")
    if not secret:
        raise HTTPException(503, "webhook secret not configured")
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        raise HTTPException(400, "bad signature")
    event = json.loads(body)
    if event.get("event") != "payment.captured":
        return {"ok": True}
    ent = event["payload"]["payment"]["entity"]
    rid = (ent.get("notes") or {}).get("report_id")
    if not rid:
        return {"ok": True}
    eid = payments.event_id_of(event)
    pay_phone = ent.get("contact") or ""       # Razorpay's PAYMENT contact
    pay_email = ent.get("email") or ""
    conn = db_v2.get_conn()
    try:
        # A payment row needs a user (NOT NULL). The popup normally attached one at
        # order; only for an orphan with no user do we attach from the Razorpay
        # contact so capture can record. Delivery still goes to the popup number ONLY.
        urec = db_v2.get_report(conn, rid)
        if not urec:
            return {"ok": True}
        if _is_mulank_report(urec):          # verified by /api/mulank/webhook, never by notes.report_id
            logger.warning("[webhook] ignored a payment event for a Mulank report")
            return {"ok": True}
        bad = _market_payment_problem(conn, rid, urec, account=account, status=ent.get("status"), amount=ent.get("amount"),
                                      currency=ent.get("currency"), order_id=ent.get("order_id"))
        if bad:                              # 200 so Razorpay does not retry forever; the reason is logged for the owner
            logger.error("[webhook:%s] payment %s NOT applied to %s: %s", account, ent.get("id"), rid, bad)
            return {"ok": True}
        if urec.get("product") in _PAYMENT_GUARDED_PRICES:
            bad = _paid_product_problem(conn, rid, product=urec.get("product"), status=ent.get("status"), amount=ent.get("amount"),
                                        currency=ent.get("currency"), order_id=ent.get("order_id"))
            if bad:                          # 200 so Razorpay does not retry forever; the reason is logged for the owner
                logger.error("[webhook] %s payment %s NOT applied to %s: %s", urec.get("product"), ent.get("id"), rid, bad)
                return {"ok": True}
        # Delivery number = the popup user attached at ORDER. Read it BEFORE any orphan
        # fallback, so a Razorpay-sourced user can NEVER leak into WhatsApp delivery (§1).
        popup_phone = reports_v2.user_phone(conn, urec.get("user_id"))
        if not urec.get("user_id") and pay_phone:
            # Orphan (missed popup): attach from the Razorpay contact ONLY so the payment
            # row can be written (user_id NOT NULL). This number is NOT used for delivery.
            try:
                reports_v2.attach_user(conn, rid, pay_phone, pay_email)
            except Exception as e:
                logger.error("[webhook] attach fallback failed for %s: %s", rid, e)
        # ONE call folds both idempotency guards: webhook_events event-id dedup
        # (repeat webhook = no-op) AND the atomic report claim (webhook-vs-verify
        # race -> exactly one deliverer). Returns True only for that one caller.
        should_deliver = payments_v2.capture_payment(
            conn, report_id=rid, amount_paise=int(ent.get("amount") or 0),
            razorpay_order_id=ent.get("order_id"), razorpay_payment_id=ent.get("id"),
            event_id=eid, event_type=event.get("event", "payment.captured"),
            method=ent.get("method"),
            upi_vpa=(ent.get("vpa") or (ent.get("upi") or {}).get("vpa")),
            payment_email=pay_email, payment_contact=pay_phone,
            currency=(ent.get("currency") or "INR"))
        conn.commit()
    finally:
        conn.close()
    if should_deliver:
        _deliver_paid_report(rid, popup_phone=popup_phone, pay_phone=pay_phone,
                             pay_email=pay_email, background=background_tasks)
    return {"ok": True}


@app.post("/api/verify")
def verify_payment(body: dict, background_tasks: BackgroundTasks):
    """Client-side fallback: after Razorpay checkout succeeds, the handler sends
    payment_id + order_id + signature here. We verify the HMAC and mark paid.
    The webhook remains the primary path, but this ensures payment goes through
    even if the webhook is delayed or misconfigured."""
    pid = (body.get("razorpay_payment_id") or "").strip()
    oid = (body.get("razorpay_order_id") or "").strip()
    sig = (body.get("razorpay_signature") or "").strip()
    if not (pid and oid and sig):
        raise HTTPException(400, "missing payment fields")
    # Which Razorpay account signed this: the order's payment row says (USD = international). An order we
    # don't know is checked against the India secret, exactly as before, and then 404s below.
    conn = db_v2.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT currency FROM payments WHERE razorpay_order_id=%s "
                        "ORDER BY created_at DESC LIMIT 1", (oid,))
            crow = cur.fetchone()
    finally:
        conn.close()
    account = markets.account_for_currency(crow[0] if crow else "INR")
    secret = _rzp_key_secret(account)[1]
    if not secret:
        raise HTTPException(503, "payment not configured")
    expected = hmac.new(secret.encode(),
                        f"{oid}|{pid}".encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        raise HTTPException(400, "invalid signature")
    conn = db_v2.get_conn()
    try:
        # v2: the order id lives on the payment row now (record_order), not on
        # reports — find the report through it.
        with conn.cursor() as cur:
            cur.execute("SELECT report_id FROM payments WHERE razorpay_order_id=%s "
                        "ORDER BY created_at DESC LIMIT 1", (oid,))
            prow = cur.fetchone()
        if not prow:
            raise HTTPException(404, "order not found")
        rid = prow[0]
        if _is_mulank_report(db_v2.get_report(conn, rid)):   # Mulank orders settle via /api/mulank/verify
            raise HTTPException(404, "order not found")
        _vrep = db_v2.get_report(conn, rid) or {}
        guarded_product = _vrep.get("product") if _vrep.get("product") in _PAYMENT_GUARDED_PRICES else None
        # Delivery number = the order-popup user on the report (never Razorpay's
        # contact, §1). The report always has one here (record_order attached it).
        popup_phone = reports_v2.user_phone(conn, (db_v2.get_report(conn, rid) or {}).get("user_id"))
        # Fetch the payment entity for the contact/email/amount typed at checkout.
        # That contact is the PAYMENT number; delivery uses the popup number only.
        pay_phone = body.get("phone") or ""
        pay_email = ""
        amount_paise = 0
        ent = None
        try:
            ent = _rzp_for(account).payment.fetch(pid)
            pay_phone = ent.get("contact") or pay_phone
            pay_email = ent.get("email") or ""
            amount_paise = int(ent.get("amount") or 0)
        except Exception as e:
            logger.error("[verify] payment fetch failed for %s: %s", pid, e)
        if markets.market_of(_vrep) == markets.US or account == markets.INTL_ACCOUNT:
            # /us/ report or international order: never guess. Fetched, captured, exact USD price, our USD order.
            if ent is None:
                raise HTTPException(502, "payment check failed")
            bad = _market_payment_problem(conn, rid, _vrep, account=account, status=ent.get("status"),
                                          amount=ent.get("amount"), currency=ent.get("currency"), order_id=oid)
            if bad == "not_captured":
                return {"ok": False, "status": "pending"}
            if bad:
                logger.error("[verify:%s] payment %s NOT applied to %s: %s", account, pid, rid, bad)
                raise HTTPException(409, "payment mismatch")
        if guarded_product:                   # never guess for these products: fetched, captured, the exact server price in INR, and our order
            if ent is None:
                raise HTTPException(502, "payment check failed")
            bad = _paid_product_problem(conn, rid, product=guarded_product, status=ent.get("status"), amount=ent.get("amount"),
                                        currency=ent.get("currency"), order_id=oid)
            if bad == "not_captured":
                return {"ok": False, "status": "pending"}
            if bad:
                logger.error("[verify] %s payment %s NOT applied to %s: %s", guarded_product, pid, rid, bad)
                raise HTTPException(409, "payment mismatch")
        # capture_payment is the idempotency gate. event_id=None here, so the atomic
        # report claim IS the gate (matching the old verify path, which had no event
        # dedup) — deliver only if this call is the one that flips the report to paid.
        should_deliver = payments_v2.capture_payment(
            conn, report_id=rid, amount_paise=amount_paise, razorpay_order_id=oid,
            razorpay_payment_id=pid, event_id=None, event_type="verify",
            payment_email=pay_email, payment_contact=pay_phone,
            currency=((ent or {}).get("currency") or ("USD" if account == markets.INTL_ACCOUNT else "INR")))
        conn.commit()
    finally:
        conn.close()
    if should_deliver:
        _deliver_paid_report(rid, popup_phone=popup_phone, pay_phone=pay_phone,
                             pay_email=pay_email, background=background_tasks)
    return {"ok": True, "report_id": rid}


# ---------------------------------------------------------------- recovery net
# "No paid customer is ever left without their report." If a browser closes
# mid-payment AND the Razorpay webhook is missed, the report is never delivered
# (an "orphaned payment"). This backstop does not depend on the webhook: a
# lightweight in-process poll (and the admin /api/reconcile sweep) asks Razorpay
# which unpaid-in-our-DB reports were actually captured and runs the SAME
# delivery the webhook does. Idempotency is airtight because a report is
# delivered ONLY by the caller that atomically flips paid 0->1
# (payments.claim_paid), so neither the webhook nor two overlapping poll cycles
# can double-deliver.
RECONCILE_INTERVAL_SEC = int(os.getenv("RECONCILE_INTERVAL_SEC", "300"))
_reconcile_lock = threading.Lock()      # guards against overlapping poll cycles
_reconcile_thread_started = False


def _find_recoverable_v2(conn, limit: int = 200) -> list:
    """v2 recovery scan: reports still unpaid in our DB that carry a Razorpay order,
    cross-checked against Razorpay for a captured payment (a missed webhook / tab
    closed mid-payment). Returns candidate dicts {rid, order_id, payment_id, contact,
    email, amount, currency, account}. The order id lives on the payment row now (not
    reports). Each order is asked about on the account that created it (the row's
    currency: USD = international). Empty when Razorpay is unconfigured."""
    clients = {acct: payments.client_for(acct) for acct in markets.ACCOUNTS}
    if not any(clients.values()):
        return []
    with conn.cursor() as cur:
        cur.execute("SELECT r.id, p.razorpay_order_id, p.currency FROM reports r "
                    "JOIN payments p ON p.report_id = r.id "
                    "WHERE r.status <> 'paid' AND p.razorpay_order_id IS NOT NULL "
                    "ORDER BY r.created_at DESC LIMIT %s", (limit,))
        rows = cur.fetchall()
    out = []
    for rid, order_id, currency in rows:
        account = markets.account_for_currency(currency)
        client = clients.get(account)
        if client is None:
            continue                         # that account's keys are not set: nothing to ask
        try:
            pays = client.order.payments(order_id)
            captured = [p for p in pays.get("items", []) if p.get("status") == "captured"]
            if captured:
                pay = captured[0]
                out.append({"rid": rid, "order_id": order_id, "payment_id": pay.get("id"),
                            "contact": pay.get("contact") or "", "email": pay.get("email") or "",
                            "amount": pay.get("amount"), "currency": pay.get("currency") or currency or "INR",
                            "account": account})
        except Exception:
            continue
    return out


def _reconcile_and_deliver(limit: int = 200) -> dict:
    """The webhook-independent backstop. Find reports Razorpay reports as captured but
    still unpaid in our DB, and for each: capture_payment is the single idempotency
    gate (deliver only if THIS cycle flips it to paid), then run the SAME shared
    delivery. Safe no-op when Razorpay is unconfigured; skips cleanly if another cycle
    is already running. Callable synchronously (poll thread or admin)."""
    if not payments.configured():
        return {"checked": 0, "recovered": 0, "note": "razorpay not configured"}
    if not _reconcile_lock.acquire(blocking=False):
        return {"checked": 0, "recovered": 0, "note": "already running"}
    conn = db_v2.get_conn()
    try:
        candidates = _find_recoverable_v2(conn, limit)
        recovered = 0
        for cand in candidates:
            rid = cand["rid"]
            urec = db_v2.get_report(conn, rid)
            if not urec or _is_mulank_report(urec):
                continue
            bad = _market_payment_problem(conn, rid, urec, account=cand.get("account", markets.INDIA_ACCOUNT),
                                          status="captured", amount=cand.get("amount"),
                                          currency=cand.get("currency", "INR"), order_id=cand["order_id"])
            if bad:
                logger.error("[reconcile] payment %s NOT applied to %s: %s", cand.get("payment_id"), rid, bad)
                continue
            # Delivery number = the order-popup user, read BEFORE any orphan fallback,
            # so Razorpay's contact can never leak into WhatsApp delivery (§1).
            popup_phone = reports_v2.user_phone(conn, urec.get("user_id"))
            # A payment needs a user (NOT NULL); attach from the Razorpay contact ONLY
            # so the payment row can be written — NOT used for delivery.
            if not urec.get("user_id") and cand["contact"]:
                try:
                    reports_v2.attach_user(conn, rid, cand["contact"], cand["email"])
                except Exception as e:
                    logger.error("[reconcile] attach fallback failed for %s: %s", rid, e)
            should_deliver = payments_v2.capture_payment(
                conn, report_id=rid, amount_paise=int(cand.get("amount") or 0),
                razorpay_order_id=cand["order_id"], razorpay_payment_id=cand["payment_id"],
                event_id=None, event_type="reconcile",
                payment_email=cand["email"], payment_contact=cand["contact"],
                currency=cand.get("currency", "INR"))
            conn.commit()
            if should_deliver:
                try:
                    _deliver_paid_report(rid, popup_phone=popup_phone,
                                         pay_phone=cand["contact"],
                                         pay_email=cand["email"], background=None)
                except Exception as e:
                    logger.error("[reconcile] delivery failed for %s: %s", rid, e)
                recovered += 1
        return {"checked": len(candidates), "recovered": recovered}
    finally:
        conn.close()
        _reconcile_lock.release()


def _reconcile_loop():
    """Daemon loop: sweep every RECONCILE_INTERVAL_SEC, never crashing the app."""
    while True:
        try:
            _reconcile_and_deliver()
        except Exception as e:            # a bug here must not kill the backstop
            logger.error("[reconcile] poll cycle error: %s", e)
        time.sleep(max(RECONCILE_INTERVAL_SEC, 1))


@app.on_event("startup")
def _start_reconcile_poll():
    """Start the in-process recovery poll once at boot. Single-instance EB
    deployment, so an in-process daemon thread is the right tool. No-op cleanly
    when Razorpay is unconfigured or the thread is already running."""
    global _reconcile_thread_started
    if _reconcile_thread_started:
        return
    if not payments.configured():
        logger.info("[reconcile] razorpay not configured — recovery poll disabled")
        return
    _reconcile_thread_started = True
    threading.Thread(target=_reconcile_loop, name="reconcile-poll",
                     daemon=True).start()
    logger.info("[reconcile] recovery poll started (every %ss)", RECONCILE_INTERVAL_SEC)


# --- WhatsApp follow-ups: abandoned checkout and abandoned lead (winback.py, docs/whatsapp-followups.md) ---
# The timer needs WINBACK_ENABLED=1 plus the flow's campaign name (AISENSY_CHECKOUT_CAMPAIGN /
# AISENSY_LEAD_CAMPAIGN). With only the names set, the admin test send works and no customer is messaged.
def _followup_on(flow) -> bool:
    return (os.getenv("WINBACK_ENABLED") or "").strip() == "1" and whatsapp_sender.followup_ready(flow)


_winback_started = False
_winback_table_ok = False


def _winback_conn():
    """Connection with the message_log table in place (checked once per process)."""
    global _winback_table_ok
    conn = db_v2.get_conn()
    try:
        if not _winback_table_ok:
            winback.ensure_table(conn)
            _winback_table_ok = True
    except Exception:
        conn.close()
        raise
    return conn


def _winback_run_once():
    from dashboard import store as _store
    team_phones, team_emails = _store.team_sets(db)   # raises if unreadable => this run is skipped (never risk messaging the team)
    conn = _winback_conn()
    try:
        for flow in winback.FLOWS:                    # checkout first
            if not _followup_on(flow):
                continue
            n = winback.run_once(conn, flow, functools.partial(whatsapp_sender.send_followup, flow),
                                 team_phones=team_phones, team_emails=team_emails)
            (logger.warning if n["capped"] or n["failed"] else logger.info)("[winback] %s", n)
    finally:
        conn.close()


def _winback_loop():
    """Wake every 30s; run once per 15-minute slot (claim() makes a rerun harmless; a slot a restart
    missed is not caught up: only the newest slot is ever messaged)."""
    last = None
    while True:
        try:
            slot = winback.window_end(datetime.utcnow())
            if slot != last:
                _winback_run_once()
                last = slot                   # only after success: an error retries inside the same slot
        except Exception as e:
            logger.error("[winback] cycle error: %s", e)
        time.sleep(30)


@app.on_event("startup")
def _start_winback():
    global _winback_started
    if _winback_started:
        return
    on = [f for f in winback.FLOWS if _followup_on(f)]
    if not on:
        logger.info("[winback] off (needs WINBACK_ENABLED=1 and a campaign name)")
        return
    _winback_started = True
    threading.Thread(target=_winback_loop, name="winback", daemon=True).start()
    logger.info("[winback] started: %s", on)


@app.get("/api/admin/followups")
def followups_dry_run(key: str = ""):
    """Admin dry run: who the next run would message, numbers masked, plus failures. Sends nothing."""
    if not _valid_admin_key(key):
        raise HTTPException(403, "forbidden")
    from dashboard import store as _store
    team_phones, team_emails = _store.team_sets(db)
    conn = _winback_conn()
    try:
        now, utc_now = winback.db_times(conn)
        flows = {}
        for flow in winback.FLOWS:
            people, skipped, capped = winback.targets(conn, flow, now, team_phones=team_phones, team_emails=team_emails)
            flows[flow] = {"on": _followup_on(flow), "would_message": len(people),
                           "team_or_test_skipped": skipped, "more_waiting": capped,
                           "people": [{"phone": winback.mask(c["phone"]), "product": c["product"],
                                       "page": c["variant"], "at": str(c["created_at"])} for c in people]}
        return JSONResponse({"dry_run": True, "quiet_hours_now": winback.is_quiet(utc_now), "flows": flows,
                             "totals": winback.totals(conn), "problems": winback.recent_problems(conn)},
                            headers={"Cache-Control": "no-store"})
    finally:
        conn.close()


@app.post("/api/admin/followups/test")
def followups_test_send(key: str = "", flow: str = "", last4: str = ""):
    """Admin: one REAL message with sample values, only to a number on the dashboard Team list. It is
    picked by its last 4 digits, so no full phone number lands in the web server's access log."""
    if not _valid_admin_key(key):
        raise HTTPException(403, "forbidden")
    flow = {"checkout": winback.CHECKOUT, "lead": winback.LEAD}.get(flow)
    if not flow:
        raise HTTPException(400, "flow must be checkout or lead")
    from dashboard import store as _store
    match = [p for p in _store.team_sets(db)[0] if len(p) == 10 and len(last4) == 4 and p.endswith(last4)]
    if len(match) != 1:
        raise HTTPException(400, "last4 must match exactly one 10-digit number on the dashboard Team list")
    digits = match[0]
    try:
        msg_id = whatsapp_sender.send_followup(flow, "91" + digits, ["Test", "Life Blueprint"], "en/life-blueprint", rid="test")
    except winback.SendError as e:
        return JSONResponse({"sent": False, "reason": e.detail}, status_code=502)
    return {"sent": True, "to": winback.mask(digits), "id": msg_id}


@app.post("/api/reconcile")
def reconcile_admin(key: str = ""):
    """Admin: force a deliver-capable recovery sweep. Registered here (before
    extensions.install) so it SHADOWS the older non-delivering /api/reconcile in
    extensions.py — Starlette serves the first matching route. Gated by STATS_KEY."""
    if not _valid_admin_key(key):
        raise HTTPException(403, "forbidden")
    return _reconcile_and_deliver()


@app.get("/api/pdf_health", include_in_schema=False)
def pdf_health(key: str = ""):
    """Diagnostic: is the PDF-maker (headless Chrome) working ON THIS INSTANCE?

    The report PDF is what the report page and email serve; when it
    can't be produced/served the download fails. This renders a tiny test
    page and reports the resolved browser binary, timing and any error, so the
    live PDF pipeline's health is visible from a URL — no SSH needed. A
    load-balanced env serves a RANDOM instance per call, so hit it a few times to
    sample every instance. Gated by STATS_KEY."""
    if not _valid_admin_key(key):
        raise HTTPException(403, "forbidden")
    import platform, socket, time
    out = {
        "host": socket.gethostname(),
        "arch": platform.machine(),
        "browsers_path": os.getenv("PLAYWRIGHT_BROWSERS_PATH", ""),
        "chrome_bin": pdfgen.chrome_bin(),
        "render_ok": False,
    }
    if not out["chrome_bin"]:
        out["error"] = ("no chrome binary found on this instance — the PDF-maker "
                        "is not installed here (check that .ebextensions/"
                        "02_chromium.config ran; ls $PLAYWRIGHT_BROWSERS_PATH)")
        return out
    t0 = time.monotonic()
    try:
        data = pdfgen.generate(
            "<!doctype html><html><body style='font-family:sans-serif'>"
            "<h1>Axtroshastra PDF health check</h1></body></html>")
        out["render_ms"] = int((time.monotonic() - t0) * 1000)
        out["pdf_bytes"] = len(data) if data else 0
        out["render_ok"] = bool(data and data[:4] == b"%PDF")
        if not out["render_ok"]:
            out["error"] = "chrome is present but the render produced no valid PDF"
    except Exception as e:
        out["render_ms"] = int((time.monotonic() - t0) * 1000)
        out["error"] = f"{type(e).__name__}: {e}"
    return out


def _refresh_current_period(payload: dict) -> dict:
    """Recompute the time-dependent \"current period\" (current MD/AD + end date)
    from stored birth data so it is accurate as of *now*, not frozen at the time
    the report was created. No-op if birth data is missing (e.g. milan)."""
    birth = (payload.get("meta") or {}).get("_birth")
    if not birth or payload.get("product") in ("diwali", "annual_report"):   # fixed as_of, month-free teaser
        return payload
    try:
        from engine import compute_chart, current_period
        local = datetime.fromisoformat(f"{birth['dob']}T{birth['tob']}:00")
        dt_utc = local - timedelta(hours=birth["tz"])
        ch = compute_chart(dt_utc, birth["lat"], birth["lon"])
        cp = current_period(ch["grahas"]["Moon"].lon, dt_utc)
        if cp["md"] and cp["ad"]:
            payload.setdefault("teaser", {})["current_dasha"] = (
                f"{cp['md']} Mahadasha \u2014 {cp['ad']} Antardasha")
            payload["teaser"]["dasha_till"] = cp["ad_end"].strftime("%b %Y")
            payload["current_period"] = {"md": cp["md"], "ad": cp["ad"],
                                         "ad_end": cp["ad_end"].strftime("%Y-%m-%d")}
    except Exception as e:
        logger.error("current-period refresh failed: %s", e)
    return payload


@app.get("/api/report/{rid}")
def get_report_api(rid: str):
    rec = get_report(rid)
    if not rec: raise HTTPException(404, "report not found")
    payload = _refresh_current_period(rec["payload"])
    if not rec["paid"]:
        # `who` = first name + DOB only, so a win-back link (?rid=) can redraw the preview cover. No phone/email/place.
        meta = payload.get("meta") or {}
        dob = str((meta.get("_birth") or {}).get("dob") or "")
        who = {"name": ((meta.get("name") or "").split() or [""])[0],          # free text: the page must show it as text
               "dob": dob if re.fullmatch(r"\d{4}-\d{2}-\d{2}", dob) else ""}  # a plain date or nothing
        return {"paid": False, "teaser": payload["teaser"], "who": who, "product": rec.get("product") or ""}
    account = None
    try:                                 # saved mobile + email, shown post-payment
        account = users.get_user_for_report(db, rid)
    except Exception as e:
        logger.error("[users] account lookup failed for %s: %s", rid, e)
    return {"paid": True, "report": payload, "account": account}


def _fmt_mobile(m: str) -> str:
    """Display '+919599827297' as '+91 95998 27297'; raw fallback for anything else."""
    if m and m.startswith("+91") and len(m) == 13 and m[3:].isdigit():
        d = m[3:]
        return f"+91 {d[:5]} {d[5:]}"
    return m


# --- one-tap PDF download wiring (all report templates) -------------------
# Every report's "Download PDF" anchor is `onclick="window.print();return false;"`.
# _wire_pdf_download() swaps that for axPdfDl(): fetch /report/{rid}/pdf ->
# blob -> a[download] (file saves, USER STAYS ON THE PAGE). If the endpoint
# 503s (Chrome unavailable), a toaster explains and the print dialog opens as
# the fallback — which still yields the browser-quality PDF (owner-approved).
_AXDL_SNIPPET = """<style>@media print{.ax-toast{display:none!important}}</style><script>
function axToastPdf(msg){var t=document.createElement('div');t.setAttribute('role','status');t.className='ax-toast';
t.style.cssText='position:fixed;left:50%;top:14px;transform:translateX(-50%) translateY(-24px);z-index:99999;background:#151C39;color:#F3EFE4;border:1px solid #E4B04A;border-radius:12px;padding:12px 16px;font:600 13.5px/1.45 system-ui,sans-serif;max-width:92vw;width:430px;box-shadow:0 10px 30px rgba(0,0,0,.35);opacity:0;transition:opacity .3s ease,transform .3s ease';
t.textContent=msg;document.body.appendChild(t);
requestAnimationFrame(function(){t.style.opacity='1';t.style.transform='translateX(-50%) translateY(0)';});
setTimeout(function(){t.style.opacity='0';t.style.transform='translateX(-50%) translateY(-24px)';
setTimeout(function(){if(t.parentNode)t.parentNode.removeChild(t);},320);},3200);}
function axPdfDl(ev){if(ev&&ev.preventDefault)ev.preventDefault();
if(window.axInApp&&window.axInApp()){var pu=location.pathname.replace(/\\/+$/,'')+'/pdf';
window.open(pu,'_blank');
axToastPdf('Opening your PDF\\u2026 use the in-app menu to save or share it \\u2014 or open this page in your browser for a direct download.');
return false;}
var b=ev&&ev.currentTarget;if(b)b.style.opacity='.55';
function done(){if(b)b.style.opacity='';}
function attempt(retriesLeft){
fetch(location.pathname.replace(/\\/+$/,'')+'/pdf').then(function(r){
if(!r.ok||((r.headers.get('Content-Type')||'').indexOf('pdf')<0))throw 0;
var m=(r.headers.get('Content-Disposition')||'').match(/filename="([^"]+)"/);
return r.blob().then(function(bl){var u=URL.createObjectURL(bl);
var a=document.createElement('a');a.href=u;a.download=m?m[1]:'Axtroshastra_Report.pdf';
document.body.appendChild(a);a.click();
setTimeout(function(){URL.revokeObjectURL(u);if(a.parentNode)a.parentNode.removeChild(a);},4000);
axToastPdf('PDF downloaded \\u2713 check your Downloads / Files app.');done();});
}).catch(function(){
if(retriesLeft>0){axToastPdf('Preparing your PDF \\u2014 one moment\\u2026');
setTimeout(function(){attempt(retriesLeft-1);},3000);return;}
done();
axToastPdf('Preparing your PDF \\u2014 choose "Save as PDF" in the window that opens, or grab it from WhatsApp: we\\u2019ve sent it there too.');
setTimeout(function(){window.print();},1700);});
}
attempt(1);
return false;}
</script>"""


# Devanagari twins for the user-visible toast strings inside _AXDL_SNIPPET.
# The chrome is injected AFTER shaadi_hi/milan_hi.localize runs, so any English
# it carries would ship untranslated on a Hindi report — swap it here instead.
_AXDL_HI = [
    ("Opening your PDF\\u2026 use the in-app menu to save or share it \\u2014 "
     "or open this page in your browser for a direct download.",
     "आपकी PDF खुल रही है\\u2026 इसे सेव या शेयर करने के लिए इन-ऐप मेनू का उपयोग करें \\u2014 "
     "या सीधे डाउनलोड के लिए इस पेज को अपने ब्राउज़र में खोलें।"),
    ("PDF downloaded \\u2713 check your Downloads / Files app.",
     "PDF डाउनलोड हो गई \\u2713 अपने Downloads / Files ऐप में देखें।"),
    ("Preparing your PDF \\u2014 one moment\\u2026",
     "आपकी PDF तैयार हो रही है \\u2014 बस एक पल\\u2026"),
    ('Preparing your PDF \\u2014 choose "Save as PDF" in the window that opens, '
     'or grab it from WhatsApp: we\\u2019ve sent it there too.',
     'आपकी PDF तैयार हो रही है \\u2014 खुलने वाली विंडो में "Save as PDF" चुनें, '
     'या WhatsApp से ले लीजिए: हमने वहाँ भी भेज दी है।'),
]


def _wire_pdf_download(html: str, lang: str = "en") -> str:
    """Swap print-dialog PDF buttons for the one-tap download (never raises)."""
    try:
        if "window.print();return false;" not in html:
            return html
        html = html.replace("window.print();return false;", "return axPdfDl(event);")
        snip = _AXDL_SNIPPET
        if lang == "hi":
            for en, hi in _AXDL_HI:
                snip = snip.replace(en, hi)
        if "</body>" in html:
            return html.replace("</body>", snip + "</body>", 1)
        return html + snip
    except Exception:
        return html


# Account-created toast (once per report, localStorage-guarded) + best-effort
# back-button redirect to /account (once per tab session, no loops — the
# visible hamburger nav is the primary navigation; this is a supplement).
_REPORT_NAV_SNIPPET = """<script>
(function(){
  var rid="__RID__", hasAcct=("__HASACCT__"==="1");
  try{
    if(hasAcct && !localStorage.getItem('axs_acct_toast_'+rid)){
      localStorage.setItem('axs_acct_toast_'+rid,'1');
      var t=document.createElement('div');t.setAttribute('role','status');t.className='ax-toast';
      t.style.cssText='position:fixed;left:50%;top:14px;transform:translateX(-50%) translateY(-24px);z-index:99999;background:#151C39;color:#F3EFE4;border:1px solid #E4B04A;border-radius:12px;padding:12px 16px;font:600 13.5px/1.5 system-ui,sans-serif;max-width:92vw;width:450px;box-shadow:0 10px 30px rgba(0,0,0,.35);opacity:0;transition:opacity .3s ease,transform .3s ease';
      t.innerHTML='\\u2705 Account created \\u2014 login anytime with your mobile number. <a href="/login?next=%2Faccount" style="color:#E4B04A;font-weight:700;text-decoration:none">Log in \\u2192</a>';
      document.body.appendChild(t);
      requestAnimationFrame(function(){t.style.opacity='1';t.style.transform='translateX(-50%) translateY(0)';});
      setTimeout(function(){t.style.opacity='0';t.style.transform='translateX(-50%) translateY(-24px)';
        setTimeout(function(){if(t.parentNode)t.parentNode.removeChild(t);},320);},3500);
    }
  }catch(e){}
  try{
    // In-page cross-links ("See your chart ->", etc.): scroll smoothly instead
    // of a hash navigation. A hash push interacts with the back-to-account trap
    // below and was bouncing these links to the login page. Harmless for reports
    // that have no .xlink anchors.
    document.addEventListener('click',function(e){
      var a=(e.target&&e.target.closest)?e.target.closest('a.xlink'):null;
      if(!a)return;
      var href=a.getAttribute('href')||'';
      if(href.charAt(0)!=='#')return;
      var t=document.getElementById(href.slice(1));
      if(t){e.preventDefault();t.scrollIntoView({behavior:'smooth',block:'start'});}
    });
  }catch(e){}
  try{
    if(!sessionStorage.getItem('axs_back_'+rid)){
      sessionStorage.setItem('axs_back_'+rid,'1');
      history.pushState({axs:1},'',location.href);
      window.addEventListener('popstate',function h(){
        window.removeEventListener('popstate',h);
        location.replace('/account');
      });
    }
  }catch(e){}
})();
</script>"""


# Devanagari account-created toast (see _REPORT_NAV_SNIPPET). "Log in" keeps its
# arrow; the link target is unchanged.
_ACCT_TOAST_EN = ('\\u2705 Account created \\u2014 login anytime with your mobile number. '
                  '<a href="/login?next=%2Faccount" style="color:#E4B04A;font-weight:700;'
                  'text-decoration:none">Log in \\u2192</a>')
_ACCT_TOAST_HI = ('\\u2705 अकाउंट बन गया \\u2014 अपने मोबाइल नंबर से कभी भी लॉगिन करें। '
                  '<a href="/login?next=%2Faccount" style="color:#E4B04A;font-weight:700;'
                  'text-decoration:none">लॉगिन \\u2192</a>')


# --- in-app browser (Instagram / FB / TikTok / …) handling ----------------
# Reports are opened a lot from Instagram/Facebook links, which force a
# restricted WebView. There the blob-based PDF download silently fails and
# wa.me / external links throw "Page can't be loaded". This snippet:
#   * defines window.axInApp() -> the app name (or null) from the UA;
#   * on a match, shows a dismissible, on-brand "open in your browser" banner
#     with platform-aware steps (Android ⋮ menu / iOS ••• menu);
#   * exposes the direct /pdf link as a tappable fallback;
#   * wraps window.axShare so, when native share is unavailable in the WebView,
#     it copies the report link to the clipboard with a toast.
# The download button itself branches on axInApp() inside axPdfDl (see above):
# in-app it opens the direct /pdf URL in a new tab instead of the blob.
_INAPP_SNIPPET = """<script>
(function(){
window.axInApp=function(){var u=navigator.userAgent||'';
if(/Instagram/i.test(u))return'Instagram';
if(/FBAN|FBAV|FB_IAB|FBIOS/i.test(u))return'Facebook';
if(/Snapchat/i.test(u))return'Snapchat';
if(/musical_ly|BytedanceWebview|TikTok/i.test(u))return'TikTok';
if(/\\bLine\\//i.test(u))return'LINE';
if(/Twitter|TwitterAndroid/i.test(u))return'Twitter/X';
return null;};
var app=window.axInApp();if(!app)return;
var TX={head:'Open in your browser for the best experience',
introPre:'You\\u2019re viewing this inside ',
introPost:'. To download your PDF and open WhatsApp reliably:',
stepA:'Tap the \\u22ee menu (top-right), then choose \\u201cOpen in Chrome\\u201d / your browser.',
stepI:'Tap the \\u2022\\u2022\\u2022 (or browser) icon, then choose \\u201cOpen in browser\\u201d.',
pdflbl:'or open the PDF directly',
dismiss:'Dismiss',
copied:'Report link copied \\u2014 paste it into WhatsApp to share.'};
try{if(sessionStorage.getItem('axs_inapp_dismiss'))var _dismissed=1;}catch(e){}
if(!_dismissed){
var u=navigator.userAgent||'';var ios=/iPhone|iPad|iPod/i.test(u);
var steps=ios?TX.stepI:TX.stepA;
var pu=location.pathname.replace(/\\/+$/,'')+'/pdf';
var b=document.createElement('div');b.className='ax-inapp';b.setAttribute('role','region');
b.style.cssText='position:relative;z-index:9997;margin:10px 12px;padding:14px 16px 14px 18px;'+
'background:#FFF7E8;border:1px solid #E4B04A;border-left:5px solid #C93B2E;border-radius:12px;'+
'color:#3A2F1B;font:400 13.5px/1.5 -apple-system,BlinkMacSystemFont,\\'Segoe UI\\',Roboto,sans-serif;'+
'box-shadow:0 4px 14px rgba(21,28,57,.12);max-width:640px';
b.innerHTML='<div style="font-weight:800;color:#151C39;font-size:14.5px;margin:0 44px 4px 0">'+TX.head+'</div>'+
'<div style="margin-bottom:8px">'+TX.introPre+app+TX.introPost+' <b>'+steps+'</b></div>'+
'<a class="ax-inapp-pdf" href="'+pu+'" target="_blank" rel="noopener" '+
'style="color:#C93B2E;font-weight:700;text-decoration:none">'+TX.pdflbl+' \\u2192</a> '+
'<button type="button" class="ax-inapp-x" '+
'style="float:right;background:none;border:0;color:#7A6A4A;font-weight:700;cursor:pointer;'+
'font-size:12.5px;padding:2px 4px">'+TX.dismiss+'</button>';
var host=document.body;host.insertBefore(b,host.firstChild);
b.querySelector('.ax-inapp-x').onclick=function(){
try{sessionStorage.setItem('axs_inapp_dismiss','1');}catch(e){}
if(b.parentNode)b.parentNode.removeChild(b);};
}
var _origShare=window.axShare;
window.axShare=function(){
try{if(navigator.share&&_origShare)return _origShare.apply(this,arguments);}catch(e){}
var url=location.href;
if(navigator.clipboard&&navigator.clipboard.writeText){
navigator.clipboard.writeText(url).then(function(){
if(window.axToastPdf)axToastPdf(TX.copied);},function(){if(_origShare)_origShare();});
}else if(_origShare){_origShare();}
return false;};
})();
</script>"""


# Devanagari twins for the user-visible copy inside _INAPP_SNIPPET (injected
# after the shaadi_hi/milan_hi localizers run, so English here would ship
# untranslated on a Hindi report — swap it in Python instead).
_INAPP_HI = [
    ("Open in your browser for the best experience",
     "बेहतर अनुभव के लिए अपने ब्राउज़र में खोलें"),
    ("You\\u2019re viewing this inside ",
     "आप इसे "),
    (". To download your PDF and open WhatsApp reliably:",
     " ऐप में देख रहे हैं। PDF डाउनलोड करने और WhatsApp सही से खोलने के लिए:"),
    ("Tap the \\u22ee menu (top-right), then choose \\u201cOpen in Chrome\\u201d / your browser.",
     "ऊपर-दाईं ओर \\u22ee मेनू पर टैप करें, फिर \\u201cChrome में खोलें\\u201d / अपना ब्राउज़र चुनें।"),
    ("Tap the \\u2022\\u2022\\u2022 (or browser) icon, then choose \\u201cOpen in browser\\u201d.",
     "\\u2022\\u2022\\u2022 (या ब्राउज़र) आइकन पर टैप करें, फिर \\u201cब्राउज़र में खोलें\\u201d चुनें।"),
    ("or open the PDF directly",
     "या PDF सीधे खोलें"),
    ("dismiss:'Dismiss'",
     "dismiss:'बंद करें'"),
    ("Report link copied \\u2014 paste it into WhatsApp to share.",
     "रिपोर्ट लिंक कॉपी हो गया \\u2014 शेयर करने के लिए WhatsApp में पेस्ट करें।"),
]


def _wire_inapp(html: str, lang: str = "en") -> str:
    """Inject the in-app-browser banner + axShare fallback (never raises)."""
    try:
        snip = _INAPP_SNIPPET
        if lang == "hi":
            for en, hi in _INAPP_HI:
                snip = snip.replace(en, hi)
        if "</body>" in html:
            return html.replace("</body>", snip + "</body>", 1)
        return html + snip
    except Exception:
        return html


def _wire_report_chrome(html: str, rid: str, lang: str = "en") -> str:
    """Everything a served report page gets on top of the raw template:
    one-tap PDF button, hamburger nav, account toast and the back-button
    supplement. `lang` keeps this chrome in-language: it is injected AFTER the
    shaadi_hi/milan_hi localizers run, so English here would ship untranslated
    on a Hindi report. Never raises — worst case the raw page ships."""
    try:
        html = _inject_tracking(html)
        html = _wire_pdf_download(html, lang)
        html = _wire_inapp(html, lang)
        has_acct = False
        try:                            # toast fires only when an account exists
            u = users.get_user_for_report(db, rid)
            has_acct = bool(u and (u.get("mobile") or u.get("email")))
        except Exception as e:
            logger.error("[users] account lookup failed for %s: %s", rid, e)
        html = _inject_nav(html, lang)
        rdisclaim = _REPORT_DISCLAIMER_HI if lang == "hi" else _REPORT_DISCLAIMER_EN
        rdisclaim_wrapped = (
            '<style>.ax-report-disclaimer{margin-bottom:24px}</style>'
            '<div class="ax-report-disclaimer">' + rdisclaim + '</div>'
        )
        if "<!--ax:no-report-disclaimer-->" in html:      # Vastu Career: the owner dropped the shared legal box (its own pages carry the belief-system note)
            rdisclaim_wrapped = ""
        snip = (_REPORT_NAV_SNIPPET.replace("__RID__", rid)
                .replace("__HASACCT__", "1" if has_acct else "0"))
        if lang == "hi":
            snip = snip.replace(_ACCT_TOAST_EN, _ACCT_TOAST_HI)
        if "</body>" in html:
            html = html.replace("</body>", rdisclaim_wrapped + snip + "</body>", 1)
        else:
            html += rdisclaim_wrapped + snip
        return html
    except Exception as e:
        logger.error("[report] chrome wiring failed for %s: %s", rid, e)
        return html


# Diwali's card report carries no action buttons of its own: add the standard pair
# here (served page only — the PDF renders _render_for's HTML, without this bar).
# The print sentinel is swapped for axPdfDl() by _wire_pdf_download.
_DIWALI_ACTIONS = (
    '<style>.ax-dwbar{position:fixed;left:0;right:0;bottom:0;z-index:9000;display:flex;gap:10px;'
    'justify-content:center;padding:10px 16px calc(10px + env(safe-area-inset-bottom));'
    'background:rgba(21,28,57,.96)}.ax-dwbar a,.ax-dwbar button{flex:1;max-width:200px;border:0;'
    'border-radius:10px;padding:12px 14px;font:600 14px/1 system-ui,sans-serif;cursor:pointer;'
    'text-decoration:none;text-align:center}.ax-dwbar #ax-pdf{background:#E4B04A;color:#151C39}'
    '.ax-dwbar .ax-share{background:#25D366;color:#fff}body{padding-bottom:72px}'
    '@media print{.ax-dwbar{display:none!important}body{padding-bottom:0}}</style>'
    '<div class="ax-dwbar"><a id="ax-pdf" href="#" onclick="window.print();return false;">'
    'Download PDF</a><button class="ax-share" type="button" onclick="axShare()">'
    'Share on WhatsApp</button></div>'
    "<script>window.axShare=function(){var u=location.href,t='My Diwali report from Axtroshastra';"
    "if(navigator.share){navigator.share({title:'Axtroshastra',text:t,url:u}).catch(function(){});}"
    "else{window.open('https://wa.me/?text='+encodeURIComponent(t+' '+u),'_blank');}};</script>")


_ANNUAL_ACTIONS = _DIWALI_ACTIONS.replace("My Diwali report from Axtroshastra",
                                          "My Annual Report from Axtroshastra")
_CI_ACTIONS = {"en": _DIWALI_ACTIONS.replace("My Diwali report from Axtroshastra",
                                             "My Career Intelligence report from Axtroshastra")
               .replace("padding:12px 14px;font", "padding:12px 6px;white-space:nowrap;font")}
_CI_ACTIONS["hi"] = (_CI_ACTIONS["en"]
                     .replace("My Career Intelligence report from Axtroshastra", "Axtroshastra से मेरी करियर इंटेलिजेंस रिपोर्ट")
                     .replace("Download PDF", "PDF डाउनलोड करें").replace("Share on WhatsApp", "WhatsApp पर शेयर करें")
                     .replace("600 14px/1 ", "600 14px/1.4 Mukta,"))    # taller line: matras


def _add_diwali_actions(html: str, bar: str = _DIWALI_ACTIONS) -> str:
    if "</body>" in html:
        return html.replace("</body>", bar + "</body>", 1)
    return html + bar


@app.get("/report/{rid}.pdf", include_in_schema=False)
def report_pdf_dotext(rid: str):
    """Same file as /report/{rid}/pdf, reachable at a dot-extension address.
    WhatsApp media fields must end in a recognised file extension, so
    the approved delivery template points here instead of the folder-style
    route. Must be registered before /report/{rid} below — that route's
    plain {rid} converter matches any slash-free string including
    "xyz.pdf", so if it came first it would swallow this one and 404."""
    return report_pdf(rid)


@app.get("/report/{rid}", include_in_schema=False)
def report_page(rid: str, v2: int = 1):
    rec = get_report(rid)
    if not rec or not rec["paid"]:
        return HTMLResponse("<h3 style='font-family:sans-serif;padding:40px'>"
                            "Report not found ya payment pending hai. "
                            "<a href='/'>Wapas jaayein</a></h3>", status_code=404)
    if _is_mulank_report(rec):             # the shared renderer does not know Numerology: its own page serves it (and enforces paid)
        return RedirectResponse(f"/en/numerology/report/{rid}", status_code=302)
    payload = _refresh_current_period(rec["payload"])
    payload.setdefault("meta", {})["report_id"] = rid
    lang = "hi" if (payload.get("meta") or {}).get("lang") == "hi" else "en"
    if payload.get("product") == "milan" and v2 != 0:
        try:
            import milan_v2
            html = milan_v2.render_milan_v2(payload)
            if lang == "hi":
                import milan_hi
                html = milan_hi.localize(html)
            return HTMLResponse(_wire_report_chrome(html, rid, lang))
        except Exception as e:
            logger.error("[v2] render failed for %s: %s", rid, e)   # fall through to v1
    html = _render_for(payload.get("product", "marriage"), payload)
    if payload.get("product") == "diwali":
        html = _add_diwali_actions(html)
    elif payload.get("product") == "annual_report":
        html = _add_diwali_actions(html, _ANNUAL_ACTIONS)
    elif payload.get("product") in ("career_intelligence", "career_intelligence_v2"):
        html = _add_diwali_actions(html, _CI_ACTIONS[lang])
    return HTMLResponse(_wire_report_chrome(html, rid, lang))


@app.get("/report/{rid}/pdf", include_in_schema=False)
def report_pdf(rid: str):
    """Browser-quality PDF download. Serves the pre-generated cached file
    (created at payment); regenerates on demand if the cache is cold (fresh
    deploy). On failure returns 503 JSON — the report page's download button
    then shows a toaster and falls back to the print dialog (owner-approved:
    the print dialog still yields the beautiful PDF)."""
    rec = get_report(rid)
    if not rec or not rec["paid"]:
        raise HTTPException(404, "report not found")
    if _is_mulank_report(rec):             # Numerology's PDF is served (and cached) by its own route
        return RedirectResponse(f"/en/numerology/report/{rid}.pdf", status_code=302)
    payload = _refresh_current_period(rec["payload"])
    payload.setdefault("meta", {})["report_id"] = rid
    report_html = _full_report_html(payload)
    pdf = pdfgen.get_or_generate(rid, report_html)
    if not pdf:
        return JSONResponse({"error": "pdf_unavailable"}, status_code=503)
    # Chrome's --print-to-pdf drops the report's in-document jump-links; re-add
    # them so "See your chart ->" etc. work in the downloaded PDF (vyapar only
    # for now — it's the report that carries the .xlink cross-links). No-op &
    # safe for everything else.
    if payload.get("product") == "vyapar":
        try:
            import pdf_links
            pdf = pdf_links.add_internal_links(pdf, report_html)
        except Exception as e:
            logger.error("[pdf_links] inject failed for %s: %s", rid, e)
    meta = payload.get("meta", {})
    name = meta.get("name") or (f"{meta['p1']}_{meta['p2']}" if meta.get("p1") and meta.get("p2")
                                else "report")
    name = name.replace(" ", "_")[:40]
    # HTTP headers are latin-1 only, but a Hindi report's name can be Devanagari
    # (e.g. "आशा शर्मा"). Building the header with the raw name raised
    # UnicodeEncodeError -> 500 -> the browser fell back to the print dialog
    # (this was the real cause of "Hindi PDF only gives the fallback"). Emit an
    # ASCII-safe filename plus an RFC 5987 UTF-8 variant for modern browsers.
    from urllib.parse import quote as _urlquote
    ascii_name = name.encode("ascii", "ignore").decode("ascii").strip("_") or "Report"
    utf8_name = _urlquote(f"Axtroshastra_{name}.pdf")
    disposition = (f'attachment; filename="Axtroshastra_{ascii_name}.pdf"; '
                   f"filename*=UTF-8''{utf8_name}")
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": disposition,
                             "Cache-Control": "private, max-age=3600"})


if DEMO_MODE:                                    # never set DEMO_MODE=1 in production
    @app.post("/api/_demo_pay/{rid}")
    def demo_pay(rid: str, background_tasks: BackgroundTasks):
        if rid in _demo_reports:
            _demo_reports[rid]["paid"] = 1
            background_tasks.add_task(_generate_narrative_task, rid)
            return {"ok": True}
        conn = db_v2.get_conn()
        try:
            rec = db_v2.get_report(conn, rid)
            if not rec:
                raise HTTPException(404, "report not found")
            if _is_mulank_report(rec):                 # Numerology has its own checks: same eligibility rule, never a sale (see mulank_demo.py)
                import mulank_demo, mulank_routes
                out = mulank_demo.unlock(conn, rid)
                if not out.get("already_paid"):
                    mulank_routes.FULFIL(rid, background_tasks)    # renders and caches the PDF; sends no message and no Purchase for a demo unlock
                return out
            db_v2.set_report_paid(conn, rid)
            conn.commit()
        finally:
            conn.close()
        background_tasks.add_task(_generate_narrative_task, rid)
        return {"ok": True}



class MilanIn(BaseModel):
    p1_name: str; p1_dob: str; p1_tob: str | None = None; p1_place: str
    p2_name: str; p2_dob: str; p2_tob: str | None = None; p2_place: str
    p1_gender: str | None = None; p2_gender: str | None = None
    variant: str | None = None
    email: str | None = None
    whatsapp: str | None = None        # collected on the compatibility form itself
    captcha_token: str | None = None
    consent_ts: str | None = None      # ISO timestamp when Terms/Privacy was accepted
    consent_v: str | None = None       # policy version tag (e.g. "2026-09")

@app.post("/api/milan")
def create_milan(inp: MilanIn, request: Request, background_tasks: BackgroundTasks):
    if not captcha_ok(inp.captcha_token or "", ""):   # (#4)
        raise HTTPException(400, "captcha_failed")
    lat1, lon1, tz1 = geocode(inp.p1_place)
    lat2, lon2, tz2 = geocode(inp.p2_place)
    report = compute_milan(
        {"name": inp.p1_name, "dob": inp.p1_dob, "tob": inp.p1_tob,
         "tz": tz1, "lat": lat1, "lon": lon1, "gender": inp.p1_gender},
        {"name": inp.p2_name, "dob": inp.p2_dob, "tob": inp.p2_tob,
         "tz": tz2, "lat": lat2, "lon": lon2, "gender": inp.p2_gender})
    report["meta"]["variant"] = (inp.variant or "direct")[:64]
    if inp.consent_ts:
        report["meta"]["consent_ts"] = inp.consent_ts
        report["meta"]["consent_v"] = inp.consent_v or "2026-09"
    report["meta"]["lang"] = "hi" if (inp.variant or "").startswith("/hi/") else "en"
    if inp.email:
        report["meta"]["_email"] = inp.email             # (#7)
    rid = secrets.token_urlsafe(12)
    # v2 (Piece 5): store the report + BOTH people (self/partner). Milan collects the
    # WhatsApp number on the form, so the user (LEAD) is created here at submit; the
    # report is linked to that user immediately. No message is sent here.
    subjects = [
        {"role": "self", "name": inp.p1_name, "gender": inp.p1_gender,
         "dob": inp.p1_dob, "tob": inp.p1_tob, "birth_place": inp.p1_place,
         "birth_lat": lat1, "birth_lon": lon1, "birth_tz": tz1},
        {"role": "partner", "name": inp.p2_name, "gender": inp.p2_gender,
         "dob": inp.p2_dob, "tob": inp.p2_tob, "birth_place": inp.p2_place,
         "birth_lat": lat2, "birth_lon": lon2, "birth_tz": tz2},
    ]
    conn = db_v2.get_conn()
    try:
        uid = reports_v2.save_report(conn, rid, report, subjects, product="milan",
                                     phone=inp.whatsapp)
        _identify_visitor(conn, request, uid)   # milan attaches the user at submit
        conn.commit()
    finally:
        conn.close()
    background_tasks.add_task(_meta_capi_task, "ViewContent", rid, _capi_request_ctx(request))   # teaser shown
    return {"report_id": rid, "teaser": report["teaser"]}


@app.get("/static/{fname}", include_in_schema=False)
def static_file(fname: str):
    if not fname.replace("-", "").replace(".", "").replace("_", "").isalnum():
        raise HTTPException(404, "not found")
    path = os.path.join(BASE, "static", fname)
    if os.path.exists(path):
        # sample PDFs (vyapar-sample.pdf, career-intel-sample.pdf): download to the
        # device instead of opening inline in a new tab — a real "Download" button.
        if fname.lower().endswith(".pdf"):
            return FileResponse(path, media_type="application/pdf",
                                headers={"Content-Disposition": f'attachment; filename="{fname}"'})
        return FileResponse(path)
    raise HTTPException(404, "not found")


@app.get("/blog", include_in_schema=False)
def blog_index():
    # served through the nav injector so the hamburger shows on blog pages too
    return _serve_page_with_nav(os.path.join(BASE, "pages", "blog", "index.html"))


@app.get("/blog/{slug}", include_in_schema=False)
def blog_post(slug: str):
    if not slug.replace("-", "").isalnum():
        raise HTTPException(404, "not found")
    path = os.path.join(BASE, "pages", "blog", f"{slug}.html")
    if os.path.exists(path):
        return _serve_page_with_nav(path)
    raise HTTPException(404, "not found")


BLOG_SLUGS = ["shaadi-kab-hogi-marriage-timing", "manglik-dosha-cancellation",
              "kundli-milan-36-gun", "birth-time-nahi-pata-chandra-lagna",
              "vimshottari-dasha-life-phases"]

@app.get("/sitemap.xml", include_in_schema=False)
def sitemap():
    base_url = PUBLIC_BASE_URL or "https://www.axtroshastra.com"
    urls = ["/", "/en/marriage", "/hi/marriage", "/en/compatibility", "/hi/compatibility", "/en/life-blueprint", "/hi/life-blueprint", "/career",
            "/en/business-growth", "/hi/business-growth", "/en/career-growth", "/hi/career-growth",
            "/en/career-intelligence", "/hi/career-intelligence", "/en/numerology", "/en/iq-test", "/en/vastu-career", "/en/relationship-harmony-vastu", "/en/annual-report", "/blog",
            "/about", "/login", "/privacy", "/terms", "/en/celebrity-horoscope"
            ] + [f"/blog/{s}" for s in BLOG_SLUGS] + [
                f"/en/celebrity-horoscope/{s}-kundli" for s in CELEBRITY_SLUGS
            ]
    body = "".join(f"<url><loc>{base_url}{u}</loc></url>" for u in urls)
    return Response(content='<?xml version="1.0" encoding="UTF-8"?>'
                    f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{body}</urlset>',
                    media_type="application/xml")


@app.get("/robots.txt", include_in_schema=False)
def robots():
    base_url = PUBLIC_BASE_URL or "https://www.axtroshastra.com"
    return PlainTextResponse(f"User-agent: *\nAllow: /\nDisallow: /api/\nDisallow: /report/\nDisallow: /account\nSitemap: {base_url}/sitemap.xml")


@app.get("/ads.txt", include_in_schema=False)
def ads_txt():
    return PlainTextResponse("google.com, pub-4614208499737425, DIRECT, f08c47fec0942fa0")


@app.api_route("/.well-known/apple-developer-merchantid-domain-association", methods=["GET", "HEAD"], include_in_schema=False)
def apple_pay_domain_association():
    """Apple Pay domain verification for the international Razorpay account. The file comes from the Razorpay dashboard
    and must be served byte for byte on every domain that shows checkout, with no redirect. Public by design."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "apple-developer-merchantid-domain-association")
    with open(path, "rb") as f:
        return Response(f.read(), media_type="text/plain")


@app.get("/api/count")
def public_count():
    """Honest aggregate report count for the live counter. Hidden below 50."""
    with db() as c:
        n = c.execute("SELECT COUNT(*) FROM reports").fetchone()[0]
    return {"count": (n // 10) * 10 if n >= 50 else 0}


@app.get("/api/make_pass")
def make_pass(key: str = "", n: int = 5):
    """Generate one-time free-unlock tokens for the soft launch."""
    if not _valid_admin_key(key):
        raise HTTPException(403, "forbidden")
    n = max(1, min(n, 30))
    toks = []
    conn = db_v2.get_conn()
    try:
        with conn.cursor() as cur:
            for _ in range(n):
                t = secrets.token_urlsafe(8)
                cur.execute("INSERT INTO passes(token) VALUES(%s)", (t,))  # created_at defaults
                toks.append(t)
        conn.commit()
    finally:
        conn.close()
    base = PUBLIC_BASE_URL or ""
    return {"passes": toks,
            "example_links": [f"{base}/shaadi?pass={toks[0]}",
                              f"{base}/milan?pass={toks[0]}",
                              f"{base}/en/compatibility?pass={toks[0]}",
                              f"{base}/en/life-blueprint?pass={toks[0]}",
                              f"{base}/career?pass={toks[0]}"],
            "note": "Each token unlocks exactly ONE report, on any product page."}


def _backfill_narrative_task(rid: str):
    """Background per-report backfill: (re)generate the LLM narrative, store it,
    then invalidate + re-warm the cached PDF so downloads/WhatsApp attachments
    pick up the new prose. Never raises."""
    try:
        rec = get_report(rid)
        if not rec or not rec["paid"]:
            return
        narr = narrative.generate_narrative(rec["payload"])
        if not narr:
            logger.warning("[narrative] backfill produced no sections for %s", rid)
            return
        save_narrative(rid, narr)
        pdfgen.invalidate(rid)
        _pregenerate_pdf_task(rid)
    except Exception as e:
        logger.error("[narrative] backfill failed for %s: %s", rid, e)


@app.post("/api/backfill_narrative")
def backfill_narrative(background_tasks: BackgroundTasks, key: str = "",
                       rid: str = "", limit: int = 25):
    """Admin: (re)generate + save the LLM narrative for already-paid reports.

    Old Hindi marriage reports were paid while the 30s narrative timeout was
    silently failing, so they carry no narrative and render the English banks
    forever — generation only ever ran at payment time. This queues it again.

      ?rid=<id>   backfill exactly that paid report (any product/language)
      (no rid)    scan for paid marriage reports with meta.lang='hi' and no
                  stored narrative, oldest first, up to `limit`

    Each report is queued as a background task (a marriage generation can take
    ~3 minutes); the task stores the prose and invalidates + re-warms the cached
    PDF. Gated by STATS_KEY. Requires NARRATIVE_ENABLED=1 (+ API key) to have
    any effect — reported in the response so a no-op run is obvious."""
    if not _valid_admin_key(key):
        raise HTTPException(403, "forbidden")
    if rid:
        rec = get_report(rid)
        if not rec or not rec["paid"]:
            raise HTTPException(404, "report not found or unpaid")
        rids = [rid]
    else:
        # v2: lang + product are real columns; the narrative lives in report_data.
        conn = db_v2.get_conn()
        try:
            with conn.cursor() as c:
                c.execute(
                    "SELECT id FROM reports "
                    "WHERE status='paid' AND lang='hi' AND product='marriage' "
                    "AND JSON_EXTRACT(report_data,'$.narrative') IS NULL "
                    "ORDER BY created_at LIMIT %s", (int(limit),))
                rows = c.fetchall()
        finally:
            conn.close()
        rids = [r[0] for r in rows]
    for r in rids:
        background_tasks.add_task(_backfill_narrative_task, r)
    return {"queued": rids, "count": len(rids),
            "narrative_enabled": narrative.enabled()}


@app.get("/api/backfill_users")
def backfill_users(key: str = "", limit: int = 5000):
    """One-time (idempotent) admin action: create + link accounts for reports that
    were paid before the accounts code shipped — paid, with a phone on file, but no
    linked user. Safe to re-run. Gated by STATS_KEY."""
    if not _valid_admin_key(key):
        raise HTTPException(403, "forbidden")
    return users.backfill(db, limit)


@app.post("/api/resend_wa/{rid}")
def resend_whatsapp(rid: str, key: str = ""):
    """Admin: re-deliver the post-payment WhatsApp for an already-paid report
    (used when the original send failed — e.g. the missing-Chromium window or
    the milan webhook crash). Re-runs PDF pre-generation first so the message
    can attach the file. Gated by STATS_KEY."""
    if not _valid_admin_key(key):
        raise HTTPException(403, "forbidden")
    rec = get_report(rid)
    if not rec or not rec["paid"]:
        raise HTTPException(404, "report not found or unpaid")
    # Prefer the WhatsApp number typed in the pre-payment popup; fall back to
    # the Razorpay payment contact.
    phone = rec.get("user_phone") or ""   # never the Razorpay number
    if not phone:
        return {"ok": False, "error": "no_phone_on_report"}
    _pregenerate_pdf_task(rid)                     # sync: admin call, fine to wait
    if not send_whatsapp_report(phone, rid, _display_name(rec["payload"]),
                                rec["payload"].get("product", "marriage")):
        err = (whatsapp_sender.last_result().get("error") or "whatsapp_send_failed"
               if whatsapp_sender.aisensy_ready() else "no_whatsapp_sender_configured")
        return {"ok": False, "error": err, "pdf_cached": bool(pdfgen.get_cached(rid))}
    return {"ok": True, "pdf_cached": bool(pdfgen.get_cached(rid))}


@app.get("/api/stats")
def stats(key: str = ""):
    """Per-variant funnel counts. Protect with STATS_KEY env var."""
    if not _valid_admin_key(key):
        raise HTTPException(403, "forbidden")
    # v2: `variant` is a real column now, and paid is status='paid'.
    conn = db_v2.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COALESCE(variant,'direct') v, COUNT(*), "
                        "SUM(status='paid') FROM reports GROUP BY v")
            rows = cur.fetchall()
    finally:
        conn.close()
    return {"variants": [{"page": r[0], "kundlis_created": int(r[1]),
                          "paid_reports": int(r[2] or 0),
                          "revenue_inr": int(r[2] or 0) * 499} for r in rows]}


# ----------------------------------------------------------------- auth (OTP)
def _render_account(user: dict, reports: list) -> str:
    """Server-rendered post-login dashboard: saved account details from the DB +
    a card per past paid report. Styled inline in the site's design system so it
    needs no template file and is safe to gate entirely server-side."""
    import html as _html
    raw_name = (user.get("name") or "").strip()
    greeting = _html.escape(raw_name or "there")
    name_attr = _html.escape(raw_name, quote=True)   # safe as an input value=""
    mobile = _html.escape(_fmt_mobile(user.get("mobile") or ""))
    email = _html.escape(user.get("email") or "")
    city = _html.escape(user.get("city") or "")

    def _detail(label, value):
        if not value:
            return ""
        return (f'<div class="row"><span class="k">{label}</span>'
                f'<span class="v">{value}</span></div>')

    # Name is user-editable (never auto-set from the report). Empty -> a
    # placeholder prompts the user to add it, rather than showing blank.
    name_hint = ("" if raw_name else
                 '<div class="name-hint">Add your name so we can address you '
                 'properly.</div>')
    name_row = (
        '<div class="row name-row">'
        '<span class="k">Name</span>'
        '<form class="name-form" id="nameForm" onsubmit="return saveName(event)">'
        f'<input id="nameInput" name="name" type="text" value="{name_attr}" '
        'placeholder="Your name" autocomplete="name" maxlength="80">'
        '<button type="submit" class="name-save">Save</button>'
        '</form></div>' + name_hint)

    details = (name_row + _detail("Mobile", mobile) + _detail("Email", email)
               + _detail("City", city))

    if reports:
        cards = ""
        for r in reports:
            product = r["product"]
            label = _html.escape(PRODUCT_LABEL.get(product, "Report"))
            icon = PRODUCT_SVG.get(product, PRODUCT_SVG["marriage"])
            subject = _html.escape(r.get("subject") or "")
            date = _html.escape((r.get("created_at") or "")[:10])
            sub = f'<div class="rp-sub">{subject}</div>' if subject else ""
            date_row = f'<span class="rp-date">{date}</span>' if date else ""
            href = f'/en/numerology/report/{r["id"]}' if product in ("numerology_mulank", "numerology_blueprint") else f'/report/{r["id"]}'   # Numerology has its own report page
            cards += (
                f'<a class="rp-card" href="{href}">'
                f'<div class="rp-band"><span class="rp-icon">{icon}</span></div>'
                f'<div class="rp-body"><span class="rp-label">{label}</span>{sub}'
                f'<div class="rp-meta">{date_row}'
                f'<span class="rp-cta">View report &rarr;</span></div>'
                f'</div></a>')
        reports_block = f'<div class="rp-grid">{cards}</div>'
    else:
        reports_block = ('<div class="empty">You have no reports yet. '
                         '<a href="/">Get your first report &rarr;</a></div>')

    return f"""<!DOCTYPE html><html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>My Account — Axtroshastra</title>
<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 24 24%27%3E%3Crect width=%2724%27 height=%2724%27 rx=%275%27 fill=%27%23151C39%27/%3E%3Cpath d=%27M12 3 L14.2 9.8 L21 12 L14.2 14.2 L12 21 L9.8 14.2 L3 12 L9.8 9.8 Z%27 fill=%27%23E4B04A%27/%3E%3C/svg%3E">
<meta name="robots" content="noindex">
<style>
:root{{--ink:#23253B;--midnight:#151C39;--paper:#FAF6ED;--sindoor:#C93B2E;
--haldi:#E4B04A;--muted:#6B6D82;--line:#E7E0D2;
--body:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif}}
*{{margin:0;padding:0;box-sizing:border-box}}
body{{font-family:var(--body);background:var(--paper);color:var(--ink);line-height:1.55}}
.wrap{{max-width:620px;margin:0 auto;padding:0 20px 60px}}
.hero{{background:radial-gradient(900px 460px at 50% -10%,#1D2547,var(--midnight) 60%);
color:#F3EFE4;padding:40px 0 30px}}
.hero .wrap{{padding-bottom:0}}
.eyebrow{{font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:var(--haldi);
font-weight:700}}
.hero h1{{font-size:28px;margin-top:8px;color:#fff}}
.hero p{{color:#B9BBD0;margin-top:6px;font-size:15px}}
.card{{background:#fff;border:1px solid var(--line);border-radius:14px;padding:18px 18px 14px;
margin-top:20px;box-shadow:0 2px 10px rgba(70,50,30,.05)}}
.card h2{{font-size:13px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);
margin-bottom:12px;font-weight:700}}
.row{{display:flex;gap:12px;padding:9px 0;border-top:1px solid #f0eadd;font-size:15px}}
.row:first-of-type{{border-top:0}}
.row .k{{color:var(--muted);width:70px;flex:0 0 auto;font-size:13px;padding-top:9px}}
.row .v{{font-weight:600}}
.name-row{{align-items:center}}
.name-form{{display:flex;gap:8px;flex:1 1 auto;align-items:center}}
.name-form input{{flex:1 1 auto;min-width:0;font:inherit;font-size:15px;font-weight:600;
color:var(--ink);background:#fbf8f1;border:1px solid var(--line);border-radius:10px;
padding:8px 11px}}
.name-form input::placeholder{{color:#a99f8f;font-weight:500}}
.name-form input:focus{{outline:none;border-color:var(--haldi);background:#fff}}
.name-save{{flex:0 0 auto;background:var(--midnight);color:#fff;border:0;border-radius:10px;
padding:8px 15px;font:inherit;font-size:14px;font-weight:700;cursor:pointer}}
.name-save:disabled{{opacity:.55;cursor:default}}
.name-hint{{color:#8a7d72;font-size:12.5px;padding:2px 0 6px 82px}}
.name-msg{{color:#2E7D64;font-size:12.5px;padding:2px 0 4px 82px;display:none}}
.rp-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));
gap:16px;margin-top:16px}}
.rp-card{{display:flex;flex-direction:column;background:#fff;border:1px solid var(--line);
border-radius:16px;overflow:hidden;text-decoration:none;color:var(--ink);
box-shadow:0 2px 12px rgba(70,50,30,.06);transition:transform .16s ease,box-shadow .16s ease}}
.rp-card:hover{{transform:translateY(-3px);box-shadow:0 12px 26px rgba(21,28,57,.14)}}
.rp-card:active{{transform:scale(.996)}}
/* Unified premium navy header + a soft blurred gold glow behind the icon;
   a thin gold hairline separates it from the white body. */
.rp-band{{position:relative;height:78px;display:flex;align-items:center;
justify-content:center;background:linear-gradient(135deg,#151C39,#1D2547);
overflow:hidden;border-bottom:1px solid var(--haldi)}}
.rp-band::before{{content:"";position:absolute;width:130px;height:130px;border-radius:50%;
background:radial-gradient(circle,rgba(228,176,74,.40),rgba(228,176,74,0) 70%);
filter:blur(16px);pointer-events:none}}
.rp-icon{{position:relative;width:32px;height:32px}}
.rp-icon svg{{display:block;width:100%;height:100%}}
.rp-body{{padding:16px 18px 17px;display:flex;flex-direction:column;flex:1 1 auto}}
.rp-label{{font-weight:700;font-size:16px;letter-spacing:-.01em;color:var(--ink)}}
.rp-date{{color:var(--muted);font-size:12px;letter-spacing:.02em}}
.rp-sub{{color:var(--muted);font-size:13.5px;margin-top:4px}}
.rp-meta{{display:flex;justify-content:space-between;align-items:center;
margin-top:auto;padding-top:14px}}
.rp-cta{{color:var(--sindoor);font-weight:700;font-size:14px}}
.empty{{margin-top:14px;color:var(--muted);font-size:15px}}
.empty a,.rp-cta{{color:var(--sindoor)}}
.section-title{{margin-top:26px;font-size:13px;letter-spacing:.08em;text-transform:uppercase;
color:var(--muted);font-weight:700}}
.logout{{display:inline-block;margin-top:24px;background:none;border:1px solid var(--line);
color:var(--muted);border-radius:10px;padding:10px 16px;font-size:14px;cursor:pointer;
font-family:inherit}}
</style></head><body>
<div class="hero"><div class="wrap">
<div class="eyebrow">My Account</div>
<h1>Namaste, {greeting} 🙏</h1>
<p>Your saved details and reports, all in one place.</p>
</div></div>
<div class="wrap">
<div class="card"><h2>Your Details</h2>{details}<div class="name-msg" id="nameMsg">Saved.</div></div>
<div class="section-title">Your Reports</div>
{reports_block}
<button class="logout" onclick="logout()">Log out</button>
</div>
<script>
async function saveName(e){{
  e.preventDefault();
  var inp=document.getElementById('nameInput');
  var btn=document.querySelector('.name-save');
  var msg=document.getElementById('nameMsg');
  var hint=document.querySelector('.name-hint');
  btn.disabled=true;
  try{{
    var r=await fetch('/api/account/name',{{method:'POST',
      headers:{{'Content-Type':'application/json'}},
      body:JSON.stringify({{name:inp.value}})}});
    if(r.ok){{
      msg.style.display='block';
      if(hint) hint.style.display='none';
      setTimeout(function(){{msg.style.display='none';}},2500);
    }}
  }}catch(err){{}}
  btn.disabled=false;
  return false;
}}
async function logout(){{
  try{{ await fetch('/api/auth/logout',{{method:'POST'}}); }}catch(e){{}}
  location.href='/';
}}
</script>
<p style="text-align:center;font-size:12px;opacity:.65;margin:0;padding:0 0 24px">Managed by ACubeD Global</p>
</body></html>"""


class OtpRequestIn(BaseModel):
    mobile: str
    captcha_token: str | None = None

class OtpVerifyIn(BaseModel):
    mobile: str
    code: str


def _set_session_cookie(resp, token: str):
    resp.set_cookie(auth.SESSION_COOKIE, token, max_age=auth.SESSION_TTL_DAYS * 86400,
                    httponly=True, samesite="lax", secure=auth.cookie_secure(), path="/")


def _current_user(request: Request):
    return auth.user_for_session(db, request.cookies.get(auth.SESSION_COOKIE, ""))


@app.post("/api/auth/request-otp")
def auth_request_otp(body: OtpRequestIn, request: Request):
    """Send a login OTP to the given mobile (Message Central by default).
    Always returns ok for a plausible number so we don't leak who has an account;
    a real delivery failure is the only thing that flips ok to False."""
    if not captcha_ok(body.captcha_token):
        raise HTTPException(400, "captcha failed")
    res = auth.send_otp(db, body.mobile)
    if not res.get("ok"):
        raise HTTPException(400 if res.get("error") == "invalid_mobile" else 503,
                            res.get("error", "send_failed"))
    out = {"ok": True, "channel": res.get("channel")}
    if "dev_code" in res:          # only present in DEMO_MODE + dev fallback
        out["dev_code"] = res["dev_code"]
    return out


@app.post("/api/auth/verify-otp")
def auth_verify_otp(body: OtpVerifyIn):
    """Verify the OTP, create/fetch the account, mint a session cookie."""
    token, user = auth.login(db, body.mobile, body.code)
    if not token:
        raise HTTPException(401, "invalid or expired code")
    resp = JSONResponse({"ok": True, "user": user})
    _set_session_cookie(resp, token)
    return resp


@app.post("/api/auth/logout")
def auth_logout(request: Request):
    auth.destroy_session(db, request.cookies.get(auth.SESSION_COOKIE, ""))
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(auth.SESSION_COOKIE, path="/")
    return resp


@app.get("/api/me")
def auth_me(request: Request):
    """Current logged-in user + their paid reports, or 401 if no valid session."""
    user = _current_user(request)
    if not user:
        raise HTTPException(401, "not logged in")
    return {"user": user, "reports": users.get_user_reports(db, user["id"])}


def _safe_next(nxt: str) -> str:
    """Allowlist for post-login redirects: same-origin path only. Anything
    else (full URLs, protocol-relative //evil.com, backslash tricks) falls
    back to /account."""
    nxt = (nxt or "").strip()
    if nxt.startswith("/") and not nxt.startswith("//") and "\\" not in nxt:
        return nxt
    return "/account"


@app.get("/login", include_in_schema=False)
def login_page(request: Request):
    if _current_user(request):
        return RedirectResponse(_safe_next(request.query_params.get("next", "")),
                                status_code=302)
    path = os.path.join(PAGES_DIR, "login.html")
    if os.path.exists(path):
        return _serve_page_with_nav(path)
    raise HTTPException(404, "not found")


class AccountNameIn(BaseModel):
    name: str


@app.post("/api/account/name")
def account_set_name(body: AccountNameIn, request: Request):
    """Let the logged-in user set/edit their own account name. Session-gated —
    only the owner of the session can edit their own name. The account name is
    NOT auto-set at payment time (a milan report's name is a couple), so this is
    how a user gives their account a personal name."""
    user = _current_user(request)
    if not user:
        raise HTTPException(401, "not logged in")
    users.set_user_name(db, user["id"], body.name)
    return {"ok": True, "name": (body.name or "").strip()[:80]}


@app.get("/account", include_in_schema=False)
def account_page(request: Request):
    """Post-login dashboard: the user's saved details + their past reports.
    Redirects to /login when there's no valid session."""
    user = _current_user(request)
    if not user:
        # carry the destination so the OTP page can bounce straight back here
        return RedirectResponse("/login?next=%2Faccount", status_code=302)
    reports = users.get_user_reports(db, user["id"])
    return HTMLResponse(_inject_tracking(_inject_nav(_render_account(user, reports))))


extensions.install(app, {                      # (#6)(#7)(#8)(#9) feature endpoints
    "db": db, "get_report": get_report,
    "render": _render_for, "valid_admin_key": _valid_admin_key,
})

# Admin dashboard plugin (self-contained; /admin + /api/admin/*). Wrapped so an
# import/registration error can NEVER take down the rest of the app — the site
# works exactly as before if this fails or STATS_KEY is unset.
try:
    import dashboard
    dashboard.install(app, {"db": db, "get_report": get_report,
                            "valid_admin_key": _valid_admin_key,
                            "order_amount_paise": _order_amount_paise})
except Exception as _e:  # pragma: no cover - defensive guard
    logging.getLogger("api").warning("dashboard plugin not loaded: %s", _e)


@app.get("/padhai", include_in_schema=False)
def padhai_redirect(request: Request):
    """Legacy /padhai → /career (301 permanent). Preserves query string so
    already-issued unlock links like /padhai?pass=<token> keep working."""
    q = request.url.query
    return RedirectResponse("/career" + (f"?{q}" if q else ""), status_code=301)


@app.get("/hinglish/{slug}", include_in_schema=False)
def serve_page_hinglish(slug: str):
    """Serve the Hinglish variant pages/<slug>.hinglish.html (e.g. /hinglish/career).
    English is the default at /<slug>; this is the parallel Hinglish route."""
    if not slug.replace("-", "").isalnum():
        raise HTTPException(404, "not found")
    path = os.path.join(PAGES_DIR, f"{slug}.hinglish.html")
    if os.path.exists(path):
        return _serve_page_with_nav(path)
    raise HTTPException(404, "not found")


@app.get("/api/narrative_preview/{rid}", include_in_schema=False)
def narrative_preview(rid: str, key: str = ""):
    """Admin: preview the LLM narrative for an existing report without paying.
    Returns the config being used + the generated prose (or {} if the layer is
    off / the model call failed). Gate: ?key=<STATS_KEY>. Create a report via
    /hi/compatibility, take its report_id, then GET this with your admin key."""
    if not _valid_admin_key(key):
        raise HTTPException(403, "forbidden")
    rec = get_report(rid)
    if not rec:
        raise HTTPException(404, "report not found")
    payload = rec["payload"]
    return {
        "report_id": rid,
        "product": payload.get("product"),
        "meta_lang": (payload.get("meta") or {}).get("lang"),
        "enabled": narrative.enabled(),
        "provider": narrative._provider(),
        "model": narrative._model(),
        "resolved_lang": narrative._resolve_lang(payload),
        "narrative": narrative.generate_narrative(payload),
    }


@app.get("/en/compatibility", include_in_schema=False)
def compatibility_en():
    """English love-compatibility (milan) landing at /en/compatibility."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "milan.html"))


@app.get("/hi/compatibility", include_in_schema=False)
def compatibility_hi():
    """Hindi (Devanagari) love-compatibility landing at /hi/compatibility."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "milan.hi.html"), lang="hi")


@app.get("/en/marriage", include_in_schema=False)
def marriage_en():
    """English marriage-timing (shaadi) landing at /en/marriage."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "shaadi.html"))


@app.get("/hi/marriage", include_in_schema=False)
def marriage_hi():
    """Hindi (Devanagari) marriage-timing landing at /hi/marriage."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "shaadi.hi.html"), lang="hi")


@app.get("/en/business-growth", include_in_schema=False)
def business_growth_en():
    """English Vyapar (business growth) landing at /en/business-growth."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "business-growth.html"))


@app.get("/hi/business-growth", include_in_schema=False)
def business_growth_hi():
    """Hindi (Devanagari) Vyapar landing at /hi/business-growth. lang="hi" sets
    the Devanagari nav; the form posts variant=/hi/business-growth, which flips
    the report's meta.lang to Hindi (Devanagari narrative + vyapar_hi localizer)."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "business-growth.hi.html"), lang="hi")


@app.get("/business-growth", include_in_schema=False)
def business_growth_redirect(request: Request):
    """Legacy /business-growth → /en/business-growth (301 permanent). The bare
    slug shipped first (ads + inbound links point at it), so preserve it and the
    query string rather than break those. Defined before /{slug} so it wins."""
    q = request.url.query
    return RedirectResponse("/en/business-growth" + (f"?{q}" if q else ""), status_code=301)


@app.get("/en/diwali", include_in_schema=False)
def diwali_en():
    """Diwali landing is UNLIVE for now: send visitors to the coming-soon page.
    To re-publish: serve pages/diwali.html again, restore the home card + sitemap entry."""
    return RedirectResponse("/en/coming-soon?topic=Diwali%20Report", status_code=302)


@app.get("/en/annual-report", include_in_schema=False)
def annual_report_en():
    """Annual Report landing (English; Hindi twin later). Before /{slug}."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "annual-report.html"))


@app.get("/annual-report", include_in_schema=False)
def annual_report_redirect(request: Request):
    """Legacy /annual-report → /en/annual-report (301), query string kept. Before /{slug}."""
    q = request.url.query
    return RedirectResponse("/en/annual-report" + (f"?{q}" if q else ""), status_code=301)


@app.get("/diwali", include_in_schema=False)
def diwali_redirect(request: Request):
    """Legacy /diwali → /en/diwali (301), query string kept. Before /{slug}."""
    q = request.url.query
    return RedirectResponse("/en/diwali" + (f"?{q}" if q else ""), status_code=301)


@app.get("/en/marriage-v2", include_in_schema=False)
def marriage_v2_en():
    """English marriage-timing landing — direct-to-payment A/B variant (v2) at
    /en/marriage-v2. Runs ALONGSIDE /en/marriage (shaadi.html); does not replace
    it. Funnel: form -> Razorpay -> WhatsApp, with an on-page benefit preview and
    a full sample report in a modal."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "marriage-v2.html"))


@app.get("/hi/marriage-v2", include_in_schema=False)
def marriage_v2_hi():
    """Hindi (Devanagari) counterpart of /en/marriage-v2."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "marriage-v2.hi.html"), lang="hi")


@app.get("/en/marriage-v3", include_in_schema=False)
def marriage_v3_en():
    """English marriage-timing landing — parent-voice variant (v3) at
    /en/marriage-v3. Same direct-to-payment funnel as /en/marriage-v2, copy
    rewritten for a parent asking about their child's marriage timing."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "marriage-v3.html"))


@app.get("/hi/marriage-v3", include_in_schema=False)
def marriage_v3_hi():
    """Hindi (Devanagari) counterpart of /en/marriage-v3."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "marriage-v3.hi.html"), lang="hi")


@app.get("/en/marriage-v4", include_in_schema=False)
def marriage_v4_en():
    """English marriage-timing landing — ₹199 price variant (v4) at
    /en/marriage-v4. Same funnel as /en/marriage-v2, lower price point."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "marriage-v4.html"))


@app.get("/en/career-growth", include_in_schema=False)
def career_growth_en():
    """English career-timing landing at /en/career-growth (canonical, matches
    the /en/marriage-v3, /en/compatibility prefix convention)."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "career-growth.html"))


@app.get("/hi/career-growth", include_in_schema=False)
def career_growth_hi():
    """Hindi (Devanagari) counterpart of /en/career-growth."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "career-growth.hi.html"), lang="hi")


@app.get("/career-growth", include_in_schema=False)
def career_growth_redirect(request: Request):
    """Legacy bare /career-growth → /en/career-growth (301 permanent). Preserves
    query string so already-issued/ad links keep working."""
    q = request.url.query
    return RedirectResponse("/en/career-growth" + (f"?{q}" if q else ""), status_code=301)


@app.get("/en/career-intelligence", include_in_schema=False)
def career_intelligence_en():
    """English premium Career Intelligence landing at /en/career-intelligence."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "career-intelligence.html"))


@app.get("/hi/career-intelligence", include_in_schema=False)
def career_intelligence_hi_page():
    """Hindi landing page and free preview. The paid report is English-only and the page says so."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "career-intelligence.hi.html"), lang="hi")


@app.get("/career-intelligence", include_in_schema=False)
def career_intelligence_redirect(request: Request):
    """Legacy bare /career-intelligence → /en/career-intelligence (301). Preserves query."""
    q = request.url.query
    return RedirectResponse("/en/career-intelligence" + (f"?{q}" if q else ""), status_code=301)


@app.get("/en/career-intelligence-v2", include_in_schema=False)
def career_intelligence_v2_en():
    """Career Intelligence v2 landing — same report, different price point."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "career-intelligence-v2.html"))


@app.get("/en/career-intelligence-v3", include_in_schema=False)
def career_intelligence_v3_en():
    """Test variant of /en/career-intelligence: same report and price, no preview step (form -> Razorpay).
    noindex and out of the sitemap. Spec: docs/career-intelligence-v3-page-spec.md."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "career-intelligence-v3.html"))


@app.get("/hi/career-intelligence-v3", include_in_schema=False)
def career_intelligence_v3_hi():
    """Hindi twin of /en/career-intelligence-v3. Orders from here get the Hindi report (variant starts with /hi/)."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "career-intelligence-v3.hi.html"), lang="hi")


@app.get("/en/career-intelligence-v4", include_in_schema=False)
def career_intelligence_v4_en():
    """Price variant of /en/career-intelligence-v3: same page and report, sold at the full MRP of Rs 999.
    noindex and out of the sitemap. Spec: docs/career-intelligence-v3-page-spec.md."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "career-intelligence-v4.html"))


@app.get("/hi/career-intelligence-v4", include_in_schema=False)
def career_intelligence_v4_hi():
    """Hindi twin of /en/career-intelligence-v4. Orders from here get the Hindi report (variant starts with /hi/)."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "career-intelligence-v4.hi.html"), lang="hi")


@app.get("/career-intelligence-v2", include_in_schema=False)
def career_intelligence_v2_redirect(request: Request):
    """Bare /career-intelligence-v2 → /en/career-intelligence-v2 (301)."""
    q = request.url.query
    return RedirectResponse("/en/career-intelligence-v2" + (f"?{q}" if q else ""), status_code=301)


@app.get("/en/life-blueprint", include_in_schema=False)
def jeevan_en():
    """English Life Blueprint landing at /en/life-blueprint (canonical, matches the
    /en/career-growth prefix convention)."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "jeevan.html"))


@app.get("/en/life-blueprint-v2", include_in_schema=False)
def life_blueprint_v2_en():
    """Ad variant of /en/life-blueprint (owner, 25 Dec 2026): a long sales page with sample pages, the form at the
    end and no preview, so the form goes straight to Razorpay. Same report and price. Out of the sitemap."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "life-blueprint-v2.html"))


@app.get("/hi/life-blueprint-v2", include_in_schema=False)
def life_blueprint_v2_hi():
    """Hindi twin of /en/life-blueprint-v2; its variant path makes the report Hindi."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "life-blueprint-v2.hi.html"), lang="hi")


@app.get("/hi/life-blueprint", include_in_schema=False)
def jeevan_hi():
    """Hindi/Hinglish counterpart of /en/life-blueprint."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "jeevan.hi.html"), lang="hi")


@app.get("/us/life-blueprint", include_in_schema=False)
def jeevan_us():
    """USD (international) Life Blueprint landing at /us/life-blueprint, English only.
    Canonical points at /en/life-blueprint and it stays out of the sitemap (owner, 18 Dec 2026).
    Served only when US_PAGES_ENABLED=1. Orders from it are USD on the international account
    (markets.py), but it must stay dark until the birth-city list covers places outside India and
    email-only buyers can check out. Plan: docs/usd-pages-plan.md."""
    if os.getenv("US_PAGES_ENABLED", "") != "1":
        raise HTTPException(404)
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "us-life-blueprint.html"))


@app.get("/us/career-intelligence", include_in_schema=False)
def career_intelligence_us():
    """USD twin of /en/career-intelligence (free preview, then pay), English only. Canonical is /en/career-intelligence;
    not in the sitemap. Dark unless US_PAGES_ENABLED=1. Generated by tools/build_us_career_pages.py."""
    if os.getenv("US_PAGES_ENABLED", "") != "1":
        raise HTTPException(404)
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "us-career-intelligence.html"))


@app.get("/us/career-intelligence-v2", include_in_schema=False)
def career_intelligence_v2_us():
    """USD twin of /en/career-intelligence-v3 (form -> Razorpay, no preview), English only. Same report and price as
    /us/career-intelligence. noindex like the India v3. Generated by tools/build_us_career_pages.py."""
    if os.getenv("US_PAGES_ENABLED", "") != "1":
        raise HTTPException(404)
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "us-career-intelligence-v2.html"))


@app.get("/jeevan", include_in_schema=False)
def jeevan_redirect(request: Request):
    """Legacy bare /jeevan → /en/life-blueprint (301 permanent). Preserves query
    string so already-issued/ad/pass links keep working."""
    q = request.url.query
    return RedirectResponse("/en/life-blueprint" + (f"?{q}" if q else ""), status_code=301)


@app.get("/en/jeevan", include_in_schema=False)
def jeevan_en_legacy_redirect(request: Request):
    """Legacy /en/jeevan → /en/life-blueprint (301 permanent), from when this
    product's route was renamed."""
    q = request.url.query
    return RedirectResponse("/en/life-blueprint" + (f"?{q}" if q else ""), status_code=301)


@app.get("/hi/jeevan", include_in_schema=False)
def jeevan_hi_legacy_redirect(request: Request):
    """Legacy /hi/jeevan → /hi/life-blueprint (301 permanent), from when this
    product's route was renamed."""
    q = request.url.query
    return RedirectResponse("/hi/life-blueprint" + (f"?{q}" if q else ""), status_code=301)


@app.get("/en/iq-test", include_in_schema=False)
def iq_test_en():
    """IQ Test landing at /en/iq-test (English only for now)."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "iq-test.html"))


@app.get("/iq-test", include_in_schema=False)
def iq_test_redirect(request: Request):
    """Bare /iq-test → /en/iq-test (301 permanent). Preserves query string."""
    q = request.url.query
    return RedirectResponse("/en/iq-test" + (f"?{q}" if q else ""), status_code=301)


@app.get("/en/relationship-harmony-vastu", include_in_schema=False)
def relationship_harmony_en():
    """Relationship Harmony Vastu Report landing at /en/relationship-harmony-vastu (English only for now; Hindi after English is approved)."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "relationship-harmony-vastu.html"))


@app.get("/relationship-harmony-vastu", include_in_schema=False)
def relationship_harmony_redirect(request: Request):
    """Bare /relationship-harmony-vastu → /en/relationship-harmony-vastu (301 permanent). Preserves query string."""
    q = request.url.query
    return RedirectResponse("/en/relationship-harmony-vastu" + (f"?{q}" if q else ""), status_code=301)


@app.get("/en/vastu-career", include_in_schema=False)
def vastu_career_en():
    """Vastu Career Report landing at /en/vastu-career (English only for now; Hindi after English is approved)."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "vastu-career.html"))


# One English landing page per option (slug -> segment key). They are ad destinations with one common hook (owner, 24 Nov 2026): always
# noindex and out of the sitemap, so the main /en/vastu-career page is the one for search. While an option is not on sale
# (not in vastu_career.READY_SEGMENTS) its page also says the complete report is coming soon.
VASTU_OPTION_PAGES = {"student": "student", "exam-aspirant": "exam_aspirant", "working-professional": "professional",
                      "work-from-home": "wfh", "business-owner": "owner", "job-seeker": "job_seeker"}


def _vastu_option_transform(segment: str):
    import vastu_career

    def tf(html: str) -> str:
        html = re.sub(r"<!--VC_INDEX_START-->.*?<!--VC_INDEX_END-->", '<meta name="robots" content="noindex,follow">\n<link rel="canonical" href="https://www.axtroshastra.com/en/vastu-career">', html, flags=re.S)
        if segment in vastu_career.READY_SEGMENTS:
            return re.sub(r"<!--VC_NOTICE-->\n?\s*", "", html)
        return html.replace("<!--VC_NOTICE-->", '<p class="mk-notice">Your free preview is ready now. The complete report for this option is coming soon.</p>')
    return tf


@app.get("/en/vastu-career/{slug}", include_in_schema=False)
def vastu_career_option_en(slug: str):
    seg = VASTU_OPTION_PAGES.get(slug)
    if not seg:
        raise HTTPException(404, "page not found")
    return _serve_page_with_nav(os.path.join(PAGES_DIR, f"vastu-career-{slug}.html"), transform=_vastu_option_transform(seg))


@app.get("/vastu-career/{slug}", include_in_schema=False)
def vastu_career_option_redirect(slug: str, request: Request):
    """Bare /vastu-career/<option> → /en/vastu-career/<option> (301 permanent). Preserves query string."""
    q = request.url.query
    return RedirectResponse(f"/en/vastu-career/{slug}" + (f"?{q}" if q else ""), status_code=301)


@app.get("/vastu-career", include_in_schema=False)
def vastu_career_redirect(request: Request):
    """Bare /vastu-career → /en/vastu-career (301 permanent). Preserves query string."""
    q = request.url.query
    return RedirectResponse("/en/vastu-career" + (f"?{q}" if q else ""), status_code=301)


@app.get("/shaadi", include_in_schema=False)
def shaadi_redirect(request: Request):
    """Legacy /shaadi → /en/marriage (301 permanent). Preserves query string
    so already-issued unlock links like /shaadi?pass=<token> keep working."""
    q = request.url.query
    return RedirectResponse("/en/marriage" + (f"?{q}" if q else ""), status_code=301)


@app.get("/milan", include_in_schema=False)
def milan_redirect(request: Request):
    """Legacy /milan → /en/compatibility (301 permanent). Preserves query string
    so already-issued unlock links like /milan?pass=<token> keep working."""
    q = request.url.query
    return RedirectResponse("/en/compatibility" + (f"?{q}" if q else ""), status_code=301)


@app.get("/match", include_in_schema=False)
def match_redirect(request: Request):
    """Legacy /match (Hinglish milan funnel) → /en/compatibility (301 permanent).
    Mirrors /milan above; older reports/PDFs carried links pointing here, so
    they keep working. Preserves query string so already-issued unlock links
    like /match?pass=<token> keep working."""
    q = request.url.query
    return RedirectResponse("/en/compatibility" + (f"?{q}" if q else ""), status_code=301)


CELEBRITY_DIR = os.path.join(PAGES_DIR, "celebrity")

def _celebrity_slugs() -> list:
    """Every live celebrity slug, derived from the files actually on disk —
    self-updates as pages are added, no code change needed per new celebrity."""
    if not os.path.isdir(CELEBRITY_DIR):
        return []
    return sorted(
        f[:-5] for f in os.listdir(CELEBRITY_DIR)
        if f.endswith(".html") and f != "index.html"
    )

CELEBRITY_SLUGS = _celebrity_slugs()

def _celebrity_display_name(slug: str) -> str:
    """'ms-dhoni' -> 'MS Dhoni', 'virat-kohli' -> 'Virat Kohli'. Small-caps
    initialisms (ms, rj, etc.) are rare enough here that a short allowlist is
    simpler than trying to detect them heuristically."""
    upper_words = {"ms"}
    return " ".join(w.upper() if w in upper_words else w.capitalize() for w in slug.split("-"))


@app.get("/en/celebrity", include_in_schema=False)
def celebrity_index_legacy(request: Request):
    """Legacy /en/celebrity → /en/celebrity-horoscope (301 permanent), matching
    the /<slug>-kundli path already using the celebrity-horoscope prefix.
    Preserves query string."""
    q = request.url.query
    return RedirectResponse("/en/celebrity-horoscope" + (f"?{q}" if q else ""), status_code=301)


@app.get("/en/celebrity-horoscope", include_in_schema=False)
def celebrity_index():
    """Hub page listing every live celebrity kundli — linked from the site nav."""
    return _serve_page_with_nav(os.path.join(CELEBRITY_DIR, "index.html"))


@app.get("/en/coming-soon", include_in_schema=False)
def coming_soon():
    """Shared fallback for any celebrity-kundli link (capsule pill or inline text)
    whose target isn't built yet. Personalizes via its own client-side ?name=."""
    return _serve_page_with_nav(os.path.join(PAGES_DIR, "coming-soon.html"))


@app.get("/en/celebrity-horoscope/{slug}-kundli", include_in_schema=False)
def celebrity_en(slug: str):
    """Serve pages/celebrity/<slug>.html — one page per built celebrity. A slug
    with no file yet (not in data.json as live, or not a celebrity at all)
    redirects to the coming-soon page instead of 404ing, since these slugs are
    linked from OTHER already-live celebrity pages' capsules/inline text."""
    if not slug.replace("-", "").isalnum():
        raise HTTPException(404, "not found")
    path = os.path.join(CELEBRITY_DIR, f"{slug}.html")
    if os.path.exists(path):
        return _serve_page_with_nav(path)
    from urllib.parse import quote
    return RedirectResponse(f"/en/coming-soon?name={quote(_celebrity_display_name(slug))}", status_code=302)


@app.get("/hi/celebrity-horoscope/{slug}-kundli", include_in_schema=False)
def celebrity_hi(slug: str):
    """Hindi twin of the route above. No Hindi celebrity pages exist yet, so
    every slug currently redirects to coming-soon — this starts serving the
    real page automatically the moment a <slug>.hi.html file is added, no
    route change needed."""
    if not slug.replace("-", "").isalnum():
        raise HTTPException(404, "not found")
    hi_path = os.path.join(CELEBRITY_DIR, f"{slug}.hi.html")
    if os.path.exists(hi_path):
        return _serve_page_with_nav(hi_path, lang="hi")
    from urllib.parse import quote
    return RedirectResponse(f"/en/coming-soon?name={quote(_celebrity_display_name(slug))}", status_code=302)


@app.get("/en/celebrity-horoscope-{slug}-kundli", include_in_schema=False)
def celebrity_en_legacy(slug: str):
    """26 Aug 2026: the URL shape moved from a hyphen to a real path segment
    (.../celebrity-horoscope-<slug>-kundli -> .../celebrity-horoscope/<slug>-kundli).
    Every already-live page, and anything already indexed or shared under the
    old shape, keeps working via a permanent redirect rather than going dead."""
    if not slug.replace("-", "").isalnum():
        raise HTTPException(404, "not found")
    return RedirectResponse(f"/en/celebrity-horoscope/{slug}-kundli", status_code=301)


@app.get("/hi/celebrity-horoscope-{slug}-kundli", include_in_schema=False)
def celebrity_hi_legacy(slug: str):
    """Hindi twin of the legacy redirect above."""
    if not slug.replace("-", "").isalnum():
        raise HTTPException(404, "not found")
    return RedirectResponse(f"/hi/celebrity-horoscope/{slug}-kundli", status_code=301)


@app.get("/{slug}", include_in_schema=False)
def serve_page(slug: str):
    """Serve pages/<slug>.html — every file in pages/ becomes a landing page."""
    if not slug.replace("-", "").isalnum():
        raise HTTPException(404, "not found")
    path = os.path.join(PAGES_DIR, f"{slug}.html")
    if os.path.exists(path):
        return _serve_page_with_nav(path)
    raise HTTPException(404, "not found")
