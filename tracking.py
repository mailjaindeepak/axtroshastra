"""Server-side purchase tracking — Meta Conversions API + GA4 Measurement
Protocol. Dormant until the matching secret is set (mirrors delivery.py's
env-gated design). Never raises.

WHY THIS EXISTS
    The browser-side Pixel/gtag Purchase events fire only if the buyer stays on
    the page after paying AND has no ad-blocker / tracking-prevention (Safari
    ITP, etc.). When that client fire is lost, the ad platforms never learn the
    sale happened — so reports undercount and optimisation degrades, even though
    the payment itself succeeded server-side.

    This module re-fires the same Purchase from the payment webhook (the
    reliable source of truth), so the conversion is reported regardless of the
    browser. The customer's payment/report flow is unaffected either way.

DEDUPLICATION (so a sale is counted ONCE when both the browser and server fire)
    * Meta : event_id = report id. The browser Pixel must send the same id as
             {eventID: rid} on its Purchase fire (wired in the funnel pages).
             Meta dedups on (event_name, event_id).
    * GA4  : transaction_id = report id. The browser gtag already sends
             transaction_id: REPORT_ID; GA4 auto-dedups purchase on it.

ACTIVATION (owner's step — set these on Elastic Beanstalk)
    META_CAPI_TOKEN    Meta Events Manager -> Pixel -> Settings -> Conversions
                       API -> Generate access token
    GA4_API_SECRET     GA4 Admin -> Data Streams -> (stream) -> Measurement
                       Protocol API secrets -> Create
    LINKEDIN_CAPI_TOKEN         Campaign Manager -> Data -> Signals Manager ->
                                Direct API -> Generate access token. Use THAT
                                advertiser path, not a developer app: it needs
                                no app review and the token does not expire.
                                Campaign Manager does not store it, so copy it
                                once. (The developer-portal OAuth route is for
                                partner platforms and expires every 60 days.)
    LINKEDIN_CONV_PURCHASE_CAPI Numeric id of a Campaign Manager conversion rule
                                whose conversionMethod is CONVERSIONS_API. This
                                MUST be a DIFFERENT rule from the Insight Tag's
                                purchase conversion — LinkedIn requires one rule
                                per data source (browser vs server) and dedups
                                across them on eventId. See docs/linkedin_ads.md.
    OAIQ_CAPI_TOKEN     OpenAI Ads Manager -> Tools -> Conversions -> (data
                        source) -> Conversions API -> API Key. Dormant until set.
    META_CAPI_TOKEN_IN Same, for the axtroshastra.in pixel. Without it .in events are skipped.
    META_SEND_DOB      "1" also sends the hashed date of birth. Off by default: the privacy
                       policy says birth details are not sent to advertising platforms.
    META_TEST_EVENT_CODE  Optional. While set, Meta events go to Events Manager ->
                       Test Events only (use the code shown there). Unset it for live.
    (Optional overrides: META_PIXEL_ID, GA4_MEASUREMENT_ID, META_API_VERSION,
     LINKEDIN_API_VERSION, OAIQ_PIXEL_ID — they default to the site's live IDs.)

WHY LINKEDIN TAKES NO PHONE
    Meta matches on hashed phone; LinkedIn's Conversions API does not support it
    at all. Its accepted identifiers are SHA256_EMAIL, the li_fat_id click id
    (LINKEDIN_FIRST_PARTY_ADS_TRACKING_UUID), IP, GOOGLE_AID, ACXIOM_ID,
    first+last name, externalIds and lead. Most buyers here pay with a phone and
    no email, so the li_fat_id captured at landing is what carries the match —
    without it a phone-only sale cannot be attributed to LinkedIn at all.
"""
import os
import json
import time
import hashlib
import logging
import unicodedata
import urllib.request
import urllib.parse
import urllib.error

logger = logging.getLogger("uvicorn.error")

META_PIXEL_ID = os.getenv("META_PIXEL_ID", "1133766182500475")
META_CAPI_TOKEN = os.getenv("META_CAPI_TOKEN", "")
# axtroshastra.in has its own pixel (api._pixel_by_domain) and so needs its own token.
META_PIXEL_ID_IN = os.getenv("META_PIXEL_ID_IN", "4575834769362738")
META_CAPI_TOKEN_IN = os.getenv("META_CAPI_TOKEN_IN", "")
# Date of birth is NOT sent to Meta unless this is "1". The privacy policy (section 6) says birth
# details are not sent to advertising platforms: change the policy first, then set this.
META_SEND_DOB = os.getenv("META_SEND_DOB", "0").strip() == "1"
META_API_VERSION = os.getenv("META_API_VERSION", "v23.0")
GA4_MEASUREMENT_ID = os.getenv("GA4_MEASUREMENT_ID", "G-NKRQM1HJ97")
GA4_API_SECRET = os.getenv("GA4_API_SECRET", "")
LINKEDIN_CAPI_TOKEN = os.getenv("LINKEDIN_CAPI_TOKEN", "")
LINKEDIN_CONV_PURCHASE_CAPI = os.getenv("LINKEDIN_CONV_PURCHASE_CAPI", "")
# Marketing API version, "YYYYMM". LinkedIn sunsets each version ~12 months on;
# bump this env var when the deprecation warning appears in the response body.
LINKEDIN_API_VERSION = os.getenv("LINKEDIN_API_VERSION", "202608")
OAIQ_PIXEL_ID = os.getenv("OAIQ_PIXEL_ID", "R75Tit1TvD1Jm8uJDnGStU")
OAIQ_CAPI_TOKEN = os.getenv("OAIQ_CAPI_TOKEN", "")
X_PIXEL_ID = os.getenv("X_PIXEL_ID", "rgvp6")
X_PIXEL_TOKEN = os.getenv("X_PIXEL_TOKEN", "")
X_EVENT_PURCHASE = os.getenv("X_EVENT_PURCHASE", "tw-rgvp6-rix10")
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "https://www.axtroshastra.com").rstrip("/")

_TIMEOUT = 5   # seconds; a slow ad-network call must never hold a request


def meta_site(host) -> str:
    """'in' for axtroshastra.in (and subdomains), else 'com' - same rule as api._pixel_by_domain."""
    h = (host or "").split(":")[0].strip().lower()
    return "in" if h == "axtroshastra.in" or h.endswith(".axtroshastra.in") else "com"


def meta_dest(site=None):
    """(pixel id, token) for a site. A .in event with no .in token gets an empty token, so it is
    skipped: it must never be sent to the .com dataset instead."""
    if site == "in":
        return META_PIXEL_ID_IN, META_CAPI_TOKEN_IN
    return META_PIXEL_ID, META_CAPI_TOKEN


def meta_enabled() -> bool:
    return bool(META_CAPI_TOKEN or META_CAPI_TOKEN_IN)


def enabled() -> bool:
    """True if at least one destination is configured. Cheap gate so callers
    (and tests) can skip work entirely when the feature is dormant."""
    return bool(meta_enabled() or GA4_API_SECRET or LINKEDIN_CAPI_TOKEN
                or OAIQ_CAPI_TOKEN or X_PIXEL_TOKEN)


def _sha256(value: str):
    """Lower-cased, trimmed SHA-256 hex — the format Meta expects for hashed
    user data. Returns None for empty input."""
    value = (value or "").strip().lower()
    return hashlib.sha256(value.encode()).hexdigest() if value else None


def _norm_phone(phone: str):
    """Digits-only E.164 without '+', assuming India when no country code is
    present (e.g. '98765 43210' -> '919876543210'). Meta hashes this form."""
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if len(digits) == 10:
        digits = "91" + digits
    return digits or None


def _post_json(url: str, payload: dict, headers: dict = None):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data,
        headers=headers or {"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
        return resp.status, resp.read().decode("utf-8", "replace")


META_EVENTS = ("ViewContent", "AddToCart", "InitiateCheckout", "Purchase")


def _norm_first_name(name: str):
    """Meta `fn`: the first word, lower-cased, with punctuation removed. Unicode letters are kept,
    so a Devanagari name hashes as typed (Meta asks for UTF-8). Returns None when nothing is left."""
    first = (name or "").strip().split()[0] if (name or "").strip() else ""
    # keep letters, digits AND combining marks: Devanagari matras (category M*) are not
    # isalnum(), and dropping them would hash "आशा" as "आश" and never match
    first = "".join(ch for ch in first
                    if unicodedata.category(ch)[0] in ("L", "N", "M")).lower()
    return first or None


def _norm_dob(dob: str):
    """Meta `db`: YYYYMMDD. Accepts the YYYY-MM-DD the funnel forms send; anything else -> None."""
    digits = "".join(ch for ch in (dob or "") if ch.isdigit())
    return digits if len(digits) == 8 and digits[:2] in ("19", "20") else None


def _norm_gender(gender: str):
    """Meta `ge`: 'm' or 'f'. Anything else (empty, 'other') -> None, never a guess."""
    g = (gender or "").strip().lower()
    return {"male": "m", "m": "m", "female": "f", "f": "f"}.get(g)


def meta_user_data(phone=None, email=None, first_name=None, dob=None, gender=None,
                   fbc=None, fbp=None, client_user_agent=None, client_ip_address=None) -> dict:
    """Build Meta CAPI `user_data`. PII (ph/em/fn/db/ge) is normalised then SHA-256 hashed;
    client_user_agent, client_ip_address, fbc and fbp are sent as-is (Meta requires them
    unhashed). Empty values are left out."""
    ud = {}
    for key, val in (("ph", _norm_phone(phone)), ("em", email),
                     ("fn", _norm_first_name(first_name)), ("db", _norm_dob(dob) if META_SEND_DOB else None),
                     ("ge", _norm_gender(gender))):
        h = _sha256(val)
        if h:
            ud[key] = [h]
    for key, val in (("fbc", fbc), ("fbp", fbp), ("client_user_agent", client_user_agent),
                     ("client_ip_address", client_ip_address)):
        if val:
            ud[key] = val
    return ud


def send_meta_event(event_name, event_id, *, value=None, currency="INR", order_id=None,
                    source_url=None, content_type="product", user_data=None,
                    site=None):
    """Send one event to Meta's Conversions API. Never raises; no-op without a token
    for `site` (see meta_dest).

    `event_id` is the dedup key: Meta keeps one event per (event_name, event_id), so the same
    report id can be used for all four funnel events, and a repeat (a second "Unlock" tap, the
    webhook and /api/verify both settling one payment) is counted once. Set META_TEST_EVENT_CODE
    to route events to Events Manager -> Test Events while verifying; unset it for production."""
    pixel_id, token = meta_dest(site)
    if not token or event_name not in META_EVENTS:
        return
    custom = {"content_type": content_type, "currency": currency}
    if value is not None:
        custom["value"] = float(value)
    if order_id:
        custom["order_id"] = str(order_id)
    payload = {
        "data": [{
            "event_name": event_name,
            "event_time": int(time.time()),
            "event_id": event_id,
            "action_source": "website",
            "event_source_url": source_url or f"{PUBLIC_BASE_URL}/report/{event_id}",
            "user_data": user_data or {},
            "custom_data": custom,
        }],
    }
    test_code = os.getenv("META_TEST_EVENT_CODE", "")
    if test_code:
        payload["test_event_code"] = test_code
    url = f"https://graph.facebook.com/{META_API_VERSION}/{pixel_id}/events"
    headers = {"Content-Type": "application/json",
               "Authorization": f"Bearer {token}"}   # header, not ?access_token=, so it never lands in a URL log
    try:
        status, body = _post_json(url, payload, headers)
        if status >= 300:
            logger.error("[capi] Meta %s %s -> %s %s", event_name, event_id, status, body[:300])
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:400]   # Meta explains a 400 in the body
        except Exception:
            pass
        logger.error("[capi] Meta %s %s -> %s %s", event_name, event_id, e.code, detail)
    except Exception as e:
        logger.error("[capi] Meta %s failed for %s: %s", event_name, event_id, e)


def _meta_purchase(rid, value, currency, phone, email,
                   fbc=None, fbp=None, client_user_agent=None,
                   client_ip_address=None, source_url=None,
                   first_name=None, dob=None, gender=None, order_id=None, site=None):
    send_meta_event(
        "Purchase", rid, value=value, currency=currency, order_id=order_id,
        source_url=source_url, site=site,
        user_data=meta_user_data(phone=phone, email=email, first_name=first_name,
                                 dob=dob, gender=gender, fbc=fbc, fbp=fbp,
                                 client_user_agent=client_user_agent,
                                 client_ip_address=client_ip_address))


def _ga4_client_id(rid, ga_client_id):
    """Prefer the browser's GA client id (captured at checkout) so the server
    purchase ties to the user's session/source. When it isn't available (e.g.
    the webhook path has no browser context), fall back to a STABLE id derived
    from the report id — dedup still holds via transaction_id, but session
    attribution is lost for that event."""
    if ga_client_id:
        return ga_client_id
    n = int(hashlib.sha256(rid.encode()).hexdigest()[:12], 16)
    return f"555.{n}"


def _ga4_purchase(rid, value, currency, ga_client_id):
    if not GA4_API_SECRET:
        return
    payload = {
        "client_id": _ga4_client_id(rid, ga_client_id),
        "non_personalized_ads": False,
        "events": [{
            "name": "purchase",
            "params": {
                "transaction_id": rid,             # GA4 dedups purchase on this
                "currency": currency,
                "value": float(value),
            },
        }],
    }
    url = (f"https://www.google-analytics.com/mp/collect"
           f"?measurement_id={urllib.parse.quote(GA4_MEASUREMENT_ID)}"
           f"&api_secret={urllib.parse.quote(GA4_API_SECRET)}")
    try:
        status, body = _post_json(url, payload)
        if status >= 300:
            logger.error("[ga4mp] purchase %s -> %s %s", rid, status, body[:300])
    except Exception as e:
        logger.error("[ga4mp] purchase failed for %s: %s", rid, e)


def _linkedin_purchase(rid, value, currency, email,
                       li_fat_id=None, client_ip_address=None):
    """Stream a Purchase to LinkedIn's Conversions API.

    POST /rest/conversionEvents, one event per call. `eventId` is the report id,
    the same value the browser Insight Tag sends as {event_id: rid} — LinkedIn
    dedups on it and keeps the browser copy, so a sale is counted once even when
    both fire.

    NOTE the identifier list deliberately omits phone: LinkedIn has no hashed-
    phone id type (see module docstring). An event with no usable identifier is
    dropped here rather than sent, because LinkedIn rejects it with a 400 and an
    unmatched event cannot be attributed anyway.
    """
    if not (LINKEDIN_CAPI_TOKEN and LINKEDIN_CONV_PURCHASE_CAPI):
        return
    user_ids = []
    em = _sha256(email)
    if em:
        user_ids.append({"idType": "SHA256_EMAIL", "idValue": em})
    if li_fat_id:
        user_ids.append({"idType": "LINKEDIN_FIRST_PARTY_ADS_TRACKING_UUID",
                         "idValue": li_fat_id})
    if client_ip_address:
        user_ids.append({"idType": "PLAINTEXT_IP_ADDRESS",
                         "idValue": client_ip_address})
    if not user_ids:
        logger.info("[li-capi] purchase %s skipped - no LinkedIn-usable identifier", rid)
        return
    payload = {
        "conversion": f"urn:lla:llaPartnerConversion:{LINKEDIN_CONV_PURCHASE_CAPI}",
        # epoch MILLISECONDS, and LinkedIn rejects anything older than 90 days.
        "conversionHappenedAt": int(time.time() * 1000),
        "conversionValue": {"currencyCode": currency,
                            "amount": f"{float(value):.2f}"},   # amount is a string
        "eventId": rid,
        "user": {"userIds": user_ids},
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {LINKEDIN_CAPI_TOKEN}",
        "LinkedIn-Version": LINKEDIN_API_VERSION,
        "X-Restli-Protocol-Version": "2.0.0",
    }
    try:
        status, body = _post_json("https://api.linkedin.com/rest/conversionEvents",
                                  payload, headers)
        if status >= 300:
            logger.error("[li-capi] purchase %s -> %s %s", rid, status, body[:300])
    except urllib.error.HTTPError as e:
        # LinkedIn puts the useful validation detail in the response body
        # ("must contain one of these fields...", "Conversion time should be
        # within 90 days", version sunset notices) - log it or debugging is blind.
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:400]
        except Exception:
            pass
        logger.error("[li-capi] purchase %s -> %s %s", rid, e.code, detail)
    except Exception as e:
        logger.error("[li-capi] purchase failed for %s: %s", rid, e)


def _oaiq_purchase(rid, source_url=None):
    """Stream a Purchase (order_created) to OpenAI's Conversions API.
    Server-side backstop for the browser oaiq('measure','order_created') fire.
    Dedup: event id = report id, same value the browser pixel would send."""
    if not (OAIQ_CAPI_TOKEN and OAIQ_PIXEL_ID):
        return
    payload = {
        "validate_only": False,
        "events": [{
            "id": rid,
            "type": "order_created",
            "timestamp_ms": int(time.time() * 1000),
            "source_url": source_url or f"{PUBLIC_BASE_URL}/report/{rid}",
            "action_source": "web",
            "data": {"type": "contents"},
        }],
    }
    url = f"https://bzr.openai.com/v1/events?pid={urllib.parse.quote(OAIQ_PIXEL_ID)}"
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {OAIQ_CAPI_TOKEN}",
    }
    try:
        status, body = _post_json(url, payload, headers)
        if status >= 300:
            logger.error("[oaiq-capi] purchase %s -> %s %s", rid, status, body[:300])
    except Exception as e:
        logger.error("[oaiq-capi] purchase failed for %s: %s", rid, e)


def _x_purchase(rid, phone=None, email=None, twclid=None,
                client_user_agent=None, client_ip_address=None, value=None, source_url=None):
    """Stream a Purchase to X's Conversion API.
    Server-side backstop for the browser twq('event','tw-rgvp6-rix10') fire.
    Dedup: conversion_id = report id, same value the browser pixel sends.
    Dormant until X_PIXEL_TOKEN is set."""
    if not (X_PIXEL_TOKEN and X_PIXEL_ID and X_EVENT_PURCHASE):
        return
    identifiers = {}
    if twclid:
        identifiers["twclid"] = twclid
    em = _sha256(email)
    if em:
        identifiers["hashed_email"] = em
    ph = _norm_phone(phone)
    if ph:
        identifiers["hashed_phone_number"] = hashlib.sha256(
            ("+%s" % ph).encode()).hexdigest()
    if client_ip_address:
        identifiers["ip_address"] = client_ip_address
    if client_user_agent:
        identifiers["user_agent"] = client_user_agent
    if not identifiers:
        logger.warning("[x-capi] purchase %s skipped — no identifiers", rid)
        return
    payload = {
        "conversions": [{
            "conversion_time": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()),
            "event_id": X_EVENT_PURCHASE,
            "event_source_url": source_url or f"{PUBLIC_BASE_URL}/report/{rid}",
            "conversion_id": rid,
            "identifiers": [identifiers],
        }],
    }
    if value is not None:   # X's API takes the amount as a string, e.g. "499.00"
        payload["conversions"][0]["value"] = "%.2f" % value
    url = f"https://ads-api.x.com/12/measurement/conversions/{X_PIXEL_ID}"
    headers = {
        "Content-Type": "application/json",
        "X-Pixel-Token": X_PIXEL_TOKEN,
    }
    try:
        status, body = _post_json(url, payload, headers)
        if status >= 300:
            logger.error("[x-capi] purchase %s -> %s %s", rid, status, body[:300])
    except Exception as e:
        logger.error("[x-capi] purchase failed for %s: %s", rid, e)


def track_purchase(rid, value=499, currency="INR", phone=None, email=None,
                   ga_client_id=None, fbc=None, fbp=None,
                   client_user_agent=None, client_ip_address=None,
                   li_fat_id=None, twclid=None, source_url=None,
                   first_name=None, dob=None, gender=None, order_id=None, site=None):
    """Fire a Purchase to Meta CAPI + GA4 MP + LinkedIn CAPI + OpenAI CAPI + X CAPI.
    No-op unless a secret is set. Never raises — safe to hand to a payment
    background task. Do NOT call for free-pass unlocks (no real revenue; the
    browser skips them too).

    `rid` is used as the event id / transaction id on every platform. A product whose
    report id is a private link token passes a one-way hash here instead (Numerology:
    mulank_payment.numerology_event_id) and an explicit `source_url`, so the private id
    never reaches a vendor. `source_url` defaults to <site>/report/{rid}, so every other
    product is unchanged.

    Each destination is wrapped separately so one network failure cannot stop
    the others from reporting the same sale."""
    if not enabled():
        return
    for fire in (
        lambda: _meta_purchase(rid, value, currency, phone, email,
                               fbc=fbc, fbp=fbp,
                               client_user_agent=client_user_agent,
                               client_ip_address=client_ip_address,
                               source_url=source_url, first_name=first_name,
                               dob=dob, gender=gender, order_id=order_id, site=site),
        lambda: _ga4_purchase(rid, value, currency, ga_client_id),
        lambda: _linkedin_purchase(rid, value, currency, email,
                                   li_fat_id=li_fat_id,
                                   client_ip_address=client_ip_address),
        lambda: _oaiq_purchase(rid, source_url=source_url),
        lambda: _x_purchase(rid, phone, email, twclid=twclid,
                            client_user_agent=client_user_agent,
                            client_ip_address=client_ip_address, value=value,
                            source_url=source_url),
    ):
        try:
            fire()
        except Exception as e:                      # never break the caller
            logger.error("[tracking] track_purchase failed for %s: %s", rid, e)
