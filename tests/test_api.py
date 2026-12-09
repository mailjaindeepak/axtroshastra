"""API tests: trust boundary (teaser-only before payment), webhook signature,
health check, and XSS escaping of user-supplied names."""

KUNDLI = {"name": "Test User", "dob": "1995-08-15", "tob": "10:30",
          "time_quality": "T0", "place": "Delhi", "gender": "male"}


def _new_report(client, **overrides):
    body = {**KUNDLI, **overrides}
    r = client.post("/api/kundli", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_healthz_ok(client):
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_kundli_returns_teaser_not_full_report(client):
    body = _new_report(client)
    assert "report_id" in body
    assert "teaser" in body
    assert "report" not in body  # full report must never be returned pre-payment


def test_report_is_gated_before_payment(client):
    rid = _new_report(client)["report_id"]
    r = client.get(f"/api/report/{rid}")
    assert r.status_code == 200
    body = r.json()
    assert body["paid"] is False
    assert "report" not in body


def test_unpaid_report_returns_only_first_name_and_dob_as_who(client):
    # Win-back link (?rid=) redraws the preview cover from `who`: first name + DOB, nothing else.
    body = _new_report(client, name="Asha Verma", email="asha-who@example.com",
                       phone="9876543201")
    r = client.get(f"/api/report/{body['report_id']}").json()
    assert r["paid"] is False
    assert r["who"] == {"name": "Asha", "dob": "1995-08-15"}
    assert r["product"] == "marriage"   # the page checks it so one product's link never restores on another's page
    flat = str(r)
    assert "9876543201" not in flat and "asha-who@example.com" not in flat   # no phone/email anywhere in the response


def test_webhook_rejects_bad_signature(client):
    r = client.post("/api/webhook", content=b"{}",
                    headers={"X-Razorpay-Signature": "deadbeef"})
    assert r.status_code == 400


def test_admin_routes_require_key(client):
    assert client.get("/api/stats").status_code == 403
    assert client.get("/api/stats?key=wrong").status_code == 403
    assert client.get("/api/stats?key=test-stats-key").status_code == 200


def test_name_is_html_escaped_in_rendered_report(client):
    rid = _new_report(client, name="<script>alert(1)</script>")["report_id"]
    # DEMO_MODE unlock so the paid report page renders
    assert client.post(f"/api/_demo_pay/{rid}").status_code == 200
    html = client.get(f"/report/{rid}").text
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_vidyarthi_returns_teaser_not_full_report(client):
    body = _new_report(client, product="vidyarthi")
    assert "report_id" in body
    assert "teaser" in body
    assert "report" not in body  # full report must never be returned pre-payment
    assert "windows" not in body["teaser"]  # windows are paid-only content


def test_vidyarthi_report_is_gated_before_payment(client):
    rid = _new_report(client, product="vidyarthi")["report_id"]
    r = client.get(f"/api/report/{rid}")
    assert r.status_code == 200
    body = r.json()
    assert body["paid"] is False
    assert "report" not in body


def test_vidyarthi_unlocks_and_renders_after_demo_pay(client):
    rid = _new_report(client, product="vidyarthi", name="<script>alert(1)</script>")["report_id"]
    assert client.post(f"/api/_demo_pay/{rid}").status_code == 200
    html = client.get(f"/report/{rid}").text
    assert "Career" in html            # the vidyarthi renderer, not the marriage one
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_resend_wa_admin_gate(client):
    # forbidden without the admin key
    r = client.post("/api/resend_wa/some-rid")
    assert r.status_code == 403


def test_resend_wa_unknown_rid(client, monkeypatch):
    import api as _api
    monkeypatch.setattr(_api, "STATS_KEY", "k123", raising=False)
    r = client.post("/api/resend_wa/nonexistent?key=k123")
    assert r.status_code == 404
