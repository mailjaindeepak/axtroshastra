"""Apple Pay only appears at checkout while Apple can read the verification file on our domains."""
import hashlib
import json

import pytest
from fastapi.testclient import TestClient

URL = "/.well-known/apple-developer-merchantid-domain-association"
SHA256 = "d9a1dbf6d278f12d71f1967ecf0f8cf3fe042d82b5b47ef028542397ca447906"      # the file as downloaded from Razorpay


@pytest.mark.parametrize("host", ["axtroshastra.com", "www.axtroshastra.com"])
def test_apple_pay_file_is_served_byte_for_byte_without_a_redirect(host):
    import api
    r = TestClient(api.app, base_url=f"https://{host}").get(URL, follow_redirects=False)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain")
    assert hashlib.sha256(r.content).hexdigest() == SHA256
    assert json.loads(bytes.fromhex(r.text))["version"] == 1
