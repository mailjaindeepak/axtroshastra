"""F01: DB connections must carry connect/read/write timeouts (no sandbox DB needed)."""
import os
import socket
import sys
import threading
from pathlib import Path

import pymysql
import pytest

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))
import db_v2  # noqa: E402
import dbcompat  # noqa: E402

KEYS = ("connect_timeout", "read_timeout", "write_timeout")


def _captured(monkeypatch, fn):
    seen = {}
    monkeypatch.setattr(pymysql, "connect", lambda **kw: seen.update(kw) or object())
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("DB_USER", "u")
    monkeypatch.setenv("DB_PASSWORD", "p")
    monkeypatch.setenv("DB_NAME", "n")
    fn()
    return seen


CONNECTORS = [db_v2.get_conn, dbcompat._mysql_connect]


@pytest.mark.parametrize("fn", CONNECTORS)
@pytest.mark.parametrize("env,want", [(None, 15), ("7", 7), ("", 15), ("0", 15), ("-2", 15), ("abc", 15), ("99999999999", 15), ("3601", 15), ("3600", 3600)])
def test_timeouts_from_env(monkeypatch, fn, env, want):
    if env is None:
        monkeypatch.delenv("DB_TIMEOUT_S", raising=False)
    else:
        monkeypatch.setenv("DB_TIMEOUT_S", env)
    seen = _captured(monkeypatch, fn)
    assert {k: seen.get(k) for k in KEYS} == dict.fromkeys(KEYS, want)


def test_silent_server_does_not_hang(monkeypatch):
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)
    held = []
    threading.Thread(target=lambda: held.append(srv.accept()), daemon=True).start()
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("DB_PORT", str(srv.getsockname()[1]))
    monkeypatch.setenv("DB_TIMEOUT_S", "2")
    out = {}

    def run():
        try:
            db_v2.get_conn()
        except Exception as e:
            out["err"] = e

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(8)
    srv.close()
    assert not t.is_alive(), "get_conn hung on a silent server"
    assert isinstance(out.get("err"), pymysql.err.OperationalError)
