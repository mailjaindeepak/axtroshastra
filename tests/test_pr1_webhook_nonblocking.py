"""F02: payment webhooks do blocking DB work; they must not freeze the event loop.
A real uvicorn is used because TestClient gives every request its own loop."""
import hashlib
import hmac
import json
import socket
import threading
import time

import httpx
import pytest
import uvicorn

import api
import db_v2


@pytest.fixture()
def live(monkeypatch):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    srv = uvicorn.Server(uvicorn.Config(api.app, host="127.0.0.1", port=port, log_level="error"))
    th = threading.Thread(target=srv.run, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            httpx.get(base + "/healthz", timeout=2)
            break
        except Exception:
            time.sleep(0.1)
    gate, inside = threading.Event(), threading.Event()

    def stuck(*a, **k):
        inside.set()
        gate.wait(15)
        raise RuntimeError("released")

    monkeypatch.setattr(db_v2, "get_conn", stuck)
    try:
        yield base, inside
    finally:
        gate.set()
        srv.should_exit = True
        th.join(10)


def _post(base, path, evt, results):
    body = json.dumps(evt).encode()
    sig = hmac.new(api.RZP_WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
    try:
        results.append(httpx.post(base + path, content=body, timeout=20,
                                  headers={"X-Razorpay-Signature": sig}).status_code)
    except Exception as e:
        results.append(e)


def _evt():
    return {"event": "payment.captured", "payload": {"payment": {"entity": {
        "id": "pay_x1", "order_id": "order_x1", "amount": 100, "notes": {"report_id": "rid_x1"}}}}}


@pytest.mark.parametrize("path", ["/api/webhook", "/api/mulank/webhook"])
def test_webhook_does_not_block_event_loop(live, path):
    base, inside = live
    res = []
    t = threading.Thread(target=_post, args=(base, path, _evt(), res), daemon=True)
    t.start()
    assert inside.wait(5), "webhook never reached db_v2.get_conn"
    try:
        r = httpx.get(base + "/healthz", timeout=3)
    except httpx.TimeoutException:
        pytest.fail("event loop is frozen by the blocking webhook")
    assert r.status_code == 200
