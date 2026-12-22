"""Fulfilment of a PAID Mulank report: render the report, cache the PDF, and record where it stands.

Entitlement is the report's paid status (set only by the verified payment flow). Everything here is
idempotent and safe to repeat: the PDF cache is keyed by the report id, a retry never charges anyone,
and the customer's WhatsApp number gets one message with the report link the first time the report is ready (only when a WhatsApp sender is configured). State lives in report_data.meta.fulfilment and holds no personal data.
"""
import json
import logging
from datetime import date, datetime, timezone

import db_v2
import mulank_content
import mulank_payment as mp
import mulank_preorder
import mulank_tracking
import numerology_report
import reports_v2
import whatsapp_sender

logger = logging.getLogger("axtroshastra")
READY, PENDING, FAILED = "ready", "pending", "failed"
EMAIL_TRIES = 6                        # a /us/numerology report email is retried this many times (5 minutes apart)
AWAITING = "awaiting_content"          # a pre-order whose report cannot be produced yet (content not approved and complete)


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_state(payload: dict) -> dict:
    return dict(((payload or {}).get("meta") or {}).get("fulfilment") or {"status": PENDING, "attempts": 0})


def _record(conn, rid: str, status: str, error: str = "", **extra) -> dict:
    rec = db_v2.get_report(conn, rid)
    data = (rec or {}).get("report_data") or {}
    state = dict((data.get("meta") or {}).get("fulfilment") or {"attempts": 0})
    attempts = int(state.get("attempts") or 0)
    if not (status == READY and state.get("status") == READY):
        attempts += 1
    state.update(status=status, last_error=error, updated=_now(), attempts=attempts, **extra)
    data.setdefault("meta", {})["fulfilment"] = state
    with conn.cursor() as cur:
        cur.execute("UPDATE reports SET report_data=%s WHERE id=%s", (json.dumps(data), rid))
    conn.commit()
    return state


def prepared_on(payload: dict):
    """The date the report was first fulfilled. Once set, every render (web page and PDF) uses it, so a delivered
    report never changes later (personal years and the "prepared" date stay as delivered)."""
    raw = get_state(payload).get("prepared_on")
    try:
        return date.fromisoformat(raw) if raw else None
    except (TypeError, ValueError):
        return None


def render(rec: dict, today=None):
    """Production render for a stored Mulank report (raises ReportNotAvailable / ContentMissing)."""
    p = rec["payload"]
    y, m, d = (int(x) for x in p["dob"].split("-"))
    freeze = today or prepared_on(p)
    if p.get("product") == "numerology_blueprint":
        import blueprint_report
        return blueprint_report.build_report(d, m, y, p.get("name") or "",
                                             today=freeze, narrative=p.get("narrative"))
    return numerology_report.build_report(d, m, y, p.get("name") or "", today=freeze)


def _email_us(conn, rid: str, rec: dict, state: dict) -> dict:
    """A /us/numerology buyer gets the report by email (WhatsApp is optional there): once, with the private link and
    the PDF. India buyers are unchanged (WhatsApp only). A failed send never affects the report: it is counted in
    `em_tries` and retried by the USD recovery loop (mulank_recovery.unsent_us_emails), up to EMAIL_TRIES times."""
    import numerology_us
    if state.get("em") or not numerology_us.is_us(rec) or mp.is_demo_unlock(rec.get("payload")):
        return state
    import api
    import delivery
    import pdfgen
    email = ((rec["payload"].get("meta") or {}).get("_email") or "").strip()
    if not (email and api.PUBLIC_BASE_URL and delivery.email_configured()):
        return state
    pdf = pdfgen.get_cached(rid)
    subject, body = numerology_us.email_text(rec["payload"].get("name") or "",
                                             f"{api.PUBLIC_BASE_URL}/en/numerology/report/{rid}", has_pdf=bool(pdf))
    try:
        sent = delivery.send_email(email, subject, body, pdf,
                                   pdf_name="Axtroshastra-Numerology-Report.pdf")
    except Exception as e:
        logger.error("[mulank] email delivery failed: %s", e.__class__.__name__)
        sent = False
    if not sent:
        logger.error("[mulank] email delivery not accepted for a US report")
        return _record(conn, rid, READY, em_tries=int(state.get("em_tries") or 0) + 1)
    return _record(conn, rid, READY, em=_now())


def _ready(conn, rid: str, rec: dict, prepared: str) -> dict:
    """Record READY, then (once, and only when delivery is configured) tell the customer on WhatsApp (and, for a
    /us/numerology report, by email). A failed send never affects the report."""
    state = _record(conn, rid, READY, prepared_on=prepared)
    state = _email_us(conn, rid, rec, state)
    if state.get("wa") or mp.is_demo_unlock(rec.get("payload")):      # a demo unlock never messages the number on the report
        return state
    import api
    if not (api.PUBLIC_BASE_URL and rec.get("user_phone")):
        return state
    name = (rec["payload"].get("name") or "").strip() or "there"
    link = f"{api.PUBLIC_BASE_URL}/en/numerology/report/{rid}"
    extra = {}
    if mp.price_of(rec)[1] != mp.MULANK_CURRENCY:
        # The India template says "Namaste ... ji" and prints a rupee sign: a USD buyer gets the international template
        # (AISENSY_CAMPAIGN_INTL, as api.send_whatsapp_report), or no WhatsApp at all while it is unset.
        import os
        intl = (os.getenv("AISENSY_CAMPAIGN_INTL") or "").strip()
        if not intl:
            return state
        extra["campaign"] = intl
    try:
        sent = whatsapp_sender.send_whatsapp(rec["user_phone"], rid=rid, name=name,
                                             params=api._wa_params(rid, name, link, f"{link}.pdf"), **extra)
    except Exception as e:
        logger.error("[mulank] whatsapp delivery failed: %s", e.__class__.__name__)
        return state
    if not sent:                                                      # no sender configured: quiet skip
        return state
    return _record(conn, rid, READY, wa=_now())


def run_fulfilment(rid: str) -> dict:
    """Generate (or confirm) the PDF for a paid report and record the outcome. Never raises, never charges,
    safe to call any number of times. Returns the recorded state."""
    import pdfgen
    conn = db_v2.get_conn()
    try:
        rec = reports_v2.read_report(conn, rid)
        if not rec or rec.get("product") != mp.PRODUCT or not rec["paid"]:
            return {"status": "not_paid"}
        if pdfgen.get_cached(rid):
            return _ready(conn, rid, rec, (prepared_on(rec["payload"]) or mulank_content._today()).isoformat())
        freeze = prepared_on(rec["payload"]) or mulank_content._today()
        if rec["payload"].get("product") == "numerology_blueprint" and not rec["payload"].get("narrative"):
            try:
                import narrative
                import numerology
                p = rec["payload"]
                y, m, d = (int(x) for x in p["dob"].split("-"))
                full = numerology.compute_numerology_blueprint(d, m, y, p.get("name") or "", today=freeze)
                full["product"] = "numerology_blueprint"
                narr_dict = narrative.generate_narrative(full)
                if narr_dict:
                    rec["payload"]["narrative"] = narr_dict
                    with conn.cursor() as cur:
                        cur.execute("UPDATE reports SET report_data=%s WHERE id=%s",
                                    (json.dumps(rec["payload"]), rid))
                    conn.commit()
            except Exception as e:
                logger.warning("[mulank] narrative generation failed, using bank fallback: %s", e)
        try:
            html = render(rec, freeze)["html"]
        except (numerology_report.ReportNotAvailable, numerology_report.ContentMissing) as e:
            if mulank_preorder.get(rec["payload"]):
                return _record(conn, rid, AWAITING, "content_not_ready")      # expected for a pre-order; not an error
            logger.error("[mulank] paid report cannot be rendered (content): %s", e.__class__.__name__)
            return _record(conn, rid, FAILED, "content_unavailable")
        except Exception as e:
            logger.error("[mulank] paid report render failed: %s", e.__class__.__name__)
            return _record(conn, rid, FAILED, "render_failed")
        import numerology_us
        data = None
        try:
            # a US buyer's PDF goes through the same US pass as their on-screen report (names, spelling, dates)
            data = pdfgen.get_or_generate(rid, numerology_us.localize(html) if numerology_us.is_us(rec) else html)
        except Exception as e:
            logger.error("[mulank] pdf generation failed: %s", e.__class__.__name__)
        if not data:
            return _record(conn, rid, FAILED, "pdf_unavailable")
        return _ready(conn, rid, rec, freeze.isoformat())
    finally:
        conn.close()


def schedule(rid: str, background) -> None:
    """Called once per paid report by the payment flow. Runs after the response; failures are recorded, not raised."""
    logger.info("[mulank] paid, starting fulfilment")
    if background is not None:
        background.add_task(run_fulfilment, rid)
        background.add_task(mulank_tracking.run, rid)      # server Purchase; once per paid report, same path as fulfilment
    else:
        run_fulfilment(rid)
        mulank_tracking.run(rid)
