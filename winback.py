"""winback.py - who gets an abandoned-checkout or abandoned-lead WhatsApp message, and when.

Sends nothing itself: api.py runs run_once() on a daemon thread and passes the sender in.
Rules and owner decisions: docs/whatsapp-followups.md.

TIME: rows are stamped by MySQL (DEFAULT CURRENT_TIMESTAMP), so windows are measured against the
database's own NOW(), whatever its time zone is. Quiet hours use UTC_TIMESTAMP() + 5:30 (IST).
"""
import os
import re
import unicodedata
from datetime import datetime, time, timedelta
from pathlib import Path

from dashboard import store as _dash   # ONE definition of robot/test names + email normalising (CLAUDE.md section 13)

# ---- tunables --------------------------------------------------------------
INTERVAL_MIN = 15                    # the clock grid the job runs on
DELAY_MIN = 15                       # wait after the event: the 10:00 run covers 9:30 to 9:45
MAX_AGE = timedelta(hours=24)        # older events are never messaged
FLOW_GAP = timedelta(hours=24)       # between a lead message and a checkout message to one person
MAX_ATTEMPTS = 3                     # a clear rejection is retried, up to this many tries in total
RETRY_AFTER = timedelta(minutes=10)
QUIET_FROM, QUIET_TO = time(21, 0), time(9, 0)   # IST, no sends in between
MAX_PER_RUN = 100                    # people per flow per run; the rest wait for the next run
IST = timedelta(hours=5, minutes=30)

CHECKOUT, LEAD = "checkout_reminder", "lead_reminder"   # message_log.template
FLOWS = (CHECKOUT, LEAD)             # checkout always runs first

# Form consent texts that mention WhatsApp messages about the report (api.py, iq-test.html, mulank_routes.py).
# A report submitted under any other (older) text is never messaged.
CONSENT_VERSIONS = ("2026-12-wa", "2026-12-wa-mulank")

# (product, variant) -> funnel page path. variant is reports.variant, which the pages set to
# location.pathname. A path with {rid} is a page of its own; every other one gets ?rid=, which
# static/ax-restore.js turns back into the saved preview. Legacy paths 301 to these.
# THIS DICT IS ALSO THE IN-SCOPE SET: edit it to add/remove funnels.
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
    ("career_intelligence_v2", "/en/career-intelligence-v2"): "/en/career-intelligence-v2",
    ("vyapar", "/en/business-growth"): "/en/business-growth",
    ("vyapar", "/hi/business-growth"): "/hi/business-growth",
    ("marriage", "/en/marriage"): "/en/marriage",          # phone saved only at Pay, so checkout messages only
    ("marriage", "/hi/marriage"): "/hi/marriage",
    ("marriage", "/en/marriage-v2"): "/en/marriage-v2",
    ("marriage", "/hi/marriage-v2"): "/hi/marriage-v2",
    ("marriage", "/en/marriage-v3"): "/en/marriage-v3",
    ("marriage", "/hi/marriage-v3"): "/hi/marriage-v3",
    ("annual_report", "/en/annual-report"): "/en/annual-report",
    ("numerology_mulank", "/en/numerology"): "/en/numerology/preview/{rid}",
    ("iq_test", "/en/iq-test"): "/en/iq-test",
}
# products whose stored variant is not trusted (any variant works; they have one page)
DEFAULT_PATH = {"iq_test": "/en/iq-test"}

# {{2}} of both templates; the checkout template adds the word "report" itself
PRODUCT_NAMES = {
    "blueprint": "Life Blueprint", "milan": "Kundli Milan", "career_intelligence": "Career Intelligence",
    "career_intelligence_v2": "Career Intelligence", "vyapar": "Business Growth", "marriage": "Marriage Timing",
    "annual_report": "Annual", "numerology_mulank": "Numerology", "iq_test": "IQ Test",
}


# Compatibility has two people on the form and does not say whose number it is, so use no name
NO_NAME = {"milan"}


class SendError(Exception):
    """A message that was not accepted. retry: it surely did not go out, so it may be tried again.
    stop: the next person would fail too (account, campaign, AiSensy down), so the run ends here.
    free: plainly not about this person (credits, key, no connection), so it uses up none of their tries."""
    def __init__(self, detail, *, retry=False, stop=False, free=False):
        super().__init__(detail)
        self.detail, self.retry, self.stop, self.free = detail, retry, stop, free


def greeting(name):
    """{{1}}: the typed first name, or "there". The name is free text from a public form, so anything
    that is not a plain name (a link, digits, symbols) must never reach someone's WhatsApp."""
    n = ((name or "").split() or [""])[0].rstrip(".")
    ok = all(c.isalpha() or unicodedata.category(c)[0] == "M" or c in "'’-" for c in n)
    return n if n and ok and n[0].isalpha() and len(n) <= 25 else "there"


def build_path(product, variant, rid):
    """Path (with leading slash) that opens this person's saved preview, or None when the funnel is not covered."""
    path = LINKS.get((product, variant)) or DEFAULT_PATH.get(product)
    if not path:
        return None
    return path.format(rid=rid) if "{rid}" in path else f"{path}?rid={rid}"


# ---- time (pure) -----------------------------------------------------------
_EPOCH = datetime(1970, 1, 1)


def window_end(now):
    """Events before this moment are old enough: (now - delay) floored to the 15-minute grid.
    10:00 -> 9:45. Any rerun inside the same slot gives the same answer."""
    step = timedelta(minutes=INTERVAL_MIN)
    return _EPOCH + ((now - timedelta(minutes=DELAY_MIN) - _EPOCH) // step) * step


def window(now):
    """[start, end) of events to handle at `now`. The end moves on by 15 minutes each run, so a normal
    run only finds the newest 15-minute slot (everyone before it is already in message_log). The start
    reaches back MAX_AGE so people held by quiet hours, a restart or the cap are still picked up."""
    return now - MAX_AGE, window_end(now)


def is_quiet(utc_now) -> bool:
    t = (utc_now + IST).time()
    return t >= QUIET_FROM or t < QUIET_TO


# ---- team / test numbers ---------------------------------------------------
def _tail(phone):
    d = re.sub(r"\D", "", phone or "")
    return d[-10:]   # same normalisation as dashboard/store.py norm_phone (last 10 digits)


def mask(phone):
    return "******" + _tail(phone)[-4:]


def is_team_or_test_number(phone, team_phones=()):
    """True if this number must never be messaged. Blocklist = env WINBACK_BLOCKLIST
    (comma-separated) plus `team_phones` (dashboard store.team_sets(db)[0], the dash_team
    list). Compared on the last 10 digits."""
    blocked = {_tail(p) for p in (os.getenv("WINBACK_BLOCKLIST") or "").split(",")}
    blocked |= {_tail(p) for p in team_phones}
    blocked.discard("")
    return _tail(phone) in blocked


# ---- table -----------------------------------------------------------------
def ensure_table(conn):
    """Create message_log, or add the attempts column to a copy made from the older SQL file."""
    ddl = re.sub(r"--[^\n]*", "", (Path(__file__).parent / "db" / "message_log.sql").read_text(encoding="utf-8"))
    with conn.cursor() as cur:
        cur.execute(ddl)
        cur.execute("SHOW COLUMNS FROM message_log LIKE 'attempts'")
        if not cur.fetchone():
            cur.execute("ALTER TABLE message_log ADD COLUMN attempts INT NOT NULL DEFAULT 1 AFTER status")
    conn.commit()


# ---- finder ----------------------------------------------------------------
def _scope_sql():
    """(sql, params) limiting reports to LINKS products, and to LINKS variants where
    a product has any (iq_test's variant is not trusted, so it is any-variant)."""
    prods = {}
    for p, v in LINKS:
        prods.setdefault(p, []).append(v)
    parts, params = [], []
    for p, vs in prods.items():
        if p in DEFAULT_PATH:
            parts.append("r.product=%s"); params.append(p)
        else:
            parts.append("(r.product=%s AND r.variant IN (" + ",".join(["%s"] * len(vs)) + "))")
            params += [p, *vs]
    return "(" + " OR ".join(parts) + ")", params


# "this person" = same last 10 digits, so +91 / +1 or a 0-prefix cannot make one human two people
_BOUGHT = ("EXISTS (SELECT 1 FROM payments x JOIN users ux ON ux.id=x.user_id "
           "        WHERE x.status IN ('captured','refunded') AND RIGHT(ux.mobile,10)={p}) "
           # they may have bought under another number and typed this one only into Razorpay
           "OR EXISTS (SELECT 1 FROM payments xc "
           "        WHERE xc.status IN ('captured','refunded') AND RIGHT(xc.payment_contact,10)={p}) "
           "OR EXISTS (SELECT 1 FROM reports xr JOIN users xu ON xu.id=xr.user_id "
           "        WHERE xr.status='paid' AND RIGHT(xu.mobile,10)={p})")
# a log row {m} whose message reached, or may have reached, the person
_MAY_HAVE_GOT = "({m}.status IN ('sent','claimed') OR ({m}.status='failed' AND {m}.attempts >= " + str(MAX_ATTEMPTS) + "))"
_CHECKED_OUT = ("EXISTS (SELECT 1 FROM payments cp JOIN users cu ON cu.id=cp.user_id "
                "        WHERE RIGHT(cu.mobile,10)={p} AND cp.created_at >= %s) "
                "OR EXISTS (SELECT 1 FROM payments cq WHERE cq.report_id={r})")


def find(conn, flow, start, end, now, limit=MAX_PER_RUN):
    """One dict per PERSON (their latest report) whose checkout/lead happened in [start, end) and who may
    be messaged at `now`. Never bought anything, not messaged before in this flow (except a retryable
    failure), no message from the other flow in the last FLOW_GAP, submitted under a consent text in
    CONSENT_VERSIONS, active user with a phone, in-scope funnel, not a robot/test name.
    Checkout: has a 'created' payment (up to FLOW_GAP older when it had to wait after a lead message); newer payment activity on ANY report means still checking out.
    Lead: an unpaid report with no checkout by this person since `start`; a newer report postpones it.
    The phone is the REPORT OWNER's (typed in the form or popup), never Razorpay's contact.
    The cap applies to PEOPLE after the dedupe; each dict carries _capped=True when people were cut.
    Not filtered here: team numbers/emails and unmapped links (run_once)."""
    scope, sparams = _scope_sql()
    pats = list(_dash._ROBOT_NAME_PATTERNS)
    robot = " OR ".join(["TRIM(rs.name) LIKE %s"] * len(pats))
    other = LEAD if flow == CHECKOUT else CHECKOUT
    me = "RIGHT(u.mobile,10)"
    if flow == CHECKOUT:
        at = "p.created_at"
        src = "payments p JOIN reports r ON r.id=p.report_id JOIN users u ON u.id=r.user_id "
        # a checkout made after a lead message has to wait FLOW_GAP, so its 24 hours start when that wait ends
        event = ("p.status='created' AND p.created_at < %s AND (p.created_at >= %s OR (p.created_at >= %s "
                 "     AND EXISTS (SELECT 1 FROM message_log w WHERE BINARY w.phone10 = BINARY " + me +
                 "                 AND w.template=%s AND " + _MAY_HAVE_GOT.format(m="w") + " "
                 "                 AND w.updated_at <= p.created_at AND w.updated_at >= %s))) "
                 "AND NOT EXISTS (SELECT 1 FROM payments n JOIN users nu ON nu.id=n.user_id "
                 "                WHERE RIGHT(nu.mobile,10)=" + me + " AND n.created_at >= %s) ")
        eparams = [end, start, start - FLOW_GAP, LEAD, start - FLOW_GAP, end]
    else:
        at = "r.created_at"
        src = "reports r JOIN users u ON u.id=r.user_id "
        event = ("r.created_at >= %s AND r.created_at < %s "
                 "AND NOT (" + _CHECKED_OUT.format(p=me, r="r.id") + ") "
                 "AND NOT EXISTS (SELECT 1 FROM reports nr JOIN users nu ON nu.id=nr.user_id "
                 "                WHERE RIGHT(nu.mobile,10)=" + me + " AND nr.created_at >= %s) ")
        eparams = [start, end, start, end]
    sql = (
        "SELECT r.id, r.product, r.variant, MAX(u.country_code), MAX(u.mobile), MAX(u.email), "
        "MIN(s.name), MAX(" + at + ") FROM " + src +
        "LEFT JOIN report_subjects s ON s.report_id=r.id AND s.role='self' "
        "WHERE " + event +
        "AND r.status<>'paid' AND u.status='active' AND u.mobile<>'' AND " + scope + " "
        "AND JSON_UNQUOTE(JSON_EXTRACT(r.report_data,'$.meta.consent_v')) IN ("
        + ",".join(["%s"] * len(CONSENT_VERSIONS)) + ") "
        "AND NOT (" + _BOUGHT.format(p=me) + ") "
        # bytes: immune to a collation mismatch between the two tables (MySQL error 1267)
        "AND NOT EXISTS (SELECT 1 FROM message_log m WHERE BINARY m.phone10 = BINARY " + me + " AND ("
        "  (m.template=%s AND NOT (m.status='failed' AND m.attempts < %s AND m.updated_at <= %s)) "
        "  OR (m.template=%s AND m.updated_at > %s "
        "      AND " + _MAY_HAVE_GOT.format(m="m") + "))) "
        "AND NOT EXISTS (SELECT 1 FROM report_subjects rs WHERE rs.report_id=r.id AND rs.role='self' "
        "                AND (LOWER(TRIM(rs.name)) IN ('test','robot','smoke') OR " + robot + ")) "
        "GROUP BY r.id, r.product, r.variant ORDER BY MAX(" + at + "), r.id")
    params = [*eparams, *sparams, *CONSENT_VERSIONS,
              flow, MAX_ATTEMPTS, now - RETRY_AFTER, other, now - FLOW_GAP, *pats]
    with conn.cursor() as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()
    out = {}
    for r in rows:                       # one message per PERSON: keep their latest report
        d = {"report_id": r[0], "product": r[1], "variant": r[2],
             "phone": f"{r[3] or ''}{r[4] or ''}", "email": r[5],
             "first_name": ((r[6] or "").split() or [None])[0], "created_at": r[7]}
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
def _key(flow, phone):
    return f"{flow}:{_tail(phone)}"


def claim(conn, flow, report_id, phone, now) -> bool:
    """Take the one right to message this person in this flow; True only for the single caller that got it.
    First try: INSERT, where the primary key blocks everyone else. Retry: flip a retryable 'failed' row back
    to 'claimed' in one UPDATE. A number with no digits cannot be identified, so it is never claimed.
    Caller commits. A claimed row whose send crashed stays 'claimed' and is never resent."""
    if not _tail(phone):
        return False
    with conn.cursor() as cur:
        cur.execute("INSERT IGNORE INTO message_log(dedupe_key, template, phone10, report_id, created_at, updated_at) "
                    "VALUES(%s,%s,%s,%s,%s,%s)", (_key(flow, phone), flow, _tail(phone), report_id, now, now))
        if cur.rowcount == 1:
            return True
        cur.execute("UPDATE message_log SET status='claimed', attempts=attempts+1, report_id=%s, updated_at=%s "
                    "WHERE dedupe_key=%s AND status='failed' AND attempts < %s AND updated_at <= %s",
                    (report_id, now, _key(flow, phone), MAX_ATTEMPTS, now - RETRY_AFTER))
        return cur.rowcount == 1


def mark(conn, flow, phone, status, note, now, *, final=False, free=False):
    """Set the outcome of THIS person's row (same key the claim used). final=True: never try again.
    free=True: give this try back. Caller commits."""
    with conn.cursor() as cur:
        cur.execute("UPDATE message_log SET status=%s, note=%s, updated_at=%s, "
                    "attempts=CASE WHEN %s=1 THEN %s ELSE attempts-%s END WHERE dedupe_key=%s",
                    (status, (note or "")[:200] or None, now, 1 if final else 0, MAX_ATTEMPTS,
                     1 if free else 0, _key(flow, phone)))


def _reason_not_to_send(conn, flow, c, start):
    """Fresh check just before a send: 'paid', 'checkout started' or None."""
    p = _tail(c["phone"])
    with conn.cursor() as cur:
        cur.execute("SELECT EXISTS(SELECT 1 FROM reports WHERE id=%s AND status='paid') OR " + _BOUGHT.format(p="%s"),
                    (c["report_id"], p, p, p))
        if cur.fetchone()[0]:
            return "paid"
        if flow == LEAD:
            cur.execute("SELECT " + _CHECKED_OUT.format(p="%s", r="%s"), (p, start, c["report_id"]))
            if cur.fetchone()[0]:
                return "checkout started"
    return None


# ---- one run, end to end ---------------------------------------------------
def db_times(conn):
    """(the database's NOW(), UTC now)."""
    with conn.cursor() as cur:
        cur.execute("SELECT NOW(), UTC_TIMESTAMP()")
        return cur.fetchone()


def targets(conn, flow, now, *, team_phones=(), team_emails=(), limit=MAX_PER_RUN):
    """(people to message, number skipped as team/test/unmapped, capped). Reads only: this is the dry run."""
    team_emails = {_dash.norm_email(e) for e in team_emails}
    people, skipped, capped = [], 0, False
    for c in find(conn, flow, *window(now), now, limit=10**9):
        c["path"] = build_path(c["product"], c["variant"], c["report_id"])
        if (not c["path"] or is_team_or_test_number(c["phone"], team_phones)
                or (c.get("email") and _dash.norm_email(c["email"]) in team_emails)):
            skipped += 1
        elif len(people) < limit:
            people.append(c)
        else:
            capped = True
    return people, skipped, capped


def run_once(conn, flow, send, *, now=None, utc_now=None, team_phones=(), team_emails=(), limit=MAX_PER_RUN) -> dict:
    """One run of one flow. For each person: claim (commits first, so a crash can never lead to a second
    send), check again that they have not paid or started checkout, send, record the outcome.
    send(phone, [first_name, product_name], path_without_slash, rid=) returns a note, or raises SendError.
    Any other exception means "unknown, it may have gone out", so it is never retried."""
    if now is None:
        now, utc_now = db_times(conn)
    n = {"flow": flow, "found": 0, "sent": 0, "skipped": 0, "failed": 0, "capped": False, "quiet": False}
    if is_quiet(utc_now or now):
        return {**n, "quiet": True}
    people, n["skipped"], n["capped"] = targets(conn, flow, now, team_phones=team_phones,
                                               team_emails=team_emails, limit=limit)
    n["found"] = len(people)
    conn.commit()                                 # end the read snapshot: later checks must see fresh rows
    for c in people:
        phone = c["phone"]
        if not claim(conn, flow, c["report_id"], phone, now):
            conn.commit()
            continue                              # someone else (or an earlier run) has it
        conn.commit()                             # the claim must be durable BEFORE we send
        why = _reason_not_to_send(conn, flow, c, now - MAX_AGE)
        conn.commit()
        if why:
            mark(conn, flow, phone, "skipped", why, now, final=True)
            conn.commit()
            n["skipped"] += 1
            continue
        stop = False
        try:
            note = send(phone, [greeting(c["first_name"] if c["product"] not in NO_NAME else None), PRODUCT_NAMES[c["product"]]],
                        c["path"].lstrip("/"), rid=c["report_id"])
            mark(conn, flow, phone, "sent", note, now, final=True)
            n["sent"] += 1
        except SendError as e:
            mark(conn, flow, phone, "failed", e.detail, now, final=not e.retry, free=e.free)
            n["failed"] += 1
            stop = e.stop
        except Exception as e:
            mark(conn, flow, phone, "failed", "unknown outcome: " + e.__class__.__name__, now, final=True)
            n["failed"] += 1
            stop = True
        conn.commit()
        if stop:
            n["stopped"] = True
            break
    return n


def recent_problems(conn, limit=50):
    """Failed, or stuck in 'claimed' (the app stopped mid-send), newest first. For the admin page; masked."""
    with conn.cursor() as cur:
        cur.execute("SELECT template, phone10, status, attempts, note, updated_at FROM message_log "
                    "WHERE status IN ('failed','claimed') ORDER BY updated_at DESC LIMIT %s", (limit,))
        return [{"flow": r[0], "phone": mask(r[1]), "status": r[2], "attempts": r[3], "note": r[4],
                 "at": str(r[5])} for r in cur.fetchall()]


def totals(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT template, status, COUNT(*) FROM message_log GROUP BY template, status")
        return {f"{r[0]}:{r[1]}": r[2] for r in cur.fetchall()}
