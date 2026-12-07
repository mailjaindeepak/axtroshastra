"""WhatsApp sending seam. No sender is configured yet, so this does nothing.

send_whatsapp() returns True only when a message was handed to a sender. False is a quiet
skip (not a failure): callers must not log an error, retry, alert or mark anything failed.
"""
import logging

logger = logging.getLogger(__name__)
_noted = False


def send_whatsapp(to_phone: str, *, text: str | None = None, pdf_url: str | None = None,
                  rid: str | None = None) -> bool:
    global _noted
    if not _noted:
        _noted = True
        logger.info("WhatsApp sender not configured")
    return False
