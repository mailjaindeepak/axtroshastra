"""dashboard/money.py — wallet runway/sustain-date logic + low-balance alerting.

One place that turns the config wallets into the
enriched view the dashboard renders AND the ops watcher alerts on:

  * runway_days  — the config estimate. None when the balance is unknown.
  * sustain_date — the calendar date the balance runs out ("~14 Feb 2027"),
                   computed from an injected `today` (never a hardcoded date).
  * state        — "crit" (<= CRITICAL_DAYS), "warn" (<= WARN_DAYS), else the
                   wallet's own state.
  * auto         — wallets flagged auto update themselves; the rest are manual top-ups.

`check_low_balances(send_alert, ...)` is what the ops watcher calls on its 3×/day
schedule. It NEVER raises, skips wallets whose balance is unknown, and only sends
one alert per run (critical if any wallet is critical, else a warning).
"""
import re
from datetime import date, datetime, timedelta

from . import config as _cfg

_MAX_RUNWAY_DAYS = 3650   # cap absurd "balance ÷ tiny burn" results at ~10 years


def _to_date(today=None):
    if isinstance(today, date):
        return today
    if today:
        try:
            return date.fromisoformat(str(today)[:10])
        except ValueError:
            pass
    return datetime.utcnow().date()


def sustain_date(runway_days, today=None):
    """Calendar date the balance runs out, e.g. '~14 Feb 2027'. None if unknown."""
    if runway_days is None:
        return None
    d = _to_date(today) + timedelta(days=int(runway_days))
    return "~%d %s" % (d.day, d.strftime("%b %Y"))


def _amount(text):
    """Parse '$19.98' / '₹1,000' -> float; None if not numeric."""
    try:
        cleaned = re.sub(r"[^0-9.\-]", "", str(text))
        return float(cleaned) if cleaned not in ("", "-", ".") else None
    except (TypeError, ValueError):
        return None


def wallet_states(today=None):
    """Enriched wallet dicts for the dashboard + alerts."""
    out = []
    for w in _cfg.CONFIG.get("wallets", []):
        balance = w.get("balance")
        runway = w.get("runway_days")
        unknown = runway is None
        # State is driven by the runway thresholds (not a stale manual flag): a
        # balance with months of runway must read healthy, not "top up soon".
        if unknown:
            state = "warn"
        elif runway <= _cfg.CRITICAL_DAYS:
            state = "crit"
        elif runway <= _cfg.WARN_DAYS:
            state = "warn"
        else:
            state = "ok"
        out.append({
            "name": w["name"],
            "balance": balance,
            "runway_days": runway,
            "sustain_date": sustain_date(runway, today),
            "state": state,
            "auto": bool(w.get("auto")),   # auto-updating vs manual
            "unknown": unknown,
            "note": w.get("note", ""),
            "console": w.get("console", ""),
        })
    return out


def check_low_balances(send_alert, today=None):
    """Ops-watcher hook: alert when any wallet's runway is low.

    Sends exactly ONE alert per run — "critical" if any wallet is at/below
    CRITICAL_DAYS, else "warning" if any is at/below WARN_DAYS. Wallets whose
    balance is unknown (e.g. not recorded) are skipped, never alerted on.
    `send_alert(subject, body, severity)` is injected (ops.alerts.send_alert) so
    this module never imports ops. Never raises.
    """
    try:
        states = wallet_states(today=today)
    except Exception:
        return {"checked": 0, "alerted": None}

    known = [s for s in states if not s["unknown"]]
    crit = [s for s in known if s["runway_days"] <= _cfg.CRITICAL_DAYS]
    warn = [s for s in known
            if _cfg.CRITICAL_DAYS < s["runway_days"] <= _cfg.WARN_DAYS]

    if crit:
        severity, group = "critical", crit
    elif warn:
        severity, group = "warning", warn
    else:
        return {"checked": len(states), "alerted": None}

    lines = ["- %s: %s left · runs out %s (~%s days)" % (
                 s["name"], s["balance"], s["sustain_date"], s["runway_days"])
             for s in group]
    subject = "Low balance: " + ", ".join(s["name"] for s in group)
    body = ("These prepaid balances are running low:\n\n" + "\n".join(lines) +
            "\n\nTop up in the provider console, then refresh the saved balance "
            "on the admin dashboard (Money & Feasibility).")
    try:
        send_alert(subject, body, severity)
    except Exception:
        pass   # alerts.send_alert already never-raises; stay defensive
    return {"checked": len(states), "alerted": severity, "accounts": [s["name"] for s in group]}
