"""winback.py - PURE logic for the abandoned-checkout WhatsApp reminder.

Sends nothing itself: api.py runs run_once() on a daemon thread and passes the sender in.
Functions take an open pymysql connection and DO NOT commit (caller commits).

TIMEZONE: naive UTC everywhere. payments.created_at is DATETIME DEFAULT
CURRENT_TIMESTAMP (db/schema_v2.sql:199), i.e. the MySQL session zone, and the
code that writes times by hand uses UTC (db/payments_v2.py _now, api.py utcnow).
ponytail: assumes the DB server zone is UTC (RDS default); if not, windows shift.
"""
import os
import re
from datetime import datetime, timedelta, timezone

from dashboard import store as _dash   # ONE definition of robot/test names + email normalising (CLAUDE.md section 13)

# ---- tunables --------------------------------------------------------------
INTERVAL_MIN = 15   # window width AND clock grid (job runs on this grid)
DELAY_MIN = 15      # wait after checkout start before reminding
TEMPLATE = "checkout_reminder"   # message_log.template for this job (db/message_log.sql)

# (product, variant) -> funnel page path. variant is reports.variant, which the pages set to
# location.pathname (jeevan, milan, marriage-v3, business-growth, career-intelligence(-v2)); iq-test
# posts a fixed '/en/iq-test'. Targets are the canonical routes in api.py (look them up by route name,
# line numbers drift); legacy paths (/jeevan, /milan, /match, ...) 301 to them, keeping ?rid=.
# THIS DICT IS ALSO THE IN-SCOPE SET: edit it to add/remove funnels.
# Out of v1 on purpose: popup funnels (career, shaadi /en/marriage, career-growth),
# vastu-career, relationship-harmony, marriage-v2/v4, diwali, annual.
LINKS = {
    ("blueprint", "/en/life-blueprint"): "/en/life-blueprint",
    ("blueprint", "/en/jeevan"): "/en/life-blueprint",
    ("blueprint", "/jeevan"): "/en/life-blueprint",
    ("blueprint", "/hi/life-blueprint"): "/hi/life-blueprint",
    ("blueprint", "/hi/jeevan"): "/hi/life-blueprint",
    ("milan", "/en/compatibility"): "/en/compatibility",      
    ("milan", "/milan"): "/en/compatibility",
    ("milan", "/match"): "/en/compatibility",
    ("milan", "/hi/compatibility"): "/hi/compatibility",      
    ("career_intelligence", "/en/career-intelligence"): "/en/career-intelligence",        
    ("career_intelligence_v2", "/en/career-intelligence-v2"): "/en/career-intelligence-v2",  # api.py:3885
    ("vyapar", "/en/business-growth"): "/en/business-growth", 
    ("vyapar", "/hi/business-growth"): "/hi/business-growth", 
    ("marriage", "/en/marriage-v3"): "/en/marriage-v3",       
    ("marriage", "/hi/marriage-v3"): "/hi/marriage-v3",       
    ("iq_test", "/en/iq-test"): "/en/iq-test",                
}


# products whose stored variant is not trusted (any variant works; they have one page)
DEFAULT_PATH = {"iq_test": "/en/iq-test"}


def build_link(base_url, product, variant, lang, rid):
    """Funnel page URL + ?rid=. None when the funnel has no mapped page (caller skips).
    `lang` is unused: the variant path already carries /en or /hi."""
    path = LINKS.get((product, variant)) or DEFAULT_PATH.get(product)
    return f"{(base_url or '').rstrip('/')}{path}?rid={rid}" if path else None


# ---- window math (pure) ----------------------------------------------------
_EPOCH = datetime(1970, 1, 1)


def window(now=None, interval_min=INTERVAL_MIN, delay_min=DELAY_MIN):
    """Half-open [start, end) of payment created_at times to handle at `now`
    (naive UTC). end = (now - delay) floored to the interval grid, start = end -
    interval. Any rerun inside the same grid slot returns the same window.
    E.g. 10:00, 15, 15 -> [09:30, 09:45)."""
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    step = timedelta(minutes=interval_min)
    end = _EPOCH + ((now - timedelta(minutes=delay_min) - _EPOCH) // step) * step
    return end - step, end


# ---- team / test numbers ---------------------------------------------------
def _tail(phone):
    d = re.sub(r"\D", "", phone or "")
    return d[-10:]   # same normalisation as dashboard/store.py norm_phone (last 10 digits)


def is_team_or_test_number(phone, team_phones=()):
    """True if this number must never be messaged. Blocklist = env WINBACK_BLOCKLIST
    (comma-separated) plus `team_phones` (pass dashboard store.team_sets(db)[0], the
    existing dash_team list, dashboard/store.py:188). Compared on the last 10 digits."""
    blocked = {_tail(p) for p in (os.getenv("WINBACK_BLOCKLIST") or "").split(",")}
    blocked |= {_tail(p) for p in team_phones}
    blocked.discard("")
    return _tail(phone) in blocked


# ---- finder ----------------------------------------------------------------
def _scope_sql():
    """(sql, params) limiting reports to LINKS products, and to LINKS variants where
    a product has any (iq_test's variant is not trusted, so it is any-variant)."""
    prods = {}
    for p, v in LINKS:
        prods.setdefault(p, []).append(v)
    parts, params = [], []
    for p, vs in prods.items():
        if p == "iq_test":
            parts.append("r.product=%s"); params.append(p)
        else:
            parts.append("(r.product=%s AND r.variant IN (%s))" % ("%s", ",".join(["%s"] * len(vs))))
            params += [p, *vs]
    return "(" + " OR ".join(parts) + ")", params


def find_abandoned(conn, start, end, limit=500):
    """One dict per PERSON (their latest abandoned report) with a 'created' payment in
    [start, end) who never paid, was never reminded, has a phone, and is an in-scope funnel.
    Never touches reports.report_data. A person = the last 10 digits of the mobile, so +91 / +1 or
    a 0-prefix cannot make one human two people. Phone = the REPORT OWNER's number (reports.user_id),
    never a payment row's older user. Name = the 'self' report_subjects name, else None.
    Excluded here: anyone with a captured OR refunded payment on any report, anyone already in
    message_log (checkout_reminder rows, keyed by the phone recorded at claim time, so a later owner change cannot hide or
    repeat them), anyone with newer payment activity on ANY report (still checking out), blocked/deleted
    users, and robot/test 'self' names (dashboard.store patterns, plus a bare Test/Robot/Smoke, trimmed).
    The cap applies to PEOPLE after the dedupe; each dict carries _capped=True when people were cut.
    Not filtered here: team numbers/emails (run_once) or unmapped links."""
    scope, sparams = _scope_sql()
    pats = list(_dash._ROBOT_NAME_PATTERNS)
    robot = " OR ".join(["TRIM(rs.name) LIKE %s"] * len(pats))
    sql = (
        "SELECT r.id, r.product, r.variant, r.lang, MAX(u.country_code), MAX(u.mobile), MAX(u.email), "
        "MIN(s.name), "
        "(SELECT c.amount_paise FROM payments c WHERE c.report_id=r.id AND c.status='created' "
        " ORDER BY c.created_at DESC, c.id DESC LIMIT 1), MAX(p.created_at) "
        "FROM payments p JOIN reports r ON r.id=p.report_id JOIN users u ON u.id=r.user_id "
        "LEFT JOIN report_subjects s ON s.report_id=r.id AND s.role='self' "
        "WHERE p.status='created' AND p.created_at >= %s AND p.created_at < %s "
        "AND r.status<>'paid' AND u.status='active' AND u.mobile<>'' AND " + scope + " "
        "AND NOT EXISTS (SELECT 1 FROM payments n WHERE n.user_id=u.id AND n.created_at >= %s) "
        "AND NOT EXISTS (SELECT 1 FROM payments x JOIN users ux ON ux.id=x.user_id "
        "                WHERE x.status IN ('captured','refunded') AND RIGHT(ux.mobile,10)=RIGHT(u.mobile,10)) "
        "AND NOT EXISTS (SELECT 1 FROM message_log m WHERE m.template=%s "
        "                AND BINARY m.phone10 = BINARY RIGHT(u.mobile,10)) "   # bytes: immune to a collation mismatch (error 1267)
        "AND NOT EXISTS (SELECT 1 FROM report_subjects rs WHERE rs.report_id=r.id AND rs.role='self' "
        "                AND (LOWER(TRIM(rs.name)) IN ('test','robot','smoke') OR " + robot + ")) "
        "GROUP BY r.id ORDER BY MAX(p.created_at), r.id")
    with conn.cursor() as cur:
        cur.execute(sql, (start, end, *sparams, end, TEMPLATE, *pats))
        rows = cur.fetchall()
    out = {}
    for r in rows:                       # one message per PERSON: keep their latest report
        d = {"report_id": r[0], "product": r[1], "variant": r[2], "lang": r[3],
             "phone": f"{r[4] or ''}{r[5] or ''}", "email": r[6],
             "first_name": ((r[7] or "").split() or [None])[0],
             "amount_paise": r[8], "created_at": r[9]}
        k = _tail(d["phone"])
        if k not in out or d["created_at"] >= out[k]["created_at"]:
            out[k] = d
    res = sorted(out.values(), key=lambda d: (d["created_at"], d["report_id"]))
    capped = len(res) > int(limit)
    res = res[:int(limit)]
    for d in res:
        d["_capped"] = capped
    return res


# ---- claim / record (table: db/message_log.sql) ---------------------------
def _key(phone):
    return f"{TEMPLATE}:{_tail(phone)}"


def claim(conn, report_id, phone) -> bool:
    """INSERT the message_log row first, keyed '<template>:<phone10>' (once per PERSON, and the last 10
    digits are recorded at claim time so a later owner change cannot hide or repeat them); True only for
    the caller that inserted it (the primary key blocks everyone else). A number with no digits cannot
    be identified, so it is never claimed. Caller commits. ponytail: a claimed row whose send crashed
    stays 'claimed' and is never retried (no double-send > no miss)."""
    if not _tail(phone):
        return False
    with conn.cursor() as cur:
        cur.execute("INSERT IGNORE INTO message_log(dedupe_key, template, phone10, report_id) "
                    "VALUES(%s,%s,%s,%s)", (_key(phone), TEMPLATE, _tail(phone), report_id))
        return cur.rowcount == 1


def mark(conn, phone, status, note=None):
    """Set the outcome of THIS person's row (same key the claim used): status in
    ('sent','skipped','failed'). Keyed by the lock, not the report, so a report that changed
    owner can never overwrite someone else's row. Caller commits."""
    with conn.cursor() as cur:
        cur.execute("UPDATE message_log SET status=%s, note=%s WHERE dedupe_key=%s",
                    (status, (note or "")[:200] or None, _key(phone)))


def _paid_now(conn, report_id, phone) -> bool:
    """Fresh check just before a send: report paid, or this person has a captured/refunded payment."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT EXISTS(SELECT 1 FROM reports WHERE id=%s AND status='paid') "
            "OR EXISTS(SELECT 1 FROM payments x JOIN users ux ON ux.id=x.user_id "
            "          WHERE x.status IN ('captured','refunded') AND RIGHT(ux.mobile,10)=%s)",
            (report_id, _tail(phone)))
        return bool(cur.fetchone()[0])


# ---- one window, end to end ------------------------------------------------
def run_once(conn, send, base_url, *, template, now=None, team_phones=(), team_emails=(),
             limit=500) -> dict:
    """Handle ONE window: for each abandoned person, claim their report (the primary key stops a
    double send), send the approved template, record the outcome. Commits. Never raises for a single
    bad send. send(phone, template, [first_name, link], rid=) -> bool (False = quiet skip).
    Team/test numbers, team emails and funnels with no page are skipped WITHOUT claiming.
    n["capped"] is True when the finder hit `limit` (more people may exist than were handled).
    ponytail: the limit is per window and a window is never revisited; 500 per 15 min is far above
    real volume (~7 abandoned checkouts a day), so this only flags, it does not loop."""
    start, end = window(now)
    n = {"found": 0, "sent": 0, "skipped": 0, "failed": 0, "capped": False}
    team_emails = {_dash.norm_email(e) for e in team_emails}
    for c in find_abandoned(conn, start, end, limit):
        n["found"] += 1
        n["capped"] = n["capped"] or c.get("_capped", False)
        link = build_link(base_url, c["product"], c["variant"], c["lang"], c["report_id"])
        if (not link or is_team_or_test_number(c["phone"], team_phones)
                or (c.get("email") and _dash.norm_email(c["email"]) in team_emails)):
            n["skipped"] += 1
            continue
        if not claim(conn, c["report_id"], c["phone"]):
            continue                              # someone else (or an earlier run) has it
        conn.commit()                             # the claim must be durable BEFORE we send
        if _paid_now(conn, c["report_id"], c["phone"]):   # paid while we were sending the batch
            mark(conn, c["phone"], "skipped", "paid")
            conn.commit()
            n["skipped"] += 1
            continue
        try:
            ok = send(c["phone"], template, [c["first_name"] or "ji", link], rid=c["report_id"])
            mark(conn, c["phone"], "sent" if ok else "skipped", None if ok else "sender declined")
            n["sent" if ok else "skipped"] += 1
        except Exception as e:
            mark(conn, c["phone"], "failed", repr(e))
            n["failed"] += 1
        conn.commit()
    return n
