"""F03: Razorpay calls must time out instead of hanging when Razorpay goes silent."""
import socket
import threading
import time

import pytest
import requests


@pytest.fixture
def silent_server():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(10)
    conns = []

    def accept():
        while True:
            try:
                conns.append(srv.accept()[0])
            except OSError:
                return

    threading.Thread(target=accept, daemon=True).start()
    yield f"http://127.0.0.1:{srv.getsockname()[1]}"
    srv.close()
    for c in conns:
        c.close()


def _assert_call_times_out(client, base_url):
    client.base_url = base_url
    out = {}

    def call():
        t0 = time.time()
        try:
            client.order.create({"amount": 100, "currency": "INR"})
        except Exception as e:
            out["err"], out["secs"] = e, time.time() - t0

    t = threading.Thread(target=call, daemon=True)
    t.start()
    t.join(8)
    assert not t.is_alive(), "call hung past 8s: no timeout applied"
    assert out["secs"] < 5, f"took {out['secs']:.1f}s, expected ~2s"


def test_payments_rzp_times_out(monkeypatch, silent_server):
    import payments
    monkeypatch.setenv("RAZORPAY_KEY_ID", "k")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "s")
    monkeypatch.setenv("RZP_TIMEOUT_S", "2")
    _assert_call_times_out(payments._rzp(), silent_server)


@pytest.mark.parametrize("env,expected", [("5", 5), ("", 10), (None, 10), ("0", 10), ("-3", 10), ("abc", 10), ("99999999999", 10), ("3601", 10)])
def test_payments_rzp_timeout_value(monkeypatch, env, expected):
    import payments
    monkeypatch.setenv("RAZORPAY_KEY_ID", "k")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "s")
    if env is None:
        monkeypatch.delenv("RZP_TIMEOUT_S", raising=False)
    else:
        monkeypatch.setenv("RZP_TIMEOUT_S", env)
    seen = {}

    def fake_request(self, *a, **k):
        seen.update(k)
        raise RuntimeError("stop")

    monkeypatch.setattr(requests.Session, "request", fake_request)  # below our wrapper
    client = payments._rzp()
    with pytest.raises(RuntimeError):
        client.payment.fetch("p")
    assert seen["timeout"] == expected


def test_api_rzp_client_times_out(monkeypatch, silent_server):
    import api  # conftest already imported it with DB_HOST=127.0.0.1:3307 (throwaway test DB)
    monkeypatch.setattr(api, "RZP_KEY", "k")
    monkeypatch.setattr(api, "RZP_SECRET", "s")
    monkeypatch.setattr(api, "_rzp", None)
    monkeypatch.setenv("RZP_TIMEOUT_S", "2")
    _assert_call_times_out(api.rzp_client(), silent_server)


def test_api_rzp_client_bad_timeout_value_still_protected(monkeypatch, silent_server):
    """A malformed RZP_TIMEOUT_S must fall back to the default, never cache a client with no timeout."""
    import api
    monkeypatch.setattr(api, "RZP_KEY", "k")
    monkeypatch.setattr(api, "RZP_SECRET", "s")
    monkeypatch.setattr(api, "_rzp", None)
    monkeypatch.setenv("RZP_TIMEOUT_S", "abc")
    seen = {}
    def fake(self, *a, **k):
        seen.update(k); raise RuntimeError("stop")
    monkeypatch.setattr(requests.Session, "request", fake)
    c = api.rzp_client()                      # must not raise
    assert api.rzp_client() is c              # cached
    with pytest.raises(RuntimeError):
        c.payment.fetch("p")
    assert seen["timeout"] == 10
