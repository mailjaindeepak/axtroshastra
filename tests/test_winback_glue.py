"""WhatsApp follow-ups outside the database logic: the AiSensy request and its error handling, the
on/off switches, the timer's fail-safe and the admin routes."""
import io
import json
import socket
import urllib.error
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

import api
import dashboard.store as store
import whatsapp_sender as ws
import winback
from winback import CHECKOUT, LEAD, SendError

KEY = "test-stats-key"


@pytest.fixture()
def on(monkeypatch):
    monkeypatch.setenv("WINBACK_ENABLED", "1")
    monkeypatch.setenv("AISENSY_API_KEY", "k-secret")
    monkeypatch.setenv("AISENSY_CHECKOUT_CAMPAIGN", "camp_checkout")
    monkeypatch.setenv("AISENSY_LEAD_CAMPAIGN", "camp_lead")


@pytest.fixture()
def off(monkeypatch):
    for v in ("AISENSY_CHECKOUT_CAMPAIGN", "AISENSY_LEAD_CAMPAIGN"):
        monkeypatch.delenv(v, raising=False)


def _reply(monkeypatch, body=b'{"success":"true","submitted_message_id":"m1"}', exc=None):
    sent = []
    def urlopen(req, timeout=None):
        sent.append(json.loads(req.data))
        if exc:
            raise exc
        return io.BytesIO(body)
    monkeypatch.setattr(ws.urllib.request, "urlopen", urlopen)
    return sent


def _http(code, msg=""):
    return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(json.dumps({"errorMessage": msg}).encode()))


@pytest.mark.parametrize("flow,campaign", [(CHECKOUT, "camp_checkout"), (LEAD, "camp_lead")])
def test_request_uses_the_flows_own_campaign_and_the_three_template_values(on, monkeypatch, flow, campaign):
    sent = _reply(monkeypatch)
    assert ws.send_followup(flow, "+91 98100 00001", ["Asha", "Life Blueprint"], "en/life-blueprint?rid=r1") == "m1"
    assert sent == [{"apiKey": "k-secret", "campaignName": campaign, "destination": "919810000001", "userName": "Asha",
                     "templateParams": ["Asha", "Life Blueprint", "en/life-blueprint?rid=r1"]}]


@pytest.mark.parametrize("exc,retry,stop", [
    (_http(400, "This Contact is Opted-out"), False, False),
    (_http(400, "Destination phone number is invalid"), True, True),
    (_http(400, "Your WhatsApp phone number is not connected"), True, True),
    (_http(400, "templateParams length mismatch"), True, True),
    (_http(401, "bad key"), True, True), (_http(402, "insufficient credits"), True, True),
    (_http(500), False, True), (_http(504), False, True), (_http(429), True, True),
    (urllib.error.URLError(socket.gaierror()), True, True),
    (urllib.error.URLError(TimeoutError()), False, True), (TimeoutError(), False, True)])
def test_failures_are_classified(on, monkeypatch, caplog, exc, retry, stop):
    _reply(monkeypatch, exc=exc)
    with pytest.raises(SendError) as e:
        ws.send_followup(LEAD, "+919810000002", ["A", "B"], "p", rid="r9")
    assert (e.value.retry, e.value.stop) == (retry, stop)
    assert e.value.free is (retry and "http_400" not in e.value.detail)
    for text in (caplog.text, e.value.detail):
        assert "k-secret" not in text and "9810000002" not in text


@pytest.mark.parametrize("body,retry", [(b'{"success":"false"}', True), (b"<html>", False)])
def test_a_200_that_is_not_a_success_is_a_failure(on, monkeypatch, body, retry):
    _reply(monkeypatch, body)
    with pytest.raises(SendError) as e:
        ws.send_followup(LEAD, "+919810000003", ["A", "B"], "p")
    assert e.value.retry is retry


def test_a_flow_without_a_campaign_name_never_reaches_the_network(on, monkeypatch):
    monkeypatch.setenv("AISENSY_LEAD_CAMPAIGN", " ")
    sent = _reply(monkeypatch)
    assert ws.followup_ready(CHECKOUT) and not ws.followup_ready(LEAD)
    with pytest.raises(SendError):
        ws.send_followup(LEAD, "+919810000004", ["A", "B"], "p")
    assert sent == []


class _Conn:
    def close(self):
        pass


def test_run_handles_checkout_first_and_passes_the_team_list(on, monkeypatch):
    seen = []
    monkeypatch.setattr(store, "team_sets", lambda db: ({"9000000001"}, {"boss@example.com"}))
    monkeypatch.setattr(api, "_winback_conn", _Conn)
    monkeypatch.setattr(api.winback, "run_once", lambda conn, flow, send, **kw: seen.append((flow, send.args, kw))
                        or {"capped": False, "failed": 0})
    api._winback_run_once()
    team = {"team_phones": {"9000000001"}, "team_emails": {"boss@example.com"}}
    assert seen == [(CHECKOUT, (CHECKOUT,), team), (LEAD, (LEAD,), team)]


def test_only_the_flow_that_is_on_runs(on, monkeypatch):
    seen = []
    monkeypatch.setenv("AISENSY_LEAD_CAMPAIGN", "")
    monkeypatch.setattr(store, "team_sets", lambda db: (set(), set()))
    monkeypatch.setattr(api, "_winback_conn", _Conn)
    monkeypatch.setattr(api.winback, "run_once", lambda conn, flow, send, **kw: seen.append(flow) or {"capped": False, "failed": 0})
    api._winback_run_once()
    assert seen == [CHECKOUT]


def test_run_is_skipped_when_the_team_list_cannot_be_read(on, monkeypatch):
    def boom(db):
        raise RuntimeError("dashboard db down")
    called = []
    monkeypatch.setattr(store, "team_sets", boom)
    monkeypatch.setattr(api.winback, "run_once", lambda *a, **k: called.append(1))
    with pytest.raises(RuntimeError):
        api._winback_run_once()
    assert called == []


def test_timer_stays_off_without_a_campaign(off, monkeypatch):
    monkeypatch.setattr(api, "_winback_started", False)
    api._start_winback()
    assert api._winback_started is False


def test_campaign_names_without_the_switch_message_nobody_but_allow_the_test_send(on, monkeypatch):
    monkeypatch.setenv("WINBACK_ENABLED", "")
    monkeypatch.setattr(api, "_winback_started", False)
    api._start_winback()
    assert api._winback_started is False
    ran = []
    monkeypatch.setattr(store, "team_sets", lambda db: ({"9810000006"}, set()))
    monkeypatch.setattr(api, "_winback_conn", _Conn)
    monkeypatch.setattr(api.winback, "run_once", lambda *a, **k: ran.append(1))
    api._winback_run_once()
    assert ran == []
    sent = _reply(monkeypatch)
    assert TestClient(api.app).post(f"/api/admin/followups/test?key={KEY}&flow=lead&last4=0006").json()["sent"] and len(sent) == 1


def test_timer_starts_once_when_switched_on(on, monkeypatch):
    started = []
    class T:
        def __init__(self, **k): started.append(k["name"])
        def start(self): pass
    monkeypatch.setattr(api, "_winback_started", False)
    monkeypatch.setattr(api.threading, "Thread", T)
    api._start_winback(); api._start_winback()
    assert started == ["winback"]


def test_admin_routes_need_the_key():
    c = TestClient(api.app)
    assert c.get("/api/admin/followups").status_code == 403
    assert c.post("/api/admin/followups/test?key=wrong&flow=lead&last4=0005").status_code == 403


def test_test_send_only_goes_to_a_team_number(on, monkeypatch):
    sent = _reply(monkeypatch)
    monkeypatch.setattr(store, "team_sets", lambda db: ({"9810000006"}, set()))
    c = TestClient(api.app)
    url = f"/api/admin/followups/test?key={KEY}&flow="
    assert c.post(url + "lead&last4=0007").status_code == 400
    assert c.post(url + "other&last4=0006").status_code == 400
    assert c.post(url + "lead&last4=").status_code == 400 and sent == []
    r = c.post(url + "lead&last4=0006")
    assert r.json() == {"sent": True, "to": "******0006", "id": "m1"}
    assert sent[0]["campaignName"] == "camp_lead" and sent[0]["destination"] == "919810000006"


def test_test_send_shows_why_it_failed(on, monkeypatch):
    _reply(monkeypatch, exc=_http(402))
    monkeypatch.setattr(store, "team_sets", lambda db: ({"9810000006"}, set()))
    r = TestClient(api.app).post(f"/api/admin/followups/test?key={KEY}&flow=checkout&last4=0006")
    assert r.status_code == 502 and "http_402" in r.json()["reason"]


def test_dry_run_lists_masked_people_and_sends_nothing(on, monkeypatch):
    """Real path: the form API saves a lead, the dry run shows it masked, nothing is sent."""
    sent = _reply(monkeypatch)
    c = TestClient(api.app)
    form = {"name": "Meera Shah", "dob": "1994-03-02", "tob": "10:30", "time_quality": "T0", "gender": "female",
            "place": "Delhi", "lat": 28.6, "lon": 77.2, "tz": "Asia/Kolkata", "phone": "9810000008",
            "product": "marriage", "variant": "/en/marriage-v2",
            "consent_ts": "2026-12-16T00:00:00Z", "consent_v": "2026-12-wa"}
    rid = c.post("/api/kundli", json=form).json()["report_id"]
    conn = api.db_v2.get_conn()
    try:
        times = winback.db_times(conn)
        start, _ = winback.window(times[0])          # only the newest 15-minute slot is followed up
        with conn.cursor() as cur:
            cur.execute("UPDATE reports SET created_at=%s WHERE id=%s", (start + timedelta(minutes=7), rid))
        conn.commit()
    finally:
        conn.close()
    monkeypatch.setattr(winback, "db_times", lambda conn: times)   # a slot boundary can't pass mid-test
    r = c.get(f"/api/admin/followups?key={KEY}")
    people = r.json()["flows"][LEAD]["people"]
    assert {"phone": "******0008", "product": "marriage", "page": "/en/marriage-v2"}.items() <= [
        p for p in people if p["phone"] == "******0008"][0].items()
    assert "9810000008" not in r.text and rid not in r.text and sent == []


@pytest.mark.parametrize("path", ["/en/marriage-v2", "/en/annual-report", "/en/iq-test", "/en/numerology"])
def test_english_forms_say_whatsapp_reminders(path):
    assert "including reminders if I leave it unfinished" in TestClient(api.app).get(path).text


@pytest.mark.parametrize("path", ["/hi/marriage", "/hi/marriage-v2", "/hi/life-blueprint"])
def test_hindi_forms_say_whatsapp_reminders(path):
    assert "याद दिलाने वाले संदेश" in TestClient(api.app).get(path).text
