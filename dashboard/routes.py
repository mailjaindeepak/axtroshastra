"""dashboard/routes.py — the admin dashboard plugin routes.

Registered onto the FastAPI app by dashboard.install(app, ctx). Serves a gated
HTML shell at /admin plus JSON APIs under /api/admin/*. Every admin route calls
ctx['valid_admin_key'](key) and returns 403 on failure; when STATS_KEY is unset
valid_admin_key() is always False, so the whole surface is locked by default.

ctx contract (from api.py):
  db(): connection factory (sqlite/mysql via dbcompat)
  get_report(rid) -> {payload,paid,order_id,phone,user_phone} | None
  valid_admin_key(key) -> bool
  order_amount_paise(rec) -> int   # price charged for a report, by variant
"""
import base64
import hashlib
import hmac
import html as _html
import json
import os
import re
import time
import urllib.parse
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta

from fastapi import HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from . import money, providers, store
from .config import CONFIG, SITE_BASE, REVENUE_START, WARN_DAYS, CRITICAL_DAYS

_HERE = os.path.dirname(os.path.abspath(__file__))
_INDEX = os.path.join(_HERE, "static", "index.html")

# variant (payload.meta.variant) -> friendly product label
_PRODUCT_LABELS = {
    "/en/compatibility": "Compatibility",
    "/hi/compatibility": "Compatibility",
    "/milan": "Marriage (Milan)",
    "/match": "Compatibility (Match)",
    "/shaadi": "Marriage (Shaadi)",
    "/career": "Career",
    "/vidyarthi": "Career (Vidyarthi)",
    "/padhai": "Career (Padhai)",
    "direct": "Report",
}


def _variant(payload):
    return ((payload or {}).get("meta") or {}).get("variant") or "direct"


def _product_label(payload):
    v = _variant(payload)
    return _PRODUCT_LABELS.get(v, v.strip("/").replace("-", " ").title() or "Report")


def _display_name(payload):
    return ((payload or {}).get("name") or "").strip() or "there"


# ---- heavy-query plumbing (PR 9) ---------------------------------------------
# At most 2 heavy dashboard queries run at once (per process). A third caller does
# not wait: it gets HTTP 503 {"error":"busy"} + Retry-After: 2 straight away, so
# dashboard clicks can never park threads the public site needs.
_SEM = threading.BoundedSemaphore(2)
_LOCK = threading.Lock()                  # one cache refresh at a time
_CACHE = {"t": 0.0, "rows": None, "gen": 0}   # paid-report summary, 60 s
_CMUTEX = threading.Lock()                # makes "store the refresh" and "clear" atomic
_TTL = 60
_PAGE = 50                                # rows per page, server-side cap
_DELIV_CAP = 100
_MAX_PAGE = 10000                         # 500k rows: far past any real list, keeps OFFSET sane
_IST = timedelta(hours=5, minutes=30)     # ponytail: assumes DB DATETIMEs are UTC (unverified on prod)


class _Busy(Exception):
    pass


def _page_no(page):
    if page > _MAX_PAGE:
        raise HTTPException(422, "page too large")
    return max(1, page)


@contextmanager
def _slot():
    if not _SEM.acquire(blocking=False):
        raise _Busy()
    try:
        yield
    finally:
        _SEM.release()


def _clear_cache():
    with _CMUTEX:
        _CACHE["rows"] = None
        _CACHE["t"] = 0.0
        _CACHE["gen"] += 1                # a refresh already running must not store its old data


def _query(sql, params=()):
    """Run one read on a fresh v2 connection (native %s placeholders)."""
    import db_v2
    conn = db_v2.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()
    finally:
        conn.close()


def _iso(v):
    return v.isoformat() if hasattr(v, "isoformat") else (v or "")


def _js(v):
    """JSON_UNQUOTE(JSON_EXTRACT()) gives the text 'null' for a JSON null."""
    return "" if v is None or v == "null" else v


# one latest payment per report, captured first (same rule the dashboard always used)
_FROM = ("FROM reports r LEFT JOIN users u ON u.id = r.user_id "
         "LEFT JOIN payments lp ON lp.id = (SELECT id FROM payments WHERE report_id = r.id "
         "ORDER BY (status='captured') DESC, created_at DESC, id DESC LIMIT 1) ")
_DELIVER = "CONCAT(COALESCE(u.country_code,''), COALESCE(u.mobile,''))"
_PAYID = ("CASE WHEN lp.method='free_pass' THEN CONCAT('free_pass:', lp.id) "
          "ELSE lp.razorpay_payment_id END")
_D10 = "RIGHT(CONCAT(REPLACE(COALESCE(u.country_code,''),'+',''), COALESCE(u.mobile,'')), 10)"
_P10 = "RIGHT(REGEXP_REPLACE(COALESCE(lp.payment_contact,''), '[^0-9]', ''), 10)"
_JNAME = "JSON_UNQUOTE(JSON_EXTRACT(r.report_data,'$.name'))"
_REAL_PAY = ("(r.status='paid' AND COALESCE(lp.razorpay_payment_id REGEXP "
             "'^pay_[A-Za-z0-9_-]{14,}$', 0) AND r.created_at >= %s)")
_RS = REVENUE_START.replace("T", " ")


def _names(rids):
    """{report id: name} for just the rows on screen: the name inside the report,
    else the account name. One small query, 50 ids at most."""
    if not rids:
        return {}
    rows = _query(
        "SELECT r.id, " + _JNAME + ", u.name FROM reports r LEFT JOIN users u "
        "ON u.id = r.user_id WHERE r.id IN (" + ",".join(["%s"] * len(rids)) + ")",
        tuple(rids))
    return {rid: (_js(nm) or un or "") for rid, nm, un in rows}


def _search_where(kind, val, loose=False):
    """-> (sql, params) row filter on the r/u/lp aliases, or None for no search.
    loose=True lets an email match by its start (the customers search box only)."""
    if kind == "phone_sub":
        return ("(u.mobile LIKE %s OR lp.payment_contact LIKE %s)", [f"%{val}%"] * 2)
    if kind == "phone_exact":
        return ("(u.mobile = %s OR " + _P10 + " = %s)", [val, val])
    if kind == "phone_full":
        return ("(CONCAT(REPLACE(COALESCE(u.country_code,''),'+',''), COALESCE(u.mobile,'')) = %s "
                "OR REGEXP_REPLACE(COALESCE(lp.payment_contact,''), '[^0-9]', '') = %s)", [val, val])
    if kind == "email" and loose:     # the columns are case-insensitive already
        like = store.like_escape(val) + "%"
        return ("(u.email LIKE %s ESCAPE '\\\\' OR lp.payment_email LIKE %s ESCAPE '\\\\')", [like, like])
    if kind == "email":
        return ("(LOWER(u.email) = %s OR LOWER(lp.payment_email) = %s)", [val, val])
    if kind == "payment_id":
        return ("EXISTS (SELECT 1 FROM payments p2 WHERE p2.report_id = r.id "
                "AND p2.razorpay_payment_id = %s)", [val])
    if kind == "report_id":
        return ("r.id = %s", [val])
    if kind == "name":
        return ("u.name LIKE %s ESCAPE '\\\\'", ["%" + store.like_escape(val) + "%"])
    return None


def _mask_phone(mobile):
    """Reveal ONLY the last 2 digits (privacy-first). '+919876543211' ->
    '+91 •••••••• 11'. Never returns more than the trailing 2 digits."""
    digits = re.sub(r"\D", "", mobile or "")
    if len(digits) < 2:
        return "••"
    last2 = digits[-2:]
    if len(digits) > 10:                # has a country code prefix
        cc = digits[:len(digits) - 10]
        return "+" + cc + " •••••••• " + last2
    return "•••••••• " + last2


def _mc_configured():
    """True when Message Central creds are present (reuse auth.py's env names —
    never hardcode a secret)."""
    return bool(os.getenv("MESSAGECENTRAL_AUTH_TOKEN", "").strip()
                or os.getenv("MESSAGECENTRAL_CUSTOMER_ID", "").strip())


def _is_razorpay_id(payment_id):
    """True only for genuine Razorpay payment IDs (pay_ + 14 alphanumeric)."""
    pid = payment_id or ""
    return (pid.startswith("pay_")
            and len(pid) >= 18
            and all(c.isalnum() or c in "-_" for c in pid[4:]))


def _classify_exclusion(created_at, deliver_phone, pay_phone, email,
                        team_phones, team_emails, payment_id=""):
    """Why (if at all) this paid row is excluded from real revenue.
    Returns "pre-launch" | "team" | "pass" | "test" | "" (real customer)."""
    if (payment_id or "").startswith("free_pass:") or payment_id == "demo":
        return "pass"
    # Any paid row without a genuine Razorpay id is NOT real revenue: a v2 demo
    # unlock (db_v2.set_report_paid, no payment row) leaves payment_id NULL, and a
    # no-contact orphan capture likewise has no payment row. v1 caught demo via
    # payment_id='demo'; here we exclude every non-Razorpay case (matches the
    # is_real_pay gate in admin_customers, so the tabs agree).
    if not _is_razorpay_id(payment_id):
        return "test"
    if (created_at or "") < REVENUE_START:
        return "pre-launch"
    if store.norm_phone(deliver_phone) in team_phones or \
       store.norm_phone(pay_phone) in team_phones:
        return "team"
    if email and store.norm_email(email) in team_emails:
        return "team"
    return ""


def _team_label_map_from(team_data):
    """Build {normalized_value: label} from team_all() result."""
    labels = {}
    for p in team_data.get("phones", []):
        if p.get("label"):
            labels[p["value"]] = p["label"]
    for e in team_data.get("emails", []):
        if e.get("label"):
            labels[e["value"]] = e["label"]
    return labels


def _phone_tag(deliver_phone, pay_phone, team_labels, team_phones=None):
    """Return the team label for this phone, or '' if not a team member."""
    dp = store.norm_phone(deliver_phone)
    pp = store.norm_phone(pay_phone)
    tag = team_labels.get(dp) or team_labels.get(pp) or ""
    if not tag and team_phones:
        if dp in team_phones or pp in team_phones:
            tag = "team"
    return tag


def _forward_message(payload, rid, amount_inr):
    """A ready-to-paste WhatsApp message with the report links. Plain text so it
    pastes cleanly into WhatsApp support."""
    name = _display_name(payload)
    return (
        f"Namaste {name} \U0001f64f\n\n"
        f"Thank you for choosing Axtroshastra — your payment of ₹{amount_inr} "
        f"is confirmed. Apologies for the short delay in delivery on our side.\n\n"
        f"Here is your full report:\n"
        f"View online: {SITE_BASE}/report/{rid}\n"
        f"Download PDF: {SITE_BASE}/report/{rid}.pdf\n\n"
        f"If you have any questions about your report, just reply here — "
        f"we're happy to help. \U0001f31f\n— Team Axtroshastra"
    )


def install(app, ctx):
    db = ctx["db"]
    get_report = ctx["get_report"]
    valid_admin_key = ctx["valid_admin_key"]
    order_amount_paise = ctx["order_amount_paise"]

    # ---------------------------------------------------------------- admin auth
    # ENV (all optional; read here, never hardcoded):
    #   ADMIN_PATH  — dashboard URL slug. Default "admin" (keeps local/tests
    #                 working). Prod sets a long random slug e.g. "mgmt-7f3a9c2e"
    #                 so the real path is unguessable and "/admin" 404s.
    #   ADMIN_KEY   — the admin secret. When unset, falls back to STATS_KEY, so
    #                 qa-key still works locally/in tests. Constant-time compare.
    # The signed session cookie removes the key from the URL (no more ?key= in
    # browser history / logs); ?key= is kept only as a back-compat fallback.
    ADMIN_PATH = (os.getenv("ADMIN_PATH", "admin").strip() or "admin").strip("/")
    COOKIE_NAME = "admin_session"
    SESSION_TTL = 8 * 3600   # 8 hours

    def _admin_secret():
        """The secret used to SIGN cookies: ADMIN_KEY, else STATS_KEY (env)."""
        return os.getenv("ADMIN_KEY", "") or os.getenv("STATS_KEY", "")

    def _valid_admin_secret(key):
        """Constant-time check: accept ADMIN_KEY (if set) OR STATS_KEY.
        Both are valid admin credentials — ADMIN_KEY is an optional override,
        not a replacement for STATS_KEY."""
        admin_key = os.getenv("ADMIN_KEY", "")
        if admin_key and hmac.compare_digest(key or "", admin_key):
            return True
        return valid_admin_key(key)

    def _b64(raw):
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    def _unb64(txt):
        return base64.urlsafe_b64decode(txt + "=" * (-len(txt) % 4))

    def _make_token():
        """Signed session token: base64(issued_at) . base64(hmac_sha256)."""
        secret = _admin_secret()
        payload = str(int(time.time())).encode()
        sig = hmac.new(secret.encode(), payload, hashlib.sha256).digest()
        return _b64(payload) + "." + _b64(sig)

    def _valid_cookie(request):
        """True only for an untampered, unexpired cookie signed with the current
        admin secret."""
        tok = request.cookies.get(COOKIE_NAME, "")
        secret = _admin_secret()
        if not tok or "." not in tok or not secret:
            return False
        try:
            p_b64, s_b64 = tok.split(".", 1)
            payload = _unb64(p_b64)
            sig = _unb64(s_b64)
        except Exception:
            return False
        expected = hmac.new(secret.encode(), payload, hashlib.sha256).digest()
        if not hmac.compare_digest(sig, expected):
            return False
        try:
            issued = int(payload.decode())
        except Exception:
            return False
        now = int(time.time())
        return 0 <= (now - issued) < SESSION_TTL   # not expired, not future

    def _authed(request, key):
        # a valid signed cookie OR the back-compat ?key= both grant access
        return _valid_admin_secret(key) or _valid_cookie(request)

    def _gate(request, key):
        if not _authed(request, key):
            raise HTTPException(403, "forbidden")

    @app.exception_handler(_Busy)
    async def _busy_handler(request, exc):
        return JSONResponse({"error": "busy"}, status_code=503,
                            headers={"Retry-After": "2"})

    def _build_summary():
        """All PAID reports, newest first, light columns only (no report text).
        A row is flagged is_test (excluded from real revenue) when it was unlocked
        with a free pass, has no real Razorpay id, was paid before REVENUE_START,
        or its phone/email is on the dash_team allowlist."""
        team_phones, team_emails = store.team_sets(db)
        team_labels = _team_label_map_from(store.team_all(db))
        rows = _query(
            "SELECT r.id, r.created_at, r.product, lp.payment_contact, " + _DELIVER + ", "
            + _PAYID + ", lp.amount_paise, lp.method, "
            "COALESCE(lp.paid_at, lp.created_at, r.created_at), r.variant, lp.payment_email "
            + _FROM + "WHERE r.status = 'paid' ORDER BY r.created_at DESC, r.id DESC")
        out = []
        for (rid, ca, product, pay_phone, deliver_phone, payment_id, amt, method,
             ptime, variant, pay_email) in rows:
            created_at = _iso(ca)
            payload = {"meta": {"variant": variant or "direct"}}
            if amt is not None:
                amount_inr = amt // 100
            else:
                amount_inr = order_amount_paise({"product": product, "payload": payload}) // 100
            reason = _classify_exclusion(created_at, deliver_phone, pay_phone,
                                         pay_email, team_phones, team_emails, payment_id)
            out.append({
                "rid": rid, "created_at": created_at, "paid_time": _iso(ptime),
                "product": _product_label(payload),
                "amount_inr": amount_inr, "amount_paise": amt or 0,
                "method": method or "",
                "is_test": bool(reason), "exclude_reason": reason,
                "payment_id": payment_id or "", "pay_phone": pay_phone or "",
                "deliver_phone": deliver_phone or "",
                "team_tag": _phone_tag(deliver_phone, pay_phone, team_labels, team_phones),
            })
        return out

    def _paid_light():
        """The paid summary, cached 60 s. A fresh hit is a plain memory read (no slot).
        One refresh at a time; while one is running, or the slots are busy, callers
        get the stale copy (503 only when there is none yet)."""
        c = _CACHE
        if c["rows"] is not None and time.monotonic() - c["t"] < _TTL:
            return c["rows"]
        if not _LOCK.acquire(blocking=False):
            if c["rows"] is not None:
                return c["rows"]
            raise _Busy()
        try:
            gen = c["gen"]
            try:
                with _slot():
                    rows = _build_summary()
            except _Busy:
                if c["rows"] is not None:
                    return c["rows"]
                raise
            with _CMUTEX:
                if c["gen"] == gen:
                    c["rows"], c["t"] = rows, time.monotonic()
            return rows
        finally:
            _LOCK.release()

    def _status_of(statuses, rid):
        return (statuses.get(rid) or {}).get("status") or "pending"

    def _out_row(r, statuses, names):
        st = statuses.get(r["rid"]) or {}
        name = names.get(r["rid"], "")
        return {
            "rid": r["rid"], "created_at": r["created_at"], "product": r["product"],
            "amount_inr": r["amount_inr"], "is_test": r["is_test"],
            "exclude_reason": r["exclude_reason"], "payment_id": r["payment_id"],
            "pay_phone": r["pay_phone"],
            # owner rule: WhatsApp goes only to the popup/account number; never
            # fall back to the Razorpay number here
            "deliver_phone": r["deliver_phone"] or None,
            "no_account_number": not r["deliver_phone"],
            "team_tag": r["team_tag"],
            "status": st.get("status") or "pending", "note": st.get("note") or "",
            "report_url": f"/report/{r['rid']}", "pdf_url": f"/report/{r['rid']}.pdf",
            "forward_message": _forward_message({"name": name}, r["rid"], r["amount_inr"]),
        }

    # ---------------------------------------------------------------- HTML shell
    # Served under the (possibly secret) ADMIN_PATH slug only. With a valid cookie
    # (or ?key=) it returns the dashboard; otherwise a small POST login form.
    @app.get("/" + ADMIN_PATH, include_in_schema=False)
    def admin_shell(request: Request, key: str = ""):
        if not _authed(request, key):
            return HTMLResponse(_login_html(ADMIN_PATH))
        try:
            with open(_INDEX, "r", encoding="utf-8") as f:
                return HTMLResponse(f.read())
        except OSError as e:
            raise HTTPException(500, f"dashboard shell missing: {e}")

    @app.post("/" + ADMIN_PATH + "/login", include_in_schema=False)
    async def admin_login(request: Request):
        # Parse the urlencoded body ourselves (Starlette's request.form() would
        # pull in python-multipart, which we don't depend on). Field name "key".
        raw = (await request.body()).decode("utf-8", "ignore")
        key = (urllib.parse.parse_qs(raw).get("key") or [""])[0]
        if not _valid_admin_secret(key):
            return HTMLResponse(_login_html(ADMIN_PATH, error=True), status_code=401)
        # Only mark the cookie Secure over real HTTPS, so local/test http still
        # round-trips it (prod sits behind an HTTPS load balancer).
        is_https = (request.url.scheme == "https"
                    or os.getenv("PUBLIC_BASE_URL", "").startswith("https"))
        resp = RedirectResponse("/" + ADMIN_PATH, status_code=303)
        resp.set_cookie(COOKIE_NAME, _make_token(), max_age=SESSION_TTL,
                        httponly=True, secure=is_https, samesite="strict", path="/")
        return resp

    @app.get("/" + ADMIN_PATH + "/logout", include_in_schema=False)
    def admin_logout():
        resp = RedirectResponse("/" + ADMIN_PATH, status_code=303)
        resp.delete_cookie(COOKIE_NAME, path="/")
        return resp

    # ---------------------------------------------------------------- JSON APIs
    @app.get("/api/admin/overview")
    def admin_overview(request: Request, key: str = "", page: int = 1):
        _gate(request, key)
        rows = _paid_light()
        statuses = store.all_statuses(db)
        real = [r for r in rows if not r["is_test"]]
        test = [r for r in rows if r["is_test"]]
        undeliv = [r for r in real if _status_of(statuses, r["rid"]) in ("pending", "failed")]
        page = _page_no(page)
        chunk = undeliv[(page - 1) * _PAGE: page * _PAGE]
        names = _names([r["rid"] for r in chunk])     # 50 primary-key reads: no slot
        return {
            "totals": {
                "paid_count": len(real),
                "revenue_inr": sum(r["amount_inr"] for r in real),
                "pending_count": len(undeliv),
                "test_count": len(test),
                "test_revenue_inr": sum(r["amount_inr"] for r in test),
                "pass_count": sum(1 for r in rows if r["exclude_reason"] == "pass"),
                "team_count": sum(1 for r in rows if r["exclude_reason"] == "team"),
                "revenue_start": REVENUE_START,
            },
            "revenue_7d": _revenue_7d(real),
            "undelivered": [_out_row(r, statuses, names) for r in chunk],
            "undelivered_total": len(undeliv),
            "undelivered_has_next": page * _PAGE < len(undeliv),
        }

    def _revenue_7d(real_rows):
        """REAL paid revenue per day for the last 7 calendar days (UTC), test
        payments already excluded. Days with no sales are 0 (not omitted) so the
        chart is honest. Visitors are NOT included — GA4 isn't connected."""
        today = datetime.utcnow().date()
        buckets = [(today - timedelta(days=i)) for i in range(6, -1, -1)]
        by_day = {d.isoformat(): 0 for d in buckets}
        for r in real_rows:
            day = (r.get("created_at") or "")[:10]
            if day in by_day:
                by_day[day] += r["amount_inr"]
        return [{"date": d.isoformat(),
                 "day": d.strftime("%a"),
                 "paid_inr": by_day[d.isoformat()]} for d in buckets]

    @app.get("/api/admin/deliveries")
    def admin_deliveries(request: Request, key: str = "", before: str = "", limit: int = _PAGE):
        """One page of real paid reports, newest first (keyset on created_at, id).
        `before` is the `next` value of the previous page: '<created_at>|<rid>'."""
        _gate(request, key)
        limit = max(1, min(limit, _DELIV_CAP))
        rows = _paid_light()
        statuses = store.all_statuses(db)
        real = [r for r in rows if not r["is_test"]]
        done = ("delivered", "read", "sent")
        counts = {
            "total_real": len(real),
            "delivered": sum(1 for r in real if _status_of(statuses, r["rid"]) in done),
            "pending": sum(1 for r in real if _status_of(statuses, r["rid"]) in ("pending", "failed")),
            "team_excluded": len(rows) - len(real),
        }
        if before:
            # follow the SQL order (MySQL sorts ids case-insensitively, Python does not)
            ca, _, rid = before.partition("|")
            at = next((i for i, r in enumerate(real)
                       if r["rid"] == rid and r["created_at"] == ca), None)
            # cursor row gone: keep its whole second (a repeat is better than a missed report)
            real = real[at + 1:] if at is not None else [r for r in real if r["created_at"] <= ca]
        chunk = real[:limit + 1]
        more = len(chunk) > limit
        chunk = chunk[:limit]
        names = _names([r["rid"] for r in chunk])     # 50 primary-key reads: no slot
        return {
            "deliveries": [_out_row(r, statuses, names) for r in chunk],
            "counts": counts,
            "next": (chunk[-1]["created_at"] + "|" + chunk[-1]["rid"]) if more and chunk else None,
        }

    @app.get("/api/admin/customers")
    def admin_customers(request: Request, key: str = "", q: str = "",
                        cat: str = "customers", page: int = 1):
        """One page (50) of customers (has a real paid payment) or testers (none).
        Team phones/emails are skipped. Search: see store.parse_query."""
        _gate(request, key)
        if cat not in ("customers", "testers"):
            raise HTTPException(422, "cat must be customers or testers")
        page = _page_no(page)
        kind, val = store.parse_query(q)
        if kind == "too_short":
            return {"cat": cat, "rows": [], "page": page, "has_next": False,
                    "note": "type at least 4 digits or 3 letters"}
        team_phones, team_emails = store.team_sets(db)
        team_labels = _team_label_map_from(store.team_all(db))
        phones, emails = sorted(team_phones), sorted(team_emails)

        def run(kind, val, by_cat=True):
            where, params = ["COALESCE(NULLIF(" + _DELIVER + ",''), NULLIF(lp.payment_contact,'')) IS NOT NULL"], []
            sw = _search_where(kind, val, loose=True)
            if sw:
                where.append(sw[0]); params += sw[1]
            if phones:
                ph = ",".join(["%s"] * len(phones))
                where.append(f"{_D10} NOT IN ({ph}) AND {_P10} NOT IN ({ph})")
                params += phones + phones
            if emails:
                em = ",".join(["%s"] * len(emails))
                where.append(f"COALESCE(LOWER(lp.payment_email),'') NOT IN ({em})")
                params += emails
            sql = (
                "SELECT phone, MAX(uname), COUNT(*), SUM(paid), "
                "SUM(CASE WHEN realpay THEN COALESCE(amt,0) ELSE 0 END), MAX(created_at), "
                "SUBSTRING_INDEX(GROUP_CONCAT(rid ORDER BY created_at DESC), ',', 1), "
                "MAX(dphone), MAX(ppay) FROM ("
                "SELECT r.id AS rid, r.created_at AS created_at, u.name AS uname, "
                "(r.status='paid') AS paid, "
                "COALESCE(NULLIF(" + _DELIVER + ",''), NULLIF(lp.payment_contact,'')) AS phone, "
                "NULLIF(" + _DELIVER + ",'') AS dphone, lp.payment_contact AS ppay, "
                "lp.amount_paise AS amt, " + _REAL_PAY + " AS realpay "
                + _FROM + "WHERE " + " AND ".join(where) + ") t "
                "GROUP BY phone " + ("HAVING COALESCE(MAX(realpay),0) = %s " if by_cat else "")
                + "ORDER BY MAX(created_at) DESC, phone DESC LIMIT %s OFFSET %s")
            args = ([_RS] + params + ([1 if cat == "customers" else 0] if by_cat else [])
                    + [_PAGE + 1, (page - 1) * _PAGE])
            return _query(sql, tuple(args))

        def whole_customers(kind, val):
            """A report id / payment id / email only finds rows: re-read each found
            customer by phone so the totals and the category are the true ones."""
            found = [r[0] for r in run(kind, val, by_cat=False)[:_PAGE]]
            out = []
            for ph in found:
                k, v = store.parse_query(ph)
                full = run(k, v) if k in ("phone_exact", "phone_full") else []
                out += [r for r in full if r[0] == ph]
            return out

        with _slot():
            rows = whole_customers(kind, val) if kind in ("report_id", "payment_id", "email") else run(kind, val)
            if not rows and kind == "report_id" and page == 1:
                rows = run("name", val)       # not a report id after all: try it as a name
            names = _names([r[6] for r in rows[:_PAGE] if not r[1]])
            nophone = []
            if not rows and kind == "report_id" and page == 1:
                # a report with no phone at all is not a customers row; find it by its id
                nophone = _query(
                    "SELECT r.id, r.created_at, u.name, " + _REAL_PAY + ", (r.status='paid') "
                    + _FROM + "WHERE r.id = %s AND COALESCE(NULLIF(" + _DELIVER + ",''), "
                    "NULLIF(lp.payment_contact,'')) IS NULL", (_RS, val))
        if nophone:
            rid, ca, uname, real, paid = nophone[0]
            if bool(real) == (cat == "customers"):
                return {"cat": cat, "page": 1, "has_next": False, "note": "", "rows": [{
                    "phone": "", "rid": rid, "name": uname or "there", "reports": 1,
                    "paid": int(paid or 0), "spend_inr": 0, "last_at": _iso(ca),
                    "team_tag": "", "pay_phone": "", "no_account_number": True}]}
        out = []
        for phone, uname, n, paid, spend, last, sample_rid, dphone, ppay in rows[:_PAGE]:
            out.append({
                "phone": phone, "name": uname or names.get(sample_rid) or "there",
                "reports": int(n), "paid": int(paid or 0),
                "spend_inr": int(spend or 0) // 100, "last_at": _iso(last),
                "team_tag": _phone_tag(phone, "", team_labels, team_phones),
                "pay_phone": ppay or "", "no_account_number": dphone is None,
            })
        note = ("" if out or kind != "name" else
                "No match. Name search checks account names only; try the phone, email or a report id.")
        return {"cat": cat, "rows": out, "page": page,
                "has_next": len(rows) > _PAGE, "note": note}

    @app.get("/api/admin/developers")
    def admin_developers(request: Request, key: str = ""):
        """Team members with the money they spent (exact phone match)."""
        _gate(request, key)
        team_data = store.team_all(db)
        tphones = sorted({p["value"] for p in team_data.get("phones", [])})
        dev_spend = {}
        if tphones:
            ph = ",".join(["%s"] * len(tphones))
            with _slot():
                rp = _query(
                    f"SELECT {_D10}, {_P10}, lp.amount_paise " + _FROM +
                    "WHERE lp.razorpay_payment_id REGEXP '^pay_' "
                    f"AND ({_D10} IN ({ph}) OR {_P10} IN ({ph}))", tuple(tphones * 2))
            for d10, p10, amt in rp:
                matched = next((tp for tp in tphones if tp in (d10, p10)), None)
                if not matched:
                    continue
                e = dev_spend.setdefault(matched, {"spend_inr": 0, "paid_count": 0})
                e["spend_inr"] += (amt or 0) // 100
                e["paid_count"] += 1
        linked_map = {}
        for p in team_data.get("phones", []):
            lt = p.get("linked_to", "")
            if lt:
                linked_map.setdefault(lt, []).append(p["value"])
        developers = []
        for p in team_data.get("phones", []):
            val = p["value"]
            if p.get("linked_to", ""):
                continue
            sp = dev_spend.get(val) or {}
            total_spend = sp.get("spend_inr", 0)
            total_paid = sp.get("paid_count", 0)
            linked_phones = linked_map.get(val, [])
            for lp in linked_phones:
                lsp = dev_spend.get(lp) or {}
                total_spend += lsp.get("spend_inr", 0)
                total_paid += lsp.get("paid_count", 0)
            entry = {
                "value": val, "kind": "phone",
                "label": p.get("label", ""), "added_at": p.get("added_at", ""),
                "spend_inr": total_spend, "paid_count": total_paid,
            }
            if linked_phones:
                entry["linked"] = [{
                    "value": lp,
                    "label": next((x.get("label", "") for x in team_data["phones"]
                                   if x["value"] == lp), ""),
                    "spend_inr": (dev_spend.get(lp) or {}).get("spend_inr", 0),
                    "paid_count": (dev_spend.get(lp) or {}).get("paid_count", 0)}
                    for lp in linked_phones]
            developers.append(entry)
        for e in team_data.get("emails", []):
            developers.append({
                "value": e["value"], "kind": "email",
                "label": e.get("label", ""), "added_at": e.get("added_at", ""),
                "spend_inr": 0, "paid_count": 0,
            })
        return {"developers": developers}

    @app.get("/api/admin/customer")
    def admin_customer(request: Request, key: str = "", phone: str = ""):
        """Report history for ONE exact lookup: a full phone number (10 digits, or with
        a country code up to 15 digits), an email, or a report / payment id. Anything
        looser is a 422. At most 200 rows."""
        _gate(request, key)
        phone = (phone or "").strip()
        if not phone:
            raise HTTPException(422, "phone required")
        kind, val = store.parse_query(phone)
        if kind == "phone_full" and len(val) > 15:      # E.164 max
            kind = "too_long"
        if kind not in ("phone_exact", "phone_full", "email", "payment_id", "report_id"):
            raise HTTPException(422, "use a full phone number, email, report id or payment id")
        sw = _search_where(kind, val)
        team_data = store.team_all(db)
        team_phones = {p["value"] for p in team_data["phones"]}
        team_emails = {e["value"] for e in team_data["emails"]}
        team_labels = _team_label_map_from(team_data)
        statuses = store.all_statuses(db)
        with _slot():
            rows = _query(
                "SELECT r.id, r.created_at, r.status, r.product, " + _DELIVER + ", "
                "lp.payment_contact, " + _PAYID + ", lp.amount_paise, r.variant, "
                "lp.payment_email " + _FROM + "WHERE " + sw[0]
                + " ORDER BY r.created_at DESC, r.id DESC LIMIT 200", tuple(sw[1]))
            names = _names([r[0] for r in rows])
        history = []
        for (rid, ca, rstatus, product, deliver_phone, pay_phone, payment_id, amt,
             variant, pay_email) in rows:
            created_at = _iso(ca)
            paid = rstatus == "paid"
            payload = {"name": names.get(rid, ""), "meta": {"variant": variant or "direct"}}
            if amt is not None:
                amount_inr = amt // 100
            elif paid:
                amount_inr = order_amount_paise({"product": product, "payload": payload}) // 100
            else:
                amount_inr = 0
            st = statuses.get(rid) or {}
            reason = _classify_exclusion(created_at, deliver_phone, pay_phone,
                                         pay_email, team_phones, team_emails,
                                         payment_id) if paid else ""
            history.append({
                "rid": rid, "created_at": created_at,
                "product": _product_label(payload), "amount_inr": amount_inr,
                "paid": paid, "is_test": bool(reason), "exclude_reason": reason,
                "payment_id": payment_id or "", "pay_phone": pay_phone or "",
                "deliver_phone": deliver_phone or "",
                "team_tag": _phone_tag(deliver_phone, pay_phone, team_labels, team_phones),
                "status": st.get("status") or ("pending" if paid else "unpaid"),
                "report_url": f"/report/{rid}", "pdf_url": f"/report/{rid}.pdf",
                "forward_message": _forward_message(payload, rid, amount_inr),
            })
        return {"phone": phone, "history": history}

    @app.post("/api/admin/delivery_status")
    def admin_delivery_status(request: Request, body: dict, key: str = ""):
        _gate(request, key)
        rid = (body or {}).get("rid", "")
        status = (body or {}).get("status", "")
        note = (body or {}).get("note", "")
        if not rid or not status:
            raise HTTPException(422, "rid and status required")
        if not isinstance(rid, str) or not isinstance(status, str) or not isinstance(note, (str, type(None))):
            raise HTTPException(422, "rid, status and note must be text")
        # verify the report exists (don't create orphan status rows)
        rec = get_report(rid)
        if not rec:
            raise HTTPException(404, "report not found")
        try:
            status, note = store.validate_delivery_status(status, note)
        except ValueError as e:
            raise HTTPException(422, str(e))
        if not rec.get("paid"):
            raise HTTPException(422, "report is not paid")
        row = store.set_status(db, rid, status, note)
        _clear_cache()
        return {"ok": True, "row": row}

    @app.get("/api/admin/payments_list")
    def admin_payments_list(request: Request, key: str = "", page: int = 1,
                            who: str = "all", range_: str = Query("all", alias="range")):
        """Paid reports with their real payment details, 50 per page. Cards and the
        product funnel come from the same cached summary (all time, not filtered)."""
        _gate(request, key)
        page = _page_no(page)
        rows = _paid_light()
        now_ist = datetime.utcnow() + _IST
        start = None
        if range_ == "today":
            start = now_ist.replace(hour=0, minute=0, second=0, microsecond=0)
        elif range_ == "week":
            start = now_ist - timedelta(days=7)
        elif range_ == "month":
            start = now_ist.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        start_iso = (start - _IST).isoformat() if start else ""
        sel = [r for r in rows
               if (who != "real" or not r["is_test"]) and (who != "team" or r["is_test"])
               and r["paid_time"] >= start_iso]
        sel.sort(key=lambda r: (r["paid_time"], r["rid"]), reverse=True)
        chunk = sel[(page - 1) * _PAGE: page * _PAGE]
        real = [r for r in rows if not r["is_test"]]
        test = [r for r in rows if r["is_test"]]
        funnel = {}
        for r in rows:
            f = funnel.setdefault(r["product"], {"page": r["product"], "kundlis_created": 0,
                                                 "paid_reports": 0, "revenue_inr": 0})
            f["kundlis_created"] += 1
            if not r["is_test"]:
                f["paid_reports"] += 1
                f["revenue_inr"] += r["amount_inr"]
        rv, tv = sum(r["amount_inr"] for r in real), sum(r["amount_inr"] for r in test)
        return {
            "page": page, "has_next": page * _PAGE < len(sel),
            "rows": [{
                "time": r["paid_time"], "amount_paise": r["amount_paise"],
                "amount_inr": r["amount_paise"] // 100, "method": r["method"],
                "contact": r["pay_phone"], "payment_id": r["payment_id"],
                "report_id": r["rid"], "is_test": r["is_test"], "is_team": r["is_test"],
                "team_tag": r["team_tag"]} for r in chunk],
            "cards": {"real_count": len(real), "real_revenue_inr": rv,
                      "team_count": len(test), "team_revenue_inr": tv,
                      "total_count": len(rows), "total_revenue_inr": rv + tv},
            "funnel": list(funnel.values()),
        }

    @app.get("/api/admin/config")
    def admin_config(request: Request, key: str = ""):
        _gate(request, key)
        # Placeholder values for tabs with no live source yet (see config.py),
        # PLUS server-computed wallet states (runway + sustain date) and today's date — so the UI never has to compute dates.
        today = datetime.utcnow().date().isoformat()
        cfg = dict(CONFIG)
        cfg["wallet_states"] = money.wallet_states(today=today)
        cfg["today"] = today
        cfg["thresholds"] = {"warn_days": WARN_DAYS, "critical_days": CRITICAL_DAYS}
        db_ledger = store.ledger_all(db)
        sr = dict(cfg.get("spend_revenue") or {})
        sr["ledger"] = db_ledger + (sr.get("ledger") or [])
        cfg["spend_revenue"] = sr
        llm_stats = store.llm_log_stats(db)
        llm_recent = store.llm_log_recent(db, limit=30)
        llm = dict(cfg.get("llm") or {})
        llm["live_today"] = llm_stats["live_today"]
        llm["fallbacks"] = llm_stats["fallbacks"]
        llm["avg_gen_s"] = llm_stats["avg_gen_s"]
        llm["slowest_s"] = llm_stats["slowest_s"]
        llm["recent"] = llm_recent
        cfg["llm"] = llm
        return JSONResponse({"config": cfg, "site_base": SITE_BASE})

    @app.get("/api/admin/payments")
    def admin_payments(request: Request, key: str = ""):
        """Live Razorpay payment history. Returns only captured (real money)
        payments, with team exclusion tags and pass-vs-real classification."""
        _gate(request, key)
        rzp = providers.razorpay_payments(limit=200)
        team_phones, team_emails = store.team_sets(db)
        team_labels = _team_label_map_from(store.team_all(db))
        payments = []
        real_revenue = 0
        team_revenue = 0
        for p in rzp.get("payments", []):
            contact = p.get("contact") or ""
            email = p.get("email") or ""
            tag = ""
            is_team = False
            normed = store.norm_phone(contact)
            normed_email = store.norm_email(email)
            if normed in team_phones:
                is_team = True
                tag = team_labels.get(normed) or "team"
            elif normed_email and normed_email in team_emails:
                is_team = True
                tag = team_labels.get(normed_email) or "team"
            if not is_team:
                real_revenue += p.get("amount_inr", 0)
            else:
                team_revenue += p.get("amount_inr", 0)
            payments.append({
                "id": p.get("id", ""),
                "amount_inr": p.get("amount_inr", 0),
                "contact": contact,
                "email": p.get("email", ""),
                "method": p.get("method", ""),
                "created_at": p.get("created_at", ""),
                "order_id": p.get("order_id", ""),
                "report_id": (p.get("notes") or {}).get("report_id", ""),
                "is_team": is_team,
                "team_tag": tag,
            })
        return {
            "live": rzp.get("live", False),
            "payments": payments,
            "real_revenue": real_revenue,
            "team_revenue": team_revenue,
            "total_count": len(payments),
            "real_count": sum(1 for p in payments if not p["is_team"]),
            "team_count": sum(1 for p in payments if p["is_team"]),
            "note": rzp.get("note", ""),
        }

    # ------------------------------------------------ ops event recording + live health
    @app.post("/api/admin/ops_event")
    def admin_ops_event(request: Request, body: dict, key: str = ""):
        """Record an ops event (run/rollback/alert). Called by GitHub Actions
        workflows after each watcher or robot-customer run."""
        _gate(request, key)
        kind = (body or {}).get("kind", "")
        if kind not in ("watcher", "robot", "rollback", "alert", "deploy"):
            raise HTTPException(422, "kind must be watcher, robot, rollback, alert, or deploy")
        row = store.ops_log_add(db, kind,
                                status=(body or {}).get("status", ""),
                                detail=(body or {}).get("detail", ""),
                                run_url=(body or {}).get("run_url", ""),
                                from_ver=(body or {}).get("from_ver", ""),
                                to_ver=(body or {}).get("to_ver", ""),
                                severity=(body or {}).get("severity", ""))
        return {"ok": True, "row": row}

    @app.get("/api/admin/ops_health")
    def admin_ops_health(request: Request, key: str = ""):
        """Live health check — hits the app's own healthz endpoints and returns
        green/red per check. Called when the Ops tab opens."""
        _gate(request, key)
        import urllib.request
        base = str(request.base_url).rstrip("/")
        checks = []
        for name, path in [("DB liveness", "/healthz"),
                           ("DB write-durability", "/healthz/db")]:
            try:
                r = urllib.request.urlopen(base + path, timeout=10)
                ok = r.status == 200
            except Exception:
                ok = False
            checks.append({"name": name, "ok": ok})
        try:
            otp_url = base + "/api/otp/health?key=" + (_admin_secret() or "")
            r = urllib.request.urlopen(otp_url, timeout=10)
            otp_ok = r.status == 200
        except Exception:
            otp_ok = False
        checks.append({"name": "OTP provider", "ok": otp_ok})
        try:
            pdf_url = base + "/api/pdf_health?key=" + (_admin_secret() or "")
            r = urllib.request.urlopen(pdf_url, timeout=15)
            pdf_data = json.loads(r.read().decode())
            pdf_ok = pdf_data.get("render_ok", False)
        except Exception:
            pdf_ok = False
        checks.append({"name": "PDF engine", "ok": pdf_ok})
        try:
            llm_url = base + "/api/admin/llm_health?key=" + (_admin_secret() or "")
            r = urllib.request.urlopen(llm_url, timeout=15)
            llm_data = json.loads(r.read().decode())
            llm_ok = llm_data.get("ok", False)
        except Exception:
            llm_ok = False
        checks.append({"name": "LLM (Anthropic)", "ok": llm_ok})
        return {
            "checks": checks,
            "all_ok": all(c["ok"] for c in checks),
            "last_watcher": store.ops_log_last(db, "watcher"),
            "last_robot": store.ops_log_last(db, "robot"),
            "last_rollback": store.ops_log_last(db, "rollback"),
            "last_deploy": store.ops_log_last(db, "deploy"),
            "watcher_events": store.ops_log_recent(db, limit=50, kind="watcher"),
            "robot_events": store.ops_log_recent(db, limit=50, kind="robot"),
            "rollbacks": store.ops_log_recent(db, limit=20, kind="rollback"),
            "deploy_events": store.ops_log_recent(db, limit=20, kind="deploy"),
        }

    # ------------------------------------------------ LLM health
    @app.get("/api/admin/llm_health")
    def admin_llm_health(request: Request, key: str = ""):
        """Verify the Anthropic API key is set AND accepted by the API.

        Sends a single tiny prompt ("Reply OK") to claude-haiku-4-5-20251001
        with max_tokens=5 — cost per call is well under $0.001. Never raises;
        always returns JSON with ``ok`` true/false."""
        _gate(request, key)
        import json as _json, urllib.error, urllib.request

        api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
        if not api_key:
            return {"ok": False, "error": "ANTHROPIC_API_KEY not set"}

        model = "claude-haiku-4-5-20251001"
        body = _json.dumps({
            "model": model,
            "max_tokens": 5,
            "messages": [{"role": "user", "content": "Reply OK"}],
        }).encode()
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        req = urllib.request.Request(
            "https://api.anthropic.com/v1/messages",
            data=body, headers=headers, method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = _json.loads(resp.read().decode())
            reply = "".join(
                p.get("text", "") for p in (data.get("content") or [])
                if p.get("type") == "text"
            )
            return {"ok": True, "model": model,
                    "note": f"API responded: {reply[:40]}"}
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                detail = e.read().decode()[:200]
            except Exception:
                pass
            return {"ok": False, "model": model,
                    "error": f"HTTP {e.code}", "detail": detail}
        except Exception as e:
            return {"ok": False, "model": model,
                    "error": f"{type(e).__name__}: {e}"}

    # ------------------------------------------------ Razorpay health
    @app.get("/api/admin/razorpay_health")
    def admin_razorpay_health(request: Request, key: str = ""):
        """Verify Razorpay credentials are set AND accepted by the API.

        Fetches a single payment (count=1) using Basic auth — the lightest
        authenticated call available. Never raises; always returns JSON with
        ``ok`` true/false."""
        _gate(request, key)
        import json as _json, urllib.error, urllib.request

        key_id = os.getenv("RAZORPAY_KEY_ID", "").strip()
        key_secret = os.getenv("RAZORPAY_KEY_SECRET", "").strip()
        if not key_id:
            return {"ok": False, "error": "RAZORPAY_KEY_ID not set"}
        if not key_secret:
            return {"ok": False, "error": "RAZORPAY_KEY_SECRET not set"}

        auth = base64.b64encode(f"{key_id}:{key_secret}".encode()).decode()
        req = urllib.request.Request(
            "https://api.razorpay.com/v1/payments?count=1",
            headers={"Authorization": "Basic " + auth},
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = _json.loads(resp.read().decode())
            count = len(data.get("items") or [])
            return {"ok": True,
                    "note": f"credentials accepted ({count} payment(s) returned)"}
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                detail = e.read().decode()[:200]
            except Exception:
                pass
            return {"ok": False,
                    "error": f"HTTP {e.code}", "detail": detail}
        except Exception as e:
            return {"ok": False,
                    "error": f"{type(e).__name__}: {e}"}

    # ------------------------------------------------ robot cleanup
    @app.get("/api/admin/robot_cleanup")
    def admin_robot_preview(request: Request, key: str = ""):
        _gate(request, key)
        return store.robot_cleanup(db, dry_run=True)

    @app.post("/api/admin/robot_cleanup")
    def admin_robot_cleanup(request: Request, key: str = ""):
        _gate(request, key)
        return store.robot_cleanup(db, dry_run=False)

    # ------------------------------------------------ team exclusion allowlist
    def _valid_pass(passcode):
        """Team-management passcode. Order: DASH_TEAM_PASSCODE, else ADMIN_KEY,
        else STATS_KEY (via the app's validator). No secret is hardcoded."""
        want = os.getenv("DASH_TEAM_PASSCODE", "") or os.getenv("ADMIN_KEY", "")
        if want:
            return hmac.compare_digest(passcode or "", want)
        return valid_admin_key(passcode)   # fallback: STATS_KEY doubles as the passcode

    def _team_gate(request, key, passcode):
        # a valid admin session (cookie or key) AND the team passcode
        if not _authed(request, key) or not _valid_pass(passcode):
            raise HTTPException(403, "forbidden")

    @app.get("/api/admin/team")
    def admin_team_list(request: Request, key: str = "", passcode: str = Query("", alias="pass")):
        _team_gate(request, key, passcode)
        return store.team_all(db)

    @app.post("/api/admin/team")
    def admin_team_add(request: Request, body: dict, key: str = "", passcode: str = Query("", alias="pass")):
        _team_gate(request, key, passcode)
        kind = (body or {}).get("kind", "")
        value = (body or {}).get("value", "")
        label = (body or {}).get("label", "")
        try:
            row = store.team_add(db, kind, value, label)
        except ValueError as e:
            raise HTTPException(422, str(e))
        _clear_cache()
        return {"ok": True, "row": row}

    @app.post("/api/admin/team/remove")
    def admin_team_remove(request: Request, body: dict, key: str = "", passcode: str = Query("", alias="pass")):
        _team_gate(request, key, passcode)
        value = (body or {}).get("value", "")
        if not value:
            raise HTTPException(422, "value required")
        removed = store.team_remove(db, value)
        _clear_cache()
        return {"ok": True, "removed": removed}

    @app.post("/api/admin/team/link")
    def admin_team_link(request: Request, body: dict, key: str = "", passcode: str = Query("", alias="pass")):
        _team_gate(request, key, passcode)
        secondary = (body or {}).get("secondary", "")
        primary = (body or {}).get("primary", "")
        if not secondary or not primary:
            raise HTTPException(422, "secondary and primary required")
        try:
            return {"ok": True, **store.team_link(db, secondary, primary)}
        except ValueError as e:
            raise HTTPException(422, str(e))

    @app.post("/api/admin/team/unlink")
    def admin_team_unlink(request: Request, body: dict, key: str = "", passcode: str = Query("", alias="pass")):
        _team_gate(request, key, passcode)
        value = (body or {}).get("value", "")
        if not value:
            raise HTTPException(422, "value required")
        return {"ok": True, **store.team_unlink(db, value)}

    # ------------------------------------------------ ledger (manual top-ups)
    @app.get("/api/admin/ledger")
    def admin_ledger(request: Request, key: str = ""):
        _gate(request, key)
        return {"ledger": store.ledger_all(db)}

    @app.post("/api/admin/ledger")
    def admin_ledger_add(request: Request, body: dict, key: str = ""):
        _gate(request, key)
        try:
            row = store.ledger_add(
                db,
                service=(body or {}).get("service", ""),
                entry=(body or {}).get("entry", "deposit"),
                amount=(body or {}).get("amount", ""),
                date=(body or {}).get("date", ""),
                note=(body or {}).get("note", ""),
            )
        except ValueError as e:
            raise HTTPException(422, str(e))
        return {"ok": True, "row": row}

    @app.post("/api/admin/backfill_amounts")
    def admin_backfill_amounts(request: Request, key: str = ""):
        """One-shot backfill: for every paid report that has a Razorpay payment_id
        but no stored amount_paise, fetch the amount from Razorpay and store it.
        Free passes get amount_paise=0. Demo gets amount_paise=0."""
        _gate(request, key)
        # v2: the ACTUAL charged amount is captured on the payment row at capture
        # time (payments.amount_paise) — never recomputed later — so there is
        # nothing to backfill onto reports. Kept as a no-op so the admin URL responds.
        return {"backfilled": 0, "errors": 0, "total": 0,
                "note": "obsolete in v2 (amount captured on the payment row)"}

    # ------------------------------------------------ OTP login delivery log
    @app.get("/api/admin/otp_logins")
    def admin_otp_logins(request: Request, key: str = ""):
        """Login-OTP log from dash_otp_log (append-only — every OTP send is
        recorded and never deleted). The old login_otps table is a pending-OTP
        store (PK on mobile, deletes on verify) so it's useless for history.

        SECURITY: the OTP code is NEVER stored or returned here.
        Status reflects what we recorded at send/verify time:
        sent = we asked MC to send it, verified = user entered correct code,
        locked = 5+ wrong attempts."""
        _gate(request, key)
        mc_ready = _mc_configured()
        this_month = datetime.utcnow().isoformat()[:7]
        logins = store.otp_log_recent(db, limit=200)
        month_count = sum(1 for r in logins if (r.get("time") or "")[:7] == this_month)
        est_inr = round(month_count * 0.30, 2)
        note = ("Connect Message Central API for delivered/rejected status."
                if not mc_ready else
                "Message Central configured — wire its reports API for "
                "delivered/rejected status.")
        return {
            "logins": logins,
            "month_count": month_count,
            "cost_estimate": {
                "per_otp_inr": 0.30,
                "month_inr": est_inr,
                "line": f"~₹0.30/OTP · ₹{est_inr}/mo (est)",
                "estimated": True,
            },
            "mc_configured": mc_ready,
            "note": note,
        }


def _login_html(admin_path, error=False):
    """Tiny gate page shown at /{ADMIN_PATH} without a valid session. Posts the
    key to /{ADMIN_PATH}/login, which sets a signed HttpOnly cookie — so the key
    never rides in the URL. Never exposes any dashboard data."""
    action = "/" + admin_path + "/login"
    err = ("<p style='color:#B3372B'>Wrong key — try again.</p>" if error else
           "<p>Enter the admin key to continue.</p>")
    return (
        "<!doctype html><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<meta name='robots' content='noindex,nofollow'>"
        "<title>Axtroshastra Admin — sign in</title>"
        "<style>body{background:#EFE8D8;color:#4A3D2A;font:15px/1.6 -apple-system,"
        "BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;display:flex;min-height:100vh;"
        "align-items:center;justify-content:center;margin:0}"
        ".box{background:#FBF7EF;border:1px solid #E7DCC6;border-radius:14px;padding:26px 28px;"
        "max-width:340px;width:92%;box-shadow:0 3px 14px rgba(90,60,20,.08)}"
        "h1{font:600 20px/1.2 Georgia,serif;color:#3a2c18;margin:0 0 6px}"
        "p{color:#9c8f77;font-size:13px;margin:0 0 16px}"
        "input{width:100%;padding:11px 13px;border:1px solid #E7DCC6;border-radius:9px;"
        "background:#F6F0E2;font-size:14px;color:#4A3D2A;box-sizing:border-box}"
        "button{width:100%;margin-top:12px;padding:11px;border:0;border-radius:9px;"
        "background:#3a2c18;color:#EFE8D8;font:600 14px/1 -apple-system,sans-serif;cursor:pointer}"
        "</style>"
        "<form class='box' method='post' action='" + _html.escape(action, quote=True) + "'>"
        "<h1>Admin dashboard</h1>"
        + err +
        "<input name='key' type='password' placeholder='Admin key' autofocus autocomplete='current-password'>"
        "<button type='submit'>Sign in</button>"
        "</form>"
    )
