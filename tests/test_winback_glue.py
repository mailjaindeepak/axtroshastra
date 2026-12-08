"""api.py win-back glue: what _winback_run_once hands to winback.run_once, the fail-safe when the
team list cannot be read, and that the thread stays OFF unless fully configured."""
import pytest

import api
import dashboard.store as store


def test_run_once_gets_team_phones_emails_and_template(monkeypatch):
    seen = {}
    monkeypatch.setattr(store, "team_sets", lambda db: ({"9000000001"}, {"boss@example.com"}))
    monkeypatch.setattr(api.winback, "run_once", lambda conn, send, base, **kw: seen.update(kw) or {"found": 0})
    api._winback_run_once()
    assert seen["team_phones"] == {"9000000001"} and seen["team_emails"] == {"boss@example.com"}
    assert seen["template"] == api.WINBACK_TEMPLATE


def test_run_is_skipped_when_the_team_list_cannot_be_read(monkeypatch):
    def boom(db):
        raise RuntimeError("dashboard db down")
    called = []
    monkeypatch.setattr(store, "team_sets", boom)
    monkeypatch.setattr(api.winback, "run_once", lambda *a, **k: called.append(1))
    with pytest.raises(RuntimeError):
        api._winback_run_once()
    assert called == []          # never message anyone if we cannot tell who the team is


def test_thread_stays_off_without_full_config(monkeypatch):
    monkeypatch.setattr(api, "_winback_started", False)
    api._start_winback()         # WINBACK_ENABLED unset and no real sender configured
    assert api._winback_started is False
