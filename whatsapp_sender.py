"""WhatsApp sending seam: the AiSensy `report_message` template (API Campaign API v2).

send_whatsapp() returns True only when AiSensy accepted (queued) the message. False is either a
quiet skip (AISENSY_API_KEY / AISENSY_CAMPAIGN not set: CI and local) or a failure; callers tell
them apart with aisensy_ready() and read the reason via last_result(). It never raises.
"""
import json
import logging
import os
import socket
import threading
import urllib.error
import urllib.request

from winback import CHECKOUT, LEAD, SendError

logger = logging.getLogger(__name__)
AISENSY_URL = "https://backend.aisensy.com/campaign/t1/api/v2"
_noted = False
_tl = threading.local()


def aisensy_ready() -> bool:
    return bool(os.getenv("AISENSY_API_KEY") and os.getenv("AISENSY_CAMPAIGN"))


def last_result() -> dict:
    """This thread's last send: {"id": submitted_message_id} on success, {"error": reason} on failure."""
    return getattr(_tl, "r", {})


def _clean(v) -> str:
    """Meta rejects newlines/tabs in template params."""
    return " ".join(str(v).split())


def send_whatsapp(to_phone: str, *, text: str | None = None, pdf_url: str | None = None,
                  rid: str | None = None, params: list | None = None, name: str | None = None,
                  campaign: str | None = None) -> bool:
    """Send the report_message template. params = [name, amount, view_url, pdf_url] in {{1}}..{{4}}
    order. `text` and `pdf_url` are ignored (kept so old callers/mocks still work). `campaign`
    overrides AISENSY_CAMPAIGN (the USD reports' template, AISENSY_CAMPAIGN_INTL)."""
    global _noted
    _tl.r = {}
    if not (aisensy_ready() and params):
        if not _noted:
            _noted = True
            logger.info("WhatsApp sender not configured")
        return False
    body = {"apiKey": os.getenv("AISENSY_API_KEY"), "campaignName": campaign or os.getenv("AISENSY_CAMPAIGN"),
            "destination": "".join(c for c in str(to_phone) if c.isdigit()),
            "userName": _clean(name or params[0])[:256], "templateParams": [_clean(p) for p in params]}
    req = urllib.request.Request(AISENSY_URL, json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    info = {}
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            info = json.loads(r.read() or b"{}")
        if str(info.get("success")).lower() == "true" and info.get("submitted_message_id"):
            _tl.r = {"id": str(info["submitted_message_id"])}
            return True
        reason = "rejected"
    except urllib.error.HTTPError as e:
        try:
            info = json.loads(e.read() or b"{}")
        except Exception:
            info = {}
        reason = f"http_{e.code}"
    except Exception as e:                              # timeout, DNS, bad JSON: never into the caller
        reason = e.__class__.__name__
    detail = f"{reason} errorCode={info.get('errorCode')} aisTraceId={info.get('aisTraceId')}"
    logger.error("[aisensy] send failed for %s: %s", rid, detail)   # never the key or the phone
    _tl.r = {"error": detail}
    return False


# ---- follow-up messages (winback.py): templates `checkout` and `lead_dropoff` ----
CAMPAIGN_ENV = {CHECKOUT: "AISENSY_CHECKOUT_CAMPAIGN", LEAD: "AISENSY_LEAD_CAMPAIGN"}


def followup_ready(flow) -> bool:
    """On only when the owner set this flow's campaign name."""
    return bool((os.getenv("AISENSY_API_KEY") or "").strip() and (os.getenv(CAMPAIGN_ENV[flow]) or "").strip())


def _post(body) -> str:
    """POST one campaign message. Returns AiSensy's message id, or raises winback.SendError.
    retry=True only when the message surely did not go out. stop=True when the next person would fail
    too: our account or campaign (key, credits, not live, wrong parameters), or AiSensy is down."""
    req = urllib.request.Request(AISENSY_URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        try:
            info = json.loads(e.read() or b"{}")
        except Exception:
            info = {}
        info = info if isinstance(info, dict) else {}
        msg = str(info.get("errorMessage") or info.get("message") or "")
        detail = f"http_{e.code} errorCode={info.get('errorCode')} aisTraceId={info.get('aisTraceId')}"
        low = msg.lower()
        if e.code == 400 and "opted" in low:            # "This Contact is Opted-out": the one documented personal refusal
            raise SendError("opted out " + detail) from None
        if e.code >= 500:                               # it may have been accepted before the error
            raise SendError("unknown outcome " + detail, stop=True) from None
        # any other 400 is the account, the campaign, the parameters or a bad number: stop, at most 3 tries
        raise SendError(detail, retry=True, stop=True, free=e.code != 400) from None
    except urllib.error.URLError as e:
        if isinstance(e.reason, (socket.gaierror, ConnectionRefusedError)):     # never connected
            raise SendError("no connection", retry=True, stop=True, free=True) from None
        raise SendError("unknown outcome " + e.reason.__class__.__name__, stop=True) from None
    except Exception as e:                              # e.g. a timeout while reading the reply
        raise SendError("unknown outcome " + e.__class__.__name__, stop=True) from None
    try:
        info = json.loads(raw or b"{}")
    except ValueError:
        raise SendError("unknown outcome: unreadable reply", stop=True) from None
    if str(info.get("success")).lower() == "true":
        return str(info.get("submitted_message_id") or "accepted without id")
    raise SendError(f"rejected errorCode={info.get('errorCode')}", retry=True, stop=True)


def send_followup(flow, to_phone: str, params: list, path: str, *, rid: str | None = None) -> str:
    """Send one follow-up. params = [first name, product name] = {{1}}, {{2}}; path = {{3}}, the button's
    text after https://axtroshastra.com/. Raises winback.SendError."""
    if not followup_ready(flow):
        raise SendError("not configured", retry=True, stop=True, free=True)
    values = [_clean(p) for p in params] + [path]
    try:
        return _post({"apiKey": os.environ["AISENSY_API_KEY"].strip(),
                      "campaignName": os.environ[CAMPAIGN_ENV[flow]].strip(),
                      "destination": "".join(c for c in str(to_phone) if c.isdigit()),
                      "userName": values[0][:256], "templateParams": values})
    except SendError as e:
        logger.error("[aisensy] %s failed for %s: %s", flow, rid, e.detail)     # never the key or the phone
        raise
