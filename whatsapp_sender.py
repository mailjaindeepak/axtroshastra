"""WhatsApp sending seam: the AiSensy `report_message` template (API Campaign API v2).

send_whatsapp() returns True only when AiSensy accepted (queued) the message. False is either a
quiet skip (AISENSY_API_KEY / AISENSY_CAMPAIGN not set: CI and local) or a failure; callers tell
them apart with aisensy_ready() and read the reason via last_result(). It never raises.
"""
import json
import logging
import os
import threading
import urllib.error
import urllib.request

logger = logging.getLogger(__name__)
AISENSY_URL = "https://backend.aisensy.com/campaign/t1/api/v2"
_noted = False
_tl = threading.local()


def aisensy_ready() -> bool:
    return bool(os.getenv("AISENSY_API_KEY") and os.getenv("AISENSY_CAMPAIGN"))


def last_result() -> dict:
    """This thread's last send: {"id": submitted_message_id} on success, {"error": reason} on failure."""
    return getattr(_tl, "r", {})


def configured() -> bool:
    """Gate for the win-back job only. Stays False: winback's send_template below is still a stub
    (it has no template params), so the job must not claim customers yet."""
    return False


def send_template(to_phone: str, template: str, params: list, *, rid: str | None = None) -> bool:
    """STUB until win-back gets its own AiSensy campaign: it ignores `template` and `params`.
    Contract: False = quiet skip, never an error (a REAL provider failure should raise so
    winback.run_once records it as 'failed', not 'skipped')."""
    return send_whatsapp(to_phone, rid=rid)


def _clean(v) -> str:
    """Meta rejects newlines/tabs in template params."""
    return " ".join(str(v).split())


def send_whatsapp(to_phone: str, *, text: str | None = None, pdf_url: str | None = None,
                  rid: str | None = None, params: list | None = None, name: str | None = None) -> bool:
    """Send the report_message template. params = [name, amount, view_url, pdf_url] in {{1}}..{{4}}
    order. `text` and `pdf_url` are ignored (kept so old callers/mocks still work)."""
    global _noted
    _tl.r = {}
    if not (aisensy_ready() and params):
        if not _noted:
            _noted = True
            logger.info("WhatsApp sender not configured")
        return False
    body = {"apiKey": os.getenv("AISENSY_API_KEY"), "campaignName": os.getenv("AISENSY_CAMPAIGN"),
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
