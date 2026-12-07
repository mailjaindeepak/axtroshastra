"""WhatsApp delivery (api.send_whatsapp_report) + admin re-send.

No WhatsApp sender is configured yet: whatsapp_sender.send_whatsapp is a no-op that
returns False. These tests pin that the flow still calls it in the right places, with
the right arguments, and that a False result is a quiet skip (no error log, no
exception, nothing marked sent). Paid-report delivery still completes by page/PDF/email.
"""
import logging

import api
import whatsapp_sender

BASE = "https://axtroshastra.example"


def _spy(monkeypatch, result=False):
    calls = []
    monkeypatch.setattr(whatsapp_sender, "send_whatsapp",
                        lambda to, **kw: calls.append((to, kw)) or result)
    monkeypatch.setattr(api, "PUBLIC_BASE_URL", BASE)
    return calls


def test_report_send_passes_link_and_pdf_url_when_pdf_cached(client, monkeypatch):
    calls = _spy(monkeypatch)
    monkeypatch.setattr(api.pdfgen, "get_cached", lambda rid: b"%PDF-1.4 fake")
    api.send_whatsapp_report("+919812340071", "rid_wa_1", "Asha", "marriage")
    assert len(calls) == 1
    to, kw = calls[0]
    assert to == "+919812340071" and kw["rid"] == "rid_wa_1"
    assert kw["pdf_url"] == f"{BASE}/report/rid_wa_1.pdf"
    assert f"{BASE}/report/rid_wa_1" in kw["text"] and "Asha" in kw["text"]


def test_report_send_has_no_pdf_url_when_pdf_not_ready(client, monkeypatch):
    calls = _spy(monkeypatch)
    monkeypatch.setattr(api.pdfgen, "get_cached", lambda rid: None)
    api.send_whatsapp_report("9812340072", "rid_wa_2", "Vikram", "marriage")
    assert calls[0][0] == "+919812340072" and calls[0][1]["pdf_url"] is None


def test_text_send_calls_sender_with_report_link(client, monkeypatch):
    calls = _spy(monkeypatch)
    api.send_whatsapp_text("9812340073", "rid_wa_3", "Asha")
    assert len(calls) == 1 and f"{BASE}/report/rid_wa_3" in calls[0][1]["text"]


def test_false_from_sender_is_a_quiet_skip(client, monkeypatch, caplog):
    _spy(monkeypatch, result=False)
    monkeypatch.setattr(api, "_mark_sent", lambda rid: (_ for _ in ()).throw(AssertionError("marked sent")))
    with caplog.at_level(logging.DEBUG):
        assert api.send_whatsapp_report("9812340074", "rid_wa_4", "Asha") is False
        api.send_whatsapp_text("9812340074", "rid_wa_4", "Asha")
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_true_from_sender_marks_sent(client, monkeypatch):
    _spy(monkeypatch, result=True)
    marked = []
    monkeypatch.setattr(api, "_mark_sent", marked.append)
    assert api.send_whatsapp_report("9812340075", "rid_wa_5", "Asha") is True
    assert marked == ["rid_wa_5"]


def test_real_noop_sender_returns_false_and_logs_once(caplog):
    monkey_noted = whatsapp_sender._noted
    whatsapp_sender._noted = False
    try:
        with caplog.at_level(logging.DEBUG):
            assert whatsapp_sender.send_whatsapp("+919812340076", text="x") is False
            assert whatsapp_sender.send_whatsapp("+919812340076", text="x") is False
        msgs = [r for r in caplog.records if r.name == "whatsapp_sender"]
        assert len(msgs) == 1 and msgs[0].levelno == logging.INFO
    finally:
        whatsapp_sender._noted = monkey_noted


def test_paid_report_delivery_completes_without_sender(client, monkeypatch, caplog):
    """Paid report with the real no-op sender: PDF + email steps run, the sender is called
    for the popup number only, and nothing errors, retries or alerts."""
    sender_calls = []
    real = whatsapp_sender.send_whatsapp
    monkeypatch.setattr(whatsapp_sender, "send_whatsapp",
                        lambda to, **kw: sender_calls.append(to) or real(to, **kw))
    monkeypatch.setattr(api, "PUBLIC_BASE_URL", BASE)
    monkeypatch.setattr(api, "_pregenerate_pdf_task", lambda rid: None)
    rid = client.post("/api/kundli", json=KUNDLI).json()["report_id"]
    with caplog.at_level(logging.DEBUG):
        api._deliver_paid_report(rid, popup_phone="+919812340077", pay_phone="+919812340078")
    assert sender_calls == ["+919812340077"]          # popup number, never the payer's
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]


# ---------------------------------------------------- admin re-send
KUNDLI = {"name": "Resend Buyer", "dob": "1990-05-10", "tob": "09:20",
          "time_quality": "T0", "place": "Delhi", "gender": "male"}


def test_resend_wa_calls_send_for_paid_report_with_phone(client, monkeypatch, pay_webhook):
    rid = client.post("/api/kundli", json=KUNDLI).json()["report_id"]
    # Keep the webhook's own background delivery a no-op & fast.
    monkeypatch.setattr(api, "_pregenerate_pdf_task", lambda rid: None)
    # Popup number (mandatory in production) — this is where the report must go.
    client.post("/api/order", json={"report_id": rid, "phone": "9876500055"})
    # The customer pays from a DIFFERENT number — must be ignored for delivery.
    pay_webhook(client, rid, "pay_resend_1", "+919812345678", "buyer@example.com")

    # Now record what resend_wa hands to the sender.
    calls = []
    monkeypatch.setattr(api, "send_whatsapp_report",
                        lambda *a, **k: calls.append((a, k)) or True)

    r = client.post(f"/api/resend_wa/{rid}?key=test-stats-key")
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is True
    assert len(calls) == 1, "send_whatsapp_report must fire exactly once"
    args, _ = calls[0]
    assert args[0] == "+919876500055"     # the POPUP number, NEVER the payment number
    assert args[1] == rid


def test_resend_wa_paid_report_without_phone(client, monkeypatch):
    """A paid report that has no phone at all -> explicit no_phone_on_report."""
    monkeypatch.setattr(api, "_pregenerate_pdf_task", lambda rid: None)

    def _boom(*a, **k):
        raise AssertionError("must not attempt to send with no phone")

    monkeypatch.setattr(api, "send_whatsapp_report", _boom)

    rid = client.post("/api/kundli", json=KUNDLI).json()["report_id"]
    # demo-pay marks paid but records NO phone.
    assert client.post(f"/api/_demo_pay/{rid}").status_code == 200

    r = client.post(f"/api/resend_wa/{rid}?key=test-stats-key")
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": False, "error": "no_phone_on_report"}


def test_resend_wa_reports_no_sender_configured(client, monkeypatch):
    rid = client.post("/api/kundli", json=KUNDLI).json()["report_id"]
    monkeypatch.setattr(api, "_pregenerate_pdf_task", lambda rid: None)
    monkeypatch.setattr(api, "PUBLIC_BASE_URL", BASE)
    monkeypatch.setattr(api, "STATS_KEY", "test-stats-key")
    real = api.get_report
    monkeypatch.setattr(api, "get_report", lambda r: {**real(r), "paid": True, "user_phone": "+919876500056"})
    r = client.post(f"/api/resend_wa/{rid}?key=test-stats-key")
    assert r.status_code == 200 and r.json()["ok"] is False
    assert r.json()["error"] == "no_whatsapp_sender_configured"
