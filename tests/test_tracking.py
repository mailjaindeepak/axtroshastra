"""Unit tests for the server-side purchase-tracking module (Meta CAPI + GA4 MP).

The feature is dormant until its secrets are set, so the load-bearing guarantee
is: with no keys configured, track_purchase does absolutely nothing and never
raises (it runs inside a payment background task and must never break checkout).
"""
import hashlib

import tracking

# The signed-webhook helper now lives in tests/conftest.py as the `pay_webhook`
# fixture (shared with test_users / test_contact_capture).

KUNDLI = {"name": "Track Buyer", "dob": "1991-06-10", "tob": "09:20",
          "time_quality": "T0", "place": "Delhi", "gender": "female"}


def test_webhook_fires_server_side_purchase(client, monkeypatch, pay_webhook):
    """A captured payment must hand the Purchase to tracking.track_purchase with
    the report id (dedup key), value, currency and the buyer contact."""
    calls = []
    monkeypatch.setattr(tracking, "track_purchase",
                        lambda *a, **k: calls.append((a, k)))
    rid = client.post("/api/kundli", json=KUNDLI).json()["report_id"]
    pay_webhook(client, rid, "pay_trk_1", "+919812345678", "buyer@example.com")
    assert len(calls) == 1, "track_purchase should fire exactly once per capture"
    args, _ = calls[0]
    assert args[0] == rid                 # event_id / transaction_id dedup key
    assert args[1] == 499.0               # value in rupees
    assert args[2] == "INR"


def test_dormant_without_keys(monkeypatch):
    # No secrets -> feature is off and track_purchase is a safe no-op.
    monkeypatch.setattr(tracking, "META_CAPI_TOKEN", "")
    monkeypatch.setattr(tracking, "GA4_API_SECRET", "")
    assert tracking.enabled() is False
    # Must not raise and must not attempt any network call.
    assert tracking.track_purchase("rid123", 499, "INR", "9876543210", "a@b.com") is None


def test_enabled_flips_with_either_key(monkeypatch):
    monkeypatch.setattr(tracking, "GA4_API_SECRET", "")
    monkeypatch.setattr(tracking, "META_CAPI_TOKEN", "tok")
    assert tracking.enabled() is True
    monkeypatch.setattr(tracking, "META_CAPI_TOKEN", "")
    monkeypatch.setattr(tracking, "GA4_API_SECRET", "sec")
    assert tracking.enabled() is True


def test_phone_normalisation():
    assert tracking._norm_phone("9876543210") == "919876543210"      # assume India
    assert tracking._norm_phone("+91 98765 43210") == "919876543210"  # strip +/spaces
    assert tracking._norm_phone("") is None


def test_sha256_lowercases_and_trims():
    assert tracking._sha256("  A@B.com ") == hashlib.sha256("a@b.com".encode()).hexdigest()
    assert tracking._sha256("") is None


def test_ga_client_id_prefers_browser_then_stable_fallback():
    assert tracking._ga4_client_id("rid", "111.222") == "111.222"
    # Fallback is deterministic across calls (dedup relies on transaction_id,
    # but a stable cid keeps a single synthetic "user" rather than many).
    assert tracking._ga4_client_id("rid", None) == tracking._ga4_client_id("rid", None)
    assert tracking._ga4_client_id("rid", None).startswith("555.")


def test_track_purchase_never_raises_even_if_a_sender_errors(monkeypatch):
    # Even with a key set, a sender blowing up must be swallowed (background task).
    monkeypatch.setattr(tracking, "META_CAPI_TOKEN", "tok")
    monkeypatch.setattr(tracking, "GA4_API_SECRET", "")

    def _boom(*a, **k):
        raise RuntimeError("network down")

    monkeypatch.setattr(tracking, "_meta_purchase", _boom)
    assert tracking.track_purchase("rid123", 499, "INR", "9876543210", None) is None


# ------------------------------------------------ Meta Conversions API (4 funnel events)
def _h(v):
    return hashlib.sha256(v.encode()).hexdigest()


def test_meta_user_data_hashes_pii_and_keeps_context_raw(monkeypatch):
    monkeypatch.setattr(tracking, "META_SEND_DOB", True)
    ud = tracking.meta_user_data(phone="98117 02207", email=" X@Y.com ", first_name="Asha  Rani",
                                 dob="1991-06-10", gender="female", fbc="fb.1.1.abc",
                                 fbp="fb.1.1.123", client_user_agent="Mozilla/5.0 UA",
                                 client_ip_address="1.2.3.4")
    assert ud["ph"] == [_h("919811702207")]
    assert ud["em"] == [_h("x@y.com")]
    assert ud["fn"] == [_h("asha")]           # first word only, lower-cased
    assert ud["db"] == [_h("19910610")]       # YYYYMMDD
    assert ud["ge"] == [_h("f")]
    assert ud["client_user_agent"] == "Mozilla/5.0 UA"   # NOT hashed (Meta's rule)
    assert ud["client_ip_address"] == "1.2.3.4"
    assert ud["fbc"] == "fb.1.1.abc" and ud["fbp"] == "fb.1.1.123"


def test_meta_user_data_drops_unknowns_never_guesses():
    ud = tracking.meta_user_data(first_name="", dob="10/06/91", gender="other")
    assert ud == {}
    assert tracking._norm_first_name("D'Souza") == "dsouza"
    assert tracking._norm_first_name("आशा देवी") == "आशा"   # Devanagari kept as typed


def _capture_meta(monkeypatch, token="tok_test"):
    sent = []
    monkeypatch.setattr(tracking, "META_CAPI_TOKEN", token)
    monkeypatch.setattr(tracking, "_post_json",
                        lambda url, payload, headers=None: sent.append((url, payload, headers)) or (200, "{}"))
    return sent


def test_send_meta_event_payload_shape(monkeypatch):
    sent = _capture_meta(monkeypatch)
    monkeypatch.delenv("META_TEST_EVENT_CODE", raising=False)
    tracking.send_meta_event("AddToCart", "rid9", value=499, order_id="order_1",
                             source_url="https://www.axtroshastra.com/en/marriage",
                             user_data={"fn": ["x"]})
    url, payload, headers = sent[0]
    assert url.endswith(f"/{tracking.META_PIXEL_ID}/events") and "tok_test" not in url
    assert headers["Authorization"] == "Bearer tok_test"
    ev = payload["data"][0]
    assert ev["event_name"] == "AddToCart" and ev["event_id"] == "rid9"
    assert ev["action_source"] == "website"
    assert ev["event_source_url"] == "https://www.axtroshastra.com/en/marriage"
    assert isinstance(ev["event_time"], int)
    assert ev["custom_data"] == {"content_type": "product", "currency": "INR",
                                 "value": 499.0, "order_id": "order_1"}
    assert "test_event_code" not in payload


def test_send_meta_event_test_code_and_guards(monkeypatch):
    sent = _capture_meta(monkeypatch)
    monkeypatch.setenv("META_TEST_EVENT_CODE", "TEST123")
    tracking.send_meta_event("ViewContent", "r1")
    assert sent[-1][1]["test_event_code"] == "TEST123"
    tracking.send_meta_event("Lead", "r1")              # not one of the 4 events -> ignored
    assert len(sent) == 1
    monkeypatch.setattr(tracking, "META_CAPI_TOKEN", "")
    tracking.send_meta_event("ViewContent", "r1")       # dormant without a token
    assert len(sent) == 1


def test_send_meta_event_never_raises(monkeypatch):
    monkeypatch.setattr(tracking, "META_CAPI_TOKEN", "tok")
    def boom(*a, **k):
        raise OSError("network down")
    monkeypatch.setattr(tracking, "_post_json", boom)
    assert tracking.send_meta_event("Purchase", "r1", value=1) is None


def test_funnel_fires_all_four_meta_events_end_to_end(client, monkeypatch, pay_webhook):
    """Real path: teaser (/api/kundli) -> ViewContent; popup + unlock (/api/order) ->
    AddToCart + InitiateCheckout; captured webhook -> Purchase. Network is the only stub."""
    import api

    class _Orders:
        def create(self, payload):
            return {"id": "order_" + payload["receipt"], "amount": payload["amount"]}

    class _Rzp:
        order = _Orders()
    monkeypatch.setattr(api, "rzp_client", lambda: _Rzp())
    sent = _capture_meta(monkeypatch)
    monkeypatch.delenv("META_TEST_EVENT_CODE", raising=False)
    for k in ("GA4_API_SECRET", "LINKEDIN_CAPI_TOKEN", "OAIQ_CAPI_TOKEN", "X_PIXEL_TOKEN"):
        monkeypatch.setattr(tracking, k, "")
    hdrs = {"User-Agent": "Mozilla/5.0 capi-e2e", "Referer": "https://www.axtroshastra.com/en/marriage?pass=SECRET&utm_source=fb"}
    client.cookies.set("_fbp", "fb.1.111.222")
    try:
        rid = client.post("/api/kundli", json={**KUNDLI, "name": "Capi Tester"}, headers=hdrs).json()["report_id"]
        o = client.post("/api/order", json={"report_id": rid, "phone": "+919811702207"}, headers=hdrs).json()
        pay_webhook(client, rid, "pay_capi_e2e_1", "+919811702207", order_id=o["razorpay_order_id"])
    finally:
        client.cookies.clear()
    evs = {p["data"][0]["event_name"]: p["data"][0] for _, p, _ in sent}
    assert set(evs) == {"ViewContent", "AddToCart", "InitiateCheckout", "Purchase"}
    for name, ev in evs.items():
        assert ev["event_id"] == rid, name
        assert ev["custom_data"]["value"] == 499.0 and ev["custom_data"]["currency"] == "INR"
        assert ev["custom_data"]["content_type"] == "product"
        assert ev["user_data"]["fn"] == [_h("capi")], name
        assert "db" not in ev["user_data"], name      # off by default: privacy policy
        assert ev["user_data"]["ge"] == [_h("f")], name
        assert ev["user_data"]["client_user_agent"] == "Mozilla/5.0 capi-e2e", name
        assert ev["user_data"]["fbp"] == "fb.1.111.222", name
    vc = evs["ViewContent"]
    assert "SECRET" not in vc["event_source_url"] and vc["event_source_url"].startswith("https://www.axtroshastra.com/en/marriage")
    assert vc["custom_data"]["order_id"] == rid and "ph" not in vc["user_data"]   # no phone before the popup
    for name in ("AddToCart", "InitiateCheckout", "Purchase"):
        assert evs[name]["user_data"]["ph"] == [_h("919811702207")], name
    assert evs["InitiateCheckout"]["custom_data"]["order_id"] == o["razorpay_order_id"]
    assert evs["Purchase"]["custom_data"]["order_id"] == o["razorpay_order_id"]


def test_capi_request_ctx_builds_fbc_from_fbclid_and_drops_pass():
    import api

    class _Req:
        headers = {"user-agent": "UA1", "x-forwarded-for": "9.9.9.9, 10.0.0.1",
                   "referer": "https://www.axtroshastra.com/en/marriage?fbclid=AbC123&pass=TOKEN"}
        cookies = {"_fbp": "fb.1.5.6"}
        client = None
    ctx = api._capi_request_ctx(_Req())
    assert ctx["ua"] == "UA1" and ctx["ip"] == "9.9.9.9" and ctx["fbp"] == "fb.1.5.6"
    assert ctx["fbc"].startswith("fb.1.") and ctx["fbc"].endswith(".AbC123")
    assert "TOKEN" not in ctx["source_url"] and "fbclid=AbC123" in ctx["source_url"]
    _Req.cookies = {"_fbc": "fb.1.1.cookie"}           # a real Pixel cookie wins
    assert api._capi_request_ctx(_Req())["fbc"] == "fb.1.1.cookie"


def test_dob_is_not_sent_by_default():
    assert tracking.META_SEND_DOB is False
    assert "db" not in tracking.meta_user_data(first_name="Asha", dob="1991-06-10")


def test_in_domain_events_never_reach_the_com_pixel(monkeypatch):
    sent = _capture_meta(monkeypatch)
    monkeypatch.setattr(tracking, "META_CAPI_TOKEN_IN", "")
    assert tracking.meta_site("www.axtroshastra.in:443") == "in"
    assert tracking.meta_site("www.axtroshastra.com") == tracking.meta_site(None) == "com"
    tracking.send_meta_event("Purchase", "r1", site="in")      # no .in token: skipped, not misrouted
    assert sent == []
    monkeypatch.setattr(tracking, "META_CAPI_TOKEN_IN", "tok_in")
    tracking.send_meta_event("Purchase", "r1", site="in")
    assert f"/{tracking.META_PIXEL_ID_IN}/events" in sent[0][0]
    assert sent[0][2]["Authorization"] == "Bearer tok_in"


def test_every_page_uses_the_live_pixel_and_sends_a_checkout_event_id():
    import pathlib
    import re
    root = pathlib.Path(__file__).resolve().parent.parent / "pages"
    for f in root.rglob("*.html"):
        html = f.read_text(encoding="utf-8")
        assert set(re.findall(r"fbq\('init', ?'(\d+)'", html)) <= {"1133766182500475"}, f.name
        for tail in re.findall(r"fbq\('track','InitiateCheckout'(.{0,110})", html):
            assert "{eventID:" in tail.split(";")[0], f.name   # dedup key shared with the server event
