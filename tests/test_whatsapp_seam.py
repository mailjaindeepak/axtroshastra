"""Guards for the provider removal: OTP auto-detect never picks the removed provider and
no app module imports its SDK."""
import ast
import pathlib

import auth

ROOT = pathlib.Path(__file__).resolve().parent.parent


def test_otp_provider_never_selects_removed_provider(monkeypatch):
    monkeypatch.setenv("TWILIO_VERIFY_SERVICE_SID", "VA_test")
    monkeypatch.delenv("MESSAGECENTRAL_CUSTOMER_ID", raising=False)
    monkeypatch.delenv("OTP_PROVIDER", raising=False)
    assert auth._otp_provider() == "dev"
    monkeypatch.setenv("OTP_PROVIDER", "twilio")
    assert auth._otp_provider() == "dev"
    monkeypatch.setenv("MESSAGECENTRAL_CUSTOMER_ID", "C-test")
    assert auth._otp_provider() == "messagecentral"
    monkeypatch.setenv("OTP_PROVIDER", "messagecentral")
    assert auth._otp_provider() == "messagecentral"


def test_no_module_imports_the_removed_sdk():
    bad = []
    for path in ROOT.rglob("*.py"):
        parts = path.relative_to(ROOT).parts
        if parts[0] in ("tests", ".venv", "node_modules", ".git") or path.name == "test_whatsapp_seam.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
            names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            if any(n.split(".")[0] == "twilio" for n in names):
                bad.append(str(path.relative_to(ROOT)))
    assert not bad, bad
