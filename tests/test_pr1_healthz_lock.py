"""F05: /healthz/db must not queue behind api._lock (held by save_narrative)."""
import threading

import api
import db_v2


def test_healthz_db_not_blocked_by_save_narrative_lock(monkeypatch):
    gate, inside = threading.Event(), threading.Event()

    def stuck_get_report(conn, rid):
        inside.set()
        gate.wait(15)
        return None

    monkeypatch.setattr(db_v2, "get_report", stuck_get_report)
    out = {}
    t1 = threading.Thread(target=lambda: api.save_narrative("x", {"a": 1}), daemon=True)
    t2 = threading.Thread(target=lambda: out.update(r=api.healthz_db()), daemon=True)
    try:
        t1.start()
        assert inside.wait(5), "save_narrative never reached get_report"
        t2.start()
        t2.join(3)
        assert not t2.is_alive(), "healthz_db is blocked behind api._lock"
        assert out["r"]["status"] == "ok"
    finally:
        gate.set()
        t1.join(5)
        t2.join(5)
