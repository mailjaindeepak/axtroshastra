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
MAX_AGE = timedelta(hours=24)        # how far back the pre-send re-check looks for a checkout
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
    ("blueprint", "/en/life-blueprint-v2"): "/en/life-blueprint-v2",   # no preview: the link opens the order summary
    ("blueprint", "/hi/life-blueprint-v2"): "/hi/life-blueprint-v2",
    ("blueprint", "/en/jeevan"): "/en/life-blueprint",
    ("blueprint", "/jeevan"): "/en/life-blueprint",
    ("blueprint", "/hi/life-blueprint"): "/hi/life-blueprint",
    ("blueprint", "/hi/jeevan"): "/hi/life-blueprint",
    ("milan", "/en/compatibility"): "/en/compatibility",
    ("milan", "/milan"): "/en/compatibility",
    ("milan", "/match"): "/en/compatibility",
    ("milan", "/hi/compatibility"): "/hi/compatibility",
    ("career_intelligence", "/en/career-intelligence"): "/en/career-intelligence",
    ("career_intelligence", "/hi/career-intelligence"): "/hi/career-intelligence",
    ("career_intelligence", "/en/career-intelligence-v3"): "/en/career-intelligence-v3",
    ("career_intelligence", "/hi/career-intelligence-v3"): "/hi/career-intelligence-v3",
    ("career_intelligence", "/en/career-intelligence-v4"): "/en/career-intelligence-v4",
    ("career_intelligence", "/hi/career-intelligence-v4"): "/hi/career-intelligence-v4",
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
    """[start, end) of events to handle at `now`: only the newest 15-minute slot (10:00 -> 9:30 to 9:45).
    Older events are never messaged: someone held by quiet hours, a restart or the cap is skipped, not
    messaged late (owner's decision, 2026-12-19, after the first live run messaged a day's backlog)."""
    end = window_end(now)
    return end - timedelta(minutes=INTERVAL_MIN), end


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


def _in(values):
    """'%s,%s,...' for an IN list (never empty: callers return early on no values)."""
    return ",".join(["%s"] * len(values))


def _query(conn, sql, params):
    with conn.cursor() as cur:
        cur.execute(sql, list(params))
        return cur.fetchall()


def _may_have_got(status, attempts):
    """Python twin of _MAY_HAVE_GOT: the message reached, or may have reached, the person."""
    return status in ("sent", "claimed") or (status == "failed" and (attempts or 0) >= MAX_ATTEMPTS)


def find(conn, flow, start, end, now, limit=MAX_PER_RUN):
    """One dict per PERSON (their latest report) whose checkout/lead happened in [start, end) and who may
    be messaged at `now`. Never bought anything, not messaged before in this flow (except a retryable
    failure), no message from the other flow in the last FLOW_GAP, submitted under a consent text in
    CONSENT_VERSIONS, active user with a phone, in-scope funnel, not a robot/test name.
    Checkout: has a 'created' payment in the window; newer payment activity on ANY report means still checking out.
    Lead: an unpaid report with no checkout by this person in the last MAX_AGE; a newer report postpones it.
    The phone is the REPORT OWNER's (typed in the form or popup), never Razorpay's contact.
    The cap applies to PEOPLE after the dedupe; each dict carries _capped=True when people were cut.
    Not filtered here: team numbers/emails and unmapped links (run_once).

    Speed: "this person" means the same last 10 digits, which no index can serve. So the candidates in the
    window are read first (a small set), and every per-person check then runs ONCE for all their numbers
    together; the rules are applied here. (One query with a correlated check per candidate timed out on
    production: each check read whole tables, once per candidate.)"""
    scope, sparams = _scope_sql()
    other = LEAD if flow == CHECKOUT else CHECKOUT
    base = ("AND r.status<>'paid' AND u.status='active' AND u.mobile<>'' AND " + scope + " "
            "AND JSON_UNQUOTE(JSON_EXTRACT(r.report_data,'$.meta.consent_v')) IN (" + _in(CONSENT_VERSIONS) + ") ")
    cols = "r.id, r.product, r.variant, u.country_code, u.mobile, u.email, RIGHT(u.mobile,10), "
    if flow == CHECKOUT:   # one row per 'created' payment that may count (the widest age it can have)
        rows = _query(conn, "SELECT " + cols + "p.created_at FROM payments p JOIN reports r ON r.id=p.report_id "
                      "JOIN users u ON u.id=r.user_id WHERE p.status='created' AND p.created_at < %s "
                      "AND p.created_at >= %s " + base, [end, start, *sparams, *CONSENT_VERSIONS])
    else:
        rows = _query(conn, "SELECT " + cols + "r.created_at FROM reports r JOIN users u ON u.id=r.user_id "
                      "WHERE r.created_at >= %s AND r.created_at < %s " + base,
                      [start, end, *sparams, *CONSENT_VERSIONS])
    if not rows:
        return []
    phones = sorted({r[6] for r in rows})
    rids = sorted({r[0] for r in rows})
    ph, ri = _in(phones), _in(rids)

    # ever bought: as the account owner, by the number typed into Razorpay, or owning a paid report
    bought = {r[0] for r in _query(conn,
        "SELECT RIGHT(u.mobile,10) FROM payments x JOIN users u ON u.id=x.user_id "
        "WHERE x.status IN ('captured','refunded') AND RIGHT(u.mobile,10) IN (" + ph + ") "
        "UNION SELECT RIGHT(x.payment_contact,10) FROM payments x "
        "WHERE x.status IN ('captured','refunded') AND RIGHT(x.payment_contact,10) IN (" + ph + ") "
        "UNION SELECT RIGHT(u.mobile,10) FROM reports x JOIN users u ON u.id=x.user_id "
        "WHERE x.status='paid' AND RIGHT(u.mobile,10) IN (" + ph + ")", [*phones, *phones, *phones])}
    # this person's latest payment activity of any kind, on any report
    last_pay = dict(_query(conn,
        "SELECT RIGHT(u.mobile,10), MAX(x.created_at) FROM payments x JOIN users u ON u.id=x.user_id "
        "WHERE RIGHT(u.mobile,10) IN (" + ph + ") GROUP BY RIGHT(u.mobile,10)", phones))
    logs = {}
    for p10, tpl, status, attempts, updated in _query(conn,
            "SELECT phone10, template, status, attempts, updated_at FROM message_log "
            "WHERE template IN (%s,%s) AND phone10 IN (" + ph + ")", [CHECKOUT, LEAD, *phones]):
        logs.setdefault(p10, []).append((tpl, status, attempts, updated))
    names, robots = {}, set()
    pats = list(_dash._ROBOT_NAME_PATTERNS)
    for rid, name, is_robot in _query(conn,
            "SELECT report_id, MIN(name), MAX(CASE WHEN LOWER(TRIM(name)) IN ('test','robot','smoke') "
            + "".join(" OR TRIM(name) LIKE %s" for _ in pats) + " THEN 1 ELSE 0 END) "
            "FROM report_subjects WHERE role='self' AND report_id IN (" + ri + ") GROUP BY report_id",
            [*pats, *rids]):
        names[rid] = name
        if is_robot:
            robots.add(rid)
    if flow == LEAD:
        paid_on = {r[0] for r in _query(conn, "SELECT DISTINCT report_id FROM payments WHERE report_id IN (" + ri + ")", rids)}
        newer_report = {r[0] for r in _query(conn,
            "SELECT DISTINCT RIGHT(u.mobile,10) FROM reports x JOIN users u ON u.id=x.user_id "
            "WHERE x.created_at >= %s AND RIGHT(u.mobile,10) IN (" + ph + ")", [end, *phones])}

    def blocked_by_log(p10):
        for tpl, status, attempts, updated in logs.get(p10, ()):
            if tpl == flow and not (status == "failed" and attempts < MAX_ATTEMPTS and updated <= now - RETRY_AFTER):
                return True                      # already messaged in this flow (a retryable failure is not)
            if tpl == other and updated > now - FLOW_GAP and _may_have_got(status, attempts):
                return True                      # the other flow's message is too recent
        return False

    best = {}                                    # report id -> the row with its latest qualifying time
    for r in rows:
        rid, p10, at = r[0], r[6], r[7]
        if p10 in bought or rid in robots or blocked_by_log(p10):
            continue
        lp = last_pay.get(p10)
        if flow == CHECKOUT:
            if lp is not None and lp >= end:     # newer payment activity: still checking out
                continue
        else:
            if (lp is not None and lp >= now - MAX_AGE) or rid in paid_on or p10 in newer_report:
                continue
        if rid not in best or at > best[rid][7]:
            best[rid] = r
    out = {}
    for r in best.values():                      # one message per PERSON: keep their latest report
        d = {"report_id": r[0], "product": r[1], "variant": r[2],
             "phone": f"{r[3] or ''}{r[4] or ''}", "email": r[5],
             "first_name": ((names.get(r[0]) or "").split() or [None])[0], "created_at": r[7]}
        k = _tail(d["phone"])
        if k not in out or (d["created_at"], d["report_id"]) >= (out[k]["created_at"], out[k]["report_id"]):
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
