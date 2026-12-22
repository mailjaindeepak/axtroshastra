"""Mulank-specific payment recovery (the shared reconcile sweep skips Mulank on purpose).

For unpaid Mulank reports that have a Razorpay order, ask Razorpay for that order's payments and settle each
CAPTURED one through mulank_payment.settle: the same signature-free server verification as the dedicated routes
(payment id, matching order id, amount 99900, currency INR, captured, not refunded). Anything that does not
pass is logged and ignored, so a wrong-amount or foreign payment can never grant access.
"""
import logging
import os
import threading
import time

import db_v2
import markets
import mulank_payment as mp

logger = logging.getLogger("axtroshastra")
_locks = {"INR": threading.Lock(), "USD": threading.Lock()}     # one sweep at a time per Razorpay account
_started = set()


def _candidates(conn, limit: int, rid=None, currency: str = "INR"):
    """Unpaid Mulank orders made on ONE account (INR = India, USD = international): each client is only ever asked
    about orders it created."""
    sql = ("SELECT r.id, p.razorpay_order_id FROM reports r JOIN payments p ON p.report_id = r.id "
           "WHERE r.product=%s AND r.status <> 'paid' AND p.razorpay_order_id IS NOT NULL "
           "AND COALESCE(p.currency, 'INR')=%s ")
    args = [mp.PRODUCT, currency]
    if rid:
        sql += "AND r.id=%s "
        args.append(rid)
    sql += "ORDER BY r.created_at DESC LIMIT %s"
    args.append(limit)
    with conn.cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchall()


def recover(client, *, limit: int = 100, rid=None, currency: str = "INR") -> dict:
    """Settle captured payments for unpaid Mulank reports. Returns {"checked", "recovered", "paid": [rids to fulfil]}.
    `paid` lists reports THIS call flipped to paid (exactly one caller per report), ready for fulfilment.
    `client` belongs to the account of `currency` (INR: India, USD: international)."""
    out = {"checked": 0, "recovered": 0, "paid": []}
    lock = _locks[currency]
    if client is None or not lock.acquire(blocking=False):
        return out
    account = markets.account_for_currency(currency)
    conn = db_v2.get_conn()
    try:
        for r_id, order_id in _candidates(conn, limit, rid, currency):
            out["checked"] += 1
            try:
                items = (client.order.payments(order_id) or {}).get("items", [])
            except Exception as e:
                logger.error("[mulank] recovery fetch failed: %s", e.__class__.__name__)
                continue
            for ent in items:
                if ent.get("status") != "captured" or not ent.get("id"):
                    continue
                try:
                    res = mp.settle(conn, ent, order_id=order_id, payment_id=ent["id"], event_type="reconcile",
                                    account=account)
                except mp.MulankPaymentError as e:
                    conn.rollback()
                    logger.error("[mulank] recovery rejected a payment code=%s", e.code)
                    continue
                if res["status"] == "paid":
                    out["recovered"] += 1
                    if res["deliver"]:
                        out["paid"].append(res["report_id"])
                    break
        return out
    finally:
        conn.close()
        lock.release()


def unsent_us_emails(conn, limit: int = 20) -> list:
    """Paid, ready /us/numerology reports from the last 7 days whose delivery email has not gone out yet (a failed
    SMTP send), with tries left. For an email-only buyer that email is the only delivery (audit 2026-12-22, round 3)."""
    import mulank_fulfilment as mf
    with conn.cursor() as cur:
        cur.execute(
            "SELECT r.id FROM reports r WHERE r.product=%s AND r.status='paid' "
            "AND r.created_at > (NOW() - INTERVAL 7 DAY) "
            "AND JSON_UNQUOTE(JSON_EXTRACT(r.report_data,'$.meta.market'))='us' "
            "AND JSON_UNQUOTE(JSON_EXTRACT(r.report_data,'$.meta.fulfilment.status'))=%s "
            "AND JSON_EXTRACT(r.report_data,'$.meta.fulfilment.em') IS NULL "
            "AND COALESCE(CAST(JSON_EXTRACT(r.report_data,'$.meta.fulfilment.em_tries') AS UNSIGNED),0) < %s "
            "AND JSON_EXTRACT(r.report_data,%s) IS NULL "
            "ORDER BY r.created_at LIMIT %s",
            (mp.PRODUCT, mf.READY, mf.EMAIL_TRIES, "$.meta." + mp.DEMO_UNLOCK_KEY, int(limit)))
        return [row[0] for row in cur.fetchall()]


def start_loop(get_client, fulfil, currency: str = "INR") -> None:
    """Background sweep for one account (INR = India, USD = international); a no-op unless that account is
    configured. Started once per account from the app's startup."""
    if currency in _started or os.getenv("MULANK_RECOVERY", "1") != "1":
        return
    _started.add(currency)
    interval = max(int(os.getenv("MULANK_RECOVERY_INTERVAL_SEC", "300") or 300), 30)

    def loop():
        while True:
            try:
                client = get_client()
                res = recover(client, currency=currency) if client is not None else None
                for rid in (res or {}).get("paid", []):
                    fulfil(rid, None)
                if currency == "USD":
                    import delivery
                    if delivery.email_configured():          # retry US delivery emails that failed to send
                        conn = db_v2.get_conn()
                        try:
                            retry = unsent_us_emails(conn)
                        finally:
                            conn.close()
                        for rid in retry:
                            fulfil(rid, None)
            except Exception as e:
                logger.error("[mulank] recovery cycle error: %s", e.__class__.__name__)
            time.sleep(interval)
    threading.Thread(target=loop, name=f"mulank-recovery-{currency.lower()}", daemon=True).start()
