"""AiSensy sender: mocked HTTP only (no real network, no real key)."""
import io
import json
import urllib.error

import api
import whatsapp_sender

BASE = "https://axtroshastra.example"
P = ["Asha", "499", f"{BASE}/report/r1", f"{BASE}/report/r1.pdf"]


class _Resp(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): return False


def _env(monkeypatch):
    monkeypatch.setenv("AISENSY_API_KEY", "k-test")
    monkeypatch.setenv("AISENSY_CAMPAIGN", "report_message")


def _http(monkeypatch, result):
    sent = []
    def fake(req, timeout=None):
        sent.append((json.loads(req.data), timeout))
        if isinstance(result, Exception):
            raise result
        return _Resp(json.dumps(result).encode())
    monkeypatch.setattr(whatsapp_sender.urllib.request, "urlopen", fake)
    return sent


def test_unconfigured_is_a_quiet_skip_without_http(monkeypatch):
    monkeypatch.delenv("AISENSY_API_KEY", raising=False)
    sent = _http(monkeypatch, {})
    assert whatsapp_sender.send_whatsapp("+919812340081", params=P) is False and sent == []


def test_request_body_and_success(monkeypatch):
    _env(monkeypatch)
    sent = _http(monkeypatch, {"success": "true", "submitted_message_id": "mid-1"})
    assert whatsapp_sender.send_whatsapp("+919812340082", params=["As\nha\t", "0", "u", "p"], name="As\nha") is True
    body, timeout = sent[0]
    assert body == {"apiKey": "k-test", "campaignName": "report_message", "destination": "919812340082",
                    "userName": "As ha", "templateParams": ["As ha", "0", "u", "p"]} and timeout == 10
    assert whatsapp_sender.last_result() == {"id": "mid-1"}


def test_http_error_returns_false_and_logs_trace_not_secrets(monkeypatch, caplog):
    _env(monkeypatch)
    err = urllib.error.HTTPError("u", 401, "x", {}, io.BytesIO(b'{"message":"Unauthorized","errorCode":"E1","aisTraceId":"T9"}'))
    _http(monkeypatch, err)
    assert whatsapp_sender.send_whatsapp("+919812340083", params=P, rid="r1") is False
    log = " ".join(r.getMessage() for r in caplog.records)
    assert "http_401" in log and "T9" in log and "k-test" not in log and "9812340083" not in log


def test_timeout_never_raises(monkeypatch):
    _env(monkeypatch)
    _http(monkeypatch, TimeoutError("slow"))
    assert whatsapp_sender.send_whatsapp("+919812340084", params=P) is False
    assert "TimeoutError" in whatsapp_sender.last_result()["error"]


def _marks(monkeypatch):
    marks = []
    monkeypatch.setattr(api, "PUBLIC_BASE_URL", BASE)
    monkeypatch.setattr(api, "_mark_sent", lambda rid, note="": marks.append(("sent", note)))
    monkeypatch.setattr(api, "_mark_failed", lambda rid, why: marks.append(("failed", why)))
    return marks


def test_report_send_marks_sent_with_message_id(client, monkeypatch):
    _env(monkeypatch)
    _http(monkeypatch, {"success": "true", "submitted_message_id": "mid-7"})
    marks = _marks(monkeypatch)
    assert api.send_whatsapp_report("9812340085", "rid_ai_1", "Asha") is True
    assert marks == [("sent", "auto: AiSensy accepted mid-7")]


def test_report_send_failure_marks_failed_and_does_not_raise(client, monkeypatch):
    _env(monkeypatch)
    _http(monkeypatch, TimeoutError())
    marks = _marks(monkeypatch)
    assert api.send_whatsapp_report("9812340086", "rid_ai_2", "Asha") is False
    assert marks[0][0] == "failed" and "TimeoutError" in marks[0][1]


def test_free_pass_sends_amount_zero(client, monkeypatch):
    _env(monkeypatch)
    sent = _http(monkeypatch, {"success": "true", "submitted_message_id": "m"})
    _marks(monkeypatch)
    api.send_whatsapp_report("9812340087", "rid_ai_3", "Asha")     # no captured payment row
    assert sent[0][0]["templateParams"][1] == "0"


def test_admin_resend_surfaces_the_failure(client, monkeypatch):
    _env(monkeypatch)
    _http(monkeypatch, TimeoutError())
    _marks(monkeypatch)
    monkeypatch.setattr(api, "_pregenerate_pdf_task", lambda rid: None)
    monkeypatch.setattr(api, "STATS_KEY", "test-stats-key")
    rec = {"paid": True, "user_phone": "+919812340088", "payload": {"product": "marriage", "meta": {"name": "A"}}}
    monkeypatch.setattr(api, "get_report", lambda r: rec)
    j = client.post("/api/resend_wa/rid_ai_4?key=test-stats-key").json()
    assert j["ok"] is False and "TimeoutError" in j["error"]
