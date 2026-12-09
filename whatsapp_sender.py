"""WhatsApp sending seam. No sender is configured yet, so this does nothing.

send_whatsapp() returns True only when a message was handed to a sender. False is a quiet
skip (not a failure): callers must not log an error, retry, alert or mark anything failed.
"""
import logging

logger = logging.getLogger(__name__)
_noted = False


def configured() -> bool:
    """True once a real sender exists. The win-back job runs only when this is True, so no
    customer is 'used up' (claimed) while nothing can actually be sent."""
    return False


def send_template(to_phone: str, template: str, params: list, *, rid: str | None = None) -> bool:
    """STUB until a real sender is wired: it ignores `template` and `params` and only calls the
    do-nothing send_whatsapp(). The real version sends the approved template (e.g. the AiSensy
    campaign) with its ordered params. Contract: False = quiet skip, never an error (a REAL provider
    failure should raise so winback.run_once records it as 'failed', not 'skipped')."""
    return send_whatsapp(to_phone, rid=rid)


def send_whatsapp(to_phone: str, *, text: str | None = None, pdf_url: str | None = None,
                  rid: str | None = None) -> bool:
    global _noted
    if not _noted:
        _noted = True
        logger.info("WhatsApp sender not configured")
    return False
