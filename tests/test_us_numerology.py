"""/us/numerology: $9.99 (struck $24.99) on the international Razorpay account, email required, WhatsApp optional.

Two parts. The first needs no database: the US form rules, the US pass over every rendered numerology page (no rupee
sign may survive), the page source, and the route switch. The second drives the real routes against the test MySQL:
create -> order -> webhook / verify / recovery -> paid -> email delivery, plus the refusals (wrong account, wrong
amount, India price on a US report). India numerology is checked to be unchanged.

Emails *@us-numerology.example and phones +1 415 555 03xx are unique across the suite (CLAUDE.md §12).
"""
import hashlib
import hmac
import json
import os
import re

import pytest
from fastapi.testclient import TestClient

import api
import markets
import mulank_form
import mulank_payment as mp
import numerology
import numerology_preview
import numerology_teaser
import numerology_us
import numerology_viewer

ROOT = os.path.join(os.path.dirname(__file__), "..")


def _src(name):
    return open(os.path.join(ROOT, "pages", name), encoding="utf-8-sig").read()


# ================================================================== no database
def test_price_and_formatting():
    assert numerology_us.price() == 999 and numerology_us.list_price() == 2499
    assert numerology_us.usd(4900) == "$49" and numerology_us.usd(999) == "$9.99" and numerology_us.usd(2499) == "$24.99" and numerology_us.usd(4990) == "$49.90"
    assert mp.price_of({"payload": {"meta": {"market": "us"}}}) == (999, "USD")
    assert mp.price_of({"payload": {"meta": {}}}) == (mp.MULANK_PRICE_PAISE, "INR")       # India unchanged


def _us_form(**kw):
    f = {"name": "Sarah Miller", "dob": "1991-04-17", "email": "Sarah@US-Numerology.example", "phone": "",
         "consent_terms": True}
    f.update(kw)
    return f


def test_us_form_needs_email_and_takes_any_country_whatsapp():
    f = numerology_us.validate(_us_form())
    assert f["email"] == "sarah@us-numerology.example" and f["phone"] is None and f["dob_iso"] == "1991-04-17"
    assert numerology_us.validate(_us_form(phone="+1 (415) 555-0301"))["phone"] == ("+1", "4155550301")
    assert numerology_us.validate(_us_form(phone="+44 07700 900301"))["phone"] == ("+44", "7700900301")
    assert numerology_us.validate(_us_form(phone="+65 8123 4567"))["phone"] == ("+65", "81234567")
    for bad, field in [({"email": ""}, "email"), ({"email": "not-an-email"}, "email"), ({"phone": "12345"}, "phone"),
                       ({"phone": "+6581234567"}, "phone"),     # no space: the country code cannot be told apart
                       ({"phone": "4155550301"}, "phone"), ({"consent_terms": False}, "consent_terms"),
                       ({"dob": "31/02/1990"}, "dob"), ({"name": ""}, "name")]:
        with pytest.raises(mulank_form.FormError) as e:
            numerology_us.validate(_us_form(**bad))
        assert e.value.field == field, bad
    assert "email" in numerology_us.FormError("email", "email_required").detail()["message"].lower()


def _no_rupee(text, where):
    assert "₹" not in text, f"rupee sign left on the US {where}"
    assert not re.search(r"\bRs\.?\s?\d", text), f"Rs price left on the US {where}"


def test_every_rendered_page_a_us_buyer_sees_is_in_dollars():
    d, m, y, name = 17, 4, 1991, "Sarah Miller"
    pv = numerology_preview.build_preview(d, m, y, name)
    assert "₹" in pv["html"]                                   # the India render really does carry rupee prices...
    us_doc = numerology_us.localize(pv["html"])
    _no_rupee(us_doc, "preview")                               # ...and the US pass removes every one
    assert "$9.99" in us_doc and "$24.99" in us_doc and "$15" in us_doc
    _no_rupee(numerology_us.localize(numerology_viewer.render_viewer(pv["html"], "rid_us_test", True)), "preview viewer")
    teaser = numerology_teaser.render(numerology.compute_numerology_blueprint(d, m, y, name), name, True)
    _no_rupee(json.dumps(numerology_us.localize(teaser), ensure_ascii=False), "teaser")
    import numerology_landing
    for part in (numerology_landing.hero_offer("sale", {}), numerology_landing.btn_note("sale"),
                 numerology_landing.price_block()):
        _no_rupee(numerology_us.localize(part), "landing")
    offer = numerology_us.offer()["offer"]
    assert offer["price"] == "$9.99" and offer["list_price"] == "$24.99" and "₹" not in offer["cta"]


def test_landing_links_go_to_the_us_page_but_report_links_stay():
    out = numerology_us.localize('<a href="/en/numerology">again</a> <a href="/en/numerology/report/abc">r</a>')
    assert 'href="/us/numerology"' in out and "/en/numerology/report/abc" in out


def test_us_page_source():
    s = _src("us-numerology.html")
    assert '<link rel="canonical" href="https://www.axtroshastra.com/en/numerology">' in s
    assert "hreflang" not in s and 'content="https://www.axtroshastra.com/us/numerology"' in s
    assert 'name="robots"' not in s                            # canonical only (owner), not noindex
    assert 'id="f-email"' in s and 'type="email"' in s
    assert 'id="f-phone"' not in s and 'id="f-cc"' not in s      # no WhatsApp field on the US form (owner, 2026-12-22)
    assert "variant:'/us/numerology'" in s and "SK='mk_rid_us'" in s
    assert "currency:'USD',value:9.99" in s and "value:9.99,currency:'USD'" in s
    for bad in ("₹", "INR", "+91'", "Indian mobile", "revsTrack", "average rating", "Loved across India"):
        assert bad not in s, bad


def test_intl_phone_parts_keeps_the_country_code_as_typed():
    assert markets.intl_phone_parts("") is None and markets.intl_phone_parts(None) is None
    assert markets.intl_phone_parts("+65 8123 4567") == ("+65", "81234567")
    assert markets.intl_phone_parts("+47 912 34 567") == ("+47", "91234567")
    assert markets.intl_phone_parts("+1 (415) 555-0123") == ("+1", "4155550123")
    assert markets.intl_phone_parts("+44 07700 900123") == ("+44", "7700900123")
    for bad in ("+6581234567", "6581234567", "+65 1234", "+1234 5678901", "+1 415555012399999"):
        with pytest.raises(ValueError):
            markets.intl_phone_parts(bad)


def test_us_pages_send_the_country_code_apart():
    assert "return '+' + c + ' ' + n;" in _src("us-life-blueprint.html")


def test_country_code_is_never_pre_filled():
    """Audit round 2: a pre-filled "1" turned an Indian mobile left at the default into a stranger's US number."""
    for page in ("us-life-blueprint.html",):
        box = re.search(r'<input id="f-cc"[^>]*>', _src(page)).group(0)
        assert 'value=""' in box and 'placeholder="1"' in box, page
    for bad in ("+091 9876543210", "+0 4155550123"):
        with pytest.raises(ValueError):
            markets.intl_phone_parts(bad)


def test_us_blueprint_email_says_pdf_attached_only_when_it_is(monkeypatch):
    import delivery
    sent = []
    monkeypatch.setattr(api, "_render_for", lambda product, payload: "<html></html>")
    monkeypatch.setattr(delivery, "send_email", lambda to, subj, body, pdf=None, **k: sent.append((body, pdf)) or True)
    us = {"product": "blueprint", "name": "Sam", "meta": {"market": "us"}}
    monkeypatch.setattr(delivery, "html_to_pdf", lambda html: None)
    api.email_report("a@us-numerology.example", "rid_e1", us)
    monkeypatch.setattr(delivery, "html_to_pdf", lambda html: b"%PDF-1.4")
    api.email_report("a@us-numerology.example", "rid_e2", us)
    assert "attached" not in sent[0][0] and "download the PDF" in sent[0][0] and sent[0][1] is None
    assert "The PDF is attached." in sent[1][0] and sent[1][1]


def test_us_places_never_look_identical_in_the_dropdown():
    """Audit round 3: two "Morehead, Kentucky" rows (Central vs Eastern time) looked the same; the buyer guessed."""
    import collections
    import gazetteer as g
    g._load_us()
    labels = collections.Counter(g._public_us(r)["label"] for r in g._US_CITIES)
    assert [l for l, n in labels.items() if n > 1] == []
    shown = collections.Counter((g._public_us(r)["name"], g._public_us(r)["region"]) for r in g._US_CITIES)
    assert [k for k, n in shown.items() if n > 1] == []                  # what the dropdown prints is unique too
    more = [x for x in g.suggest("Morehead, Kentucky", 5, market="us") if x["name"] == "Morehead"]
    assert len(more) == 2 and len({x["label"] for x in more}) == 2 and all("(near " in x["label"] for x in more)
    assert g.resolve(5784853) and g.resolve(5784853)["label"] == g.resolve(5784852)["label"]   # one town listed twice


def test_typed_place_must_be_unambiguous_on_us_pages(monkeypatch):
    c = TestClient(api.app)
    body = {"name": "Alex Morgan", "dob": "1992-06-14", "tob": "08:30", "time_quality": "T0", "gender": "female",
            "product": "blueprint", "variant": "/us/life-blueprint", "email": "alex@us-numerology.example"}
    r = c.post("/api/kundli", json={**body, "place": "Springfield"})
    assert r.status_code == 422 and "city_not_selected" in r.text      # a dozen Springfields: never a guess
    r = c.post("/api/kundli", json={**body, "place": "Morehead, Kentucky"})
    assert r.status_code == 422                                          # two of them: the full label is needed


def test_country_code_typed_twice_is_an_error():
    for bad in ("+1 1 415 555 0123", "+1 0155550123", "+91 919876543210", "+91 5876543210"):
        with pytest.raises(ValueError):
            markets.intl_phone_parts(bad)
    assert markets.intl_phone_parts("+7 7012345678") == ("+7", "7012345678")     # Kazakhstan: starts with its code
    assert markets.intl_phone_parts("+91 98765 43210") == ("+91", "9876543210")
    for page in ("us-life-blueprint.html",):          # /us/numerology has no phone field any more (owner, 2026-12-22)
        src = _src(page).replace(" ", "")
        assert "c==='1'&&!/^[2-9]\\d{9}$/" in src and "indexOf('+')" in src, page


def test_email_says_pdf_attached_only_when_it_is():
    assert "The PDF is attached" in numerology_us.email_text("Sarah", "https://x/r", has_pdf=True)[1]
    body = numerology_us.email_text("Sarah", "https://x/r", has_pdf=False)[1]
    assert "attached" not in body and "download the PDF" in body


def test_us_life_blueprint_consent_is_the_us_text_and_version(monkeypatch):
    """Audit 2026-12-22: the injected India checkbox promised WhatsApp reminders and recorded 2026-12-wa."""
    import winback
    us = api._inject_consent_checkbox(_src("us-life-blueprint.html"))
    assert "receive emails about this report" in us and 'b.consent_v="%s"' % api.CONSENT_V_US in us
    assert 'b.consent_v="2026-12-wa"' not in us and api.CONSENT_V_US not in winback.CONSENT_VERSIONS
    india = api._inject_consent_checkbox(_src("jeevan.html"))
    assert api._CONSENT_EN in india and api._CONSENT_JS in india          # India pages byte-for-byte as before


def test_us_whatsapp_uses_the_intl_template_even_without_a_usd_payment(monkeypatch):
    """Audit 2026-12-22 finding 2: a free pass or a failed payments read must not send the India template."""
    import whatsapp_sender
    sent = []
    monkeypatch.setattr(api, "PUBLIC_BASE_URL", "https://example.test")
    monkeypatch.setattr(api, "_paid_amount", lambda rid: (0, "INR"))
    monkeypatch.setattr(api, "get_report", lambda rid: {"payload": {"meta": {"market": "us"}}})
    monkeypatch.setattr(whatsapp_sender, "send_whatsapp", lambda to, **k: sent.append(k) or True)
    monkeypatch.setattr(api, "_mark_sent", lambda *a, **k: None)          # the delivery log is a DB write
    monkeypatch.delenv("AISENSY_CAMPAIGN_INTL", raising=False)
    assert api.send_whatsapp_report("+6581234567", "rid_x", "Sam", "blueprint") is False and sent == []
    monkeypatch.setenv("AISENSY_CAMPAIGN_INTL", "report_message_intl")
    assert api.send_whatsapp_report("+6581234567", "rid_x", "Sam", "blueprint") is True
    assert sent[0]["campaign"] == "report_message_intl" and sent[0]["params"][1] == "$0.00"


def test_win_back_reminders_never_reach_us_buyers():
    """winback.py sends India-template WhatsApp reminders (Hindi greeting, rupee price): US reports stay out of it."""
    import winback
    assert numerology_us.CONSENT_V not in winback.CONSENT_VERSIONS
    assert not any(v.startswith("/us/") for _, v in winback.LINKS)
    assert "consent_v:'%s'" % numerology_us.CONSENT_V in _src("us-numerology.html")


# ------------------------------------------------------------------ US wording (owner brief, 2026-12-22)
def test_us_names_match_what_numerology_py_calculates():
    """Birthday Number = birth day reduced; Life Path Number = day+month+year digit sums reduced, no master numbers;
    Name Number = Chaldean letters of the full name reduced. Relabelled, never recalculated."""
    r = numerology.compute_mulank(14, 3, 1991)
    assert r["mulank"]["number"] == 5                           # 14 -> 1 + 4
    assert r["bhagyank"]["number"] == 1                         # 1+4 + 3 + 1+9+9+1 = 28 -> 10 -> 1
    mp_ = numerology.compute_mulank(9, 1, 1990)["bhagyank"]     # 9 + 1 + 1+9+9+0 = 29 -> 11 -> 2: no master number
    assert mp_["working"] == [29, 11, 2] and mp_["number"] == 2      # (the US FAQ says 11 and 22 show as 2 and 4)
    assert numerology.compute_namank("Sarah Miller")["number"] == numerology.compute_namank("SARAH MILLER")["number"]
    names = dict(numerology_us.TERMS)
    assert names["Mulank"] == "Birthday Number" and names["Bhagyank"] == "Life Path Number" and names["Namank"] == "Name Number"


def test_the_us_preview_and_report_use_us_names_spelling_and_dates():
    """What a US buyer sees: the on-page preview (numerology_teaser), the preview PDF (numerology_preview) and the paid
    report (blueprint_report, product numerology_blueprint), each through numerology_us.localize."""
    import datetime
    import blueprint_report
    docs = {}
    for d, m, y, name in ((14, 3, 1991, "Sarah Miller"), (3, 7, 1990, "Kim"), (8, 1, 1980, "Theo Brown"), (13, 6, 1993, "Zoe Quinn")):
        docs[f"teaser {d}"] = json.dumps(numerology_teaser.render(numerology.compute_numerology_blueprint(d, m, y, name), name, True))
        docs[f"preview {d}"] = numerology_preview.build_preview(d, m, y, name)["html"]
        docs[f"report {d}"] = blueprint_report.build_report(d, m, y, name, today=datetime.date(2026, 11, 13))["html"]
    for label, doc in docs.items():
        assert "Mulank" in doc, label                           # the India render is unchanged...
        us = numerology_us.localize(doc)                        # ...and the US pass fixes it
        text = re.sub(r"<style.*?</style>|<script.*?</script>|<[^>]+>", " ", us, flags=re.S)
        for bad in ("Mulank", "Bhagyank", "Namank", "Kundli", "Jyotish", "personalised", "colour", "favour", "centre",
                    "organisation", "stabilise", "channelling", "Sceptre", "recognised", "date of birth",
                    "Name Number (Name Number)", "Number Numerology Report"):
            assert bad not in text, (label, bad)
        assert "Life Path Number" in text and "Birthday Number" in text, label
        assert not re.search(r"\b\d{1,2} (January|February|March|April|May|June|July|August|September|October|November|December)\b", text), label
        assert not re.search(r"\b\d{2}·\d{2}·\d{4}\b", text), label     # 14·03·1991 is day-first: shown as March 14, 1991
    assert "March 14, 1991" in numerology_us.localize(docs["teaser 14"])
    assert json.loads(numerology_us.localize(docs["teaser 14"]))   # still valid JSON


def test_us_landing_wording():
    s = _src("us-numerology.html")
    assert "<h1>Discover your <em>Life Path and Birthday Number</em></h1>" in s
    assert ("Explore your core numbers and Personal Year cycle in a personalized numerology preview, "
            "based on your name and birth date.") in s
    assert "Used to calculate your Name Number." in s
    assert "Your preview opens right here. We'll email your full report link if you buy." in s
    assert 'id="heroSampleBtn"' in s and "View a sample report" in s
    assert s.count("Get My Free Preview") == 5 and "Get my Numerology Report" not in s
    assert "Download My Full Report" in s                       # payment/download buttons keep their wording
    for bad in ("Mulank", "Bhagyank", "Namank", "WhatsApp number", "personalised", "date of birth", "marketing_optin:true"):
        assert bad not in s, bad
    assert numerology_us.btn_note("sale") == ("No credit card needed for the preview. The full report is optional: "
                                              "$9.99, one-time, no subscription.")
    assert "paid" not in numerology_us.btn_note("off")
    import numerology_landing
    assert numerology_landing.btn_note("sale") == "Free to view. Nothing is charged to see your preview."   # India unchanged


def test_us_page_shows_the_price_before_the_form_is_sent():
    s = _src("us-numerology.html")
    price = numerology_us.usd(numerology_us.price())
    assert f"<b>{price}</b> one-time payment. No subscription." in s          # what you get
    assert f"Full report <b>{price} one-time</b>" in s                       # under the form
    assert f"optional: {price}, paid once" in s                               # FAQ
    assert set(re.findall(r"\$\d+(?:\.\d\d)?", s)) == {price}                # no other price on the page
    teaser = numerology_teaser.render(numerology.compute_numerology_blueprint(14, 3, 1991, "Kim"), "Kim", True)
    assert "Secure one-time payment. No subscription." in numerology_us.localize(teaser)["html"]


def test_us_page_shows_real_sample_pages_and_an_honest_count():
    s = _src("us-numerology.html")
    shots = set(re.findall(r'src="/static/(numerology-us-page-[a-z-]+\.jpg)"', s))
    assert len(shots) == 3
    for f in shots:
        assert open(os.path.join(ROOT, "static", f), "rb").read(2) == b"\xff\xd8", f
    assert "1,000+</div>" not in s and "Trusted by readers" not in s
    assert "25,000+" in s and "free previews included" in s
    assert "We publish it only if you say we may." in s


def test_us_preview_pdf_says_belief_system_once():
    html = numerology_preview.build_preview(14, 3, 1991, "Sarah Miller")["html"]
    assert html.count("belief system") == 6                     # India unchanged
    us = numerology_us.localize(html)
    assert us.count("belief system") == 1 and us.index("belief system") > us.index("$9.99")


@pytest.mark.parametrize("today,year,starts", [((2026, 12, 24), 2027, True), ((2026, 10, 1), 2027, True),
                                               ((2026, 9, 30), 2026, False), ((2027, 1, 1), 2027, False)])
def test_preview_year_ahead_is_not_a_year_that_is_nearly_over(today, year, starts):
    import datetime
    E = numerology.compute_numerology_blueprint(14, 3, 1991, "Sarah Miller", today=datetime.date(*today))
    html = numerology_teaser.render(E, "Sarah Miller", True)["html"]
    assert f"Personal year {year}" in html and f"Personal year {year - 1}" not in html
    assert (f"starts 1 January {year}" in html) is starts
    assert (f"starts January 1, {year}" in numerology_us.localize(html)) is starts      # US date order
    number = E["personal_year"]["next" if starts else "current"]["number"]
    assert f'<span class="tz-yr-num">{number}</span>' in html


def test_us_birth_date_is_month_day_year_and_sent_as_iso():
    s = _src("us-numerology.html")
    assert s.index('id="f-mm"') < s.index('id="f-dd"') < s.index('id="f-yy"')
    for lbl in ('<label for="f-mm">Month</label>', '<label for="f-dd">Day</label>', '<label for="f-yy">Year</label>'):
        assert lbl in s
    assert "var dt=new Date(y,mo-1,d);" in s                    # built from numbers, never a parsed date string
    assert "return {iso:p(y,4)+'-'+p(mo,2)+'-'+p(d,2)};" in s
    assert numerology_us.validate(_us_form(dob="1990-07-03"))["dob_iso"] == "1990-07-03"
    assert numerology_us.validate(_us_form(dob="1990-03-07"))["dob_iso"] == "1990-03-07"
    assert numerology_us.validate(_us_form(dob="2000-02-29"))["dob_iso"] == "2000-02-29"
    for bad in ("2001-02-29", "1990-02-30", "1990-13-01"):
        with pytest.raises(mulank_form.FormError):
            numerology_us.validate(_us_form(dob=bad))


def test_us_consent_is_short_and_has_no_whatsapp_or_marketing_box():
    s = _src("us-numerology.html")
    box = re.search(r'<div class="ax-consent" id="g-consent">.*?</div>', s, re.S).group(0)
    assert box.count('type="checkbox"') == 1 and "WhatsApp" not in box and "reminder" not in box
    assert "Terms of Service" in box and "Privacy Policy" in box
    assert "Numerology is a belief system offered for reflection, not scientific prediction." in box
    assert "consent_v:'%s'" % numerology_us.CONSENT_V in s and numerology_us.CONSENT_V == "2026-12-us-mulank-2"
    import winback
    assert numerology_us.CONSENT_V not in winback.CONSENT_VERSIONS


def test_us_funnel_events_carry_no_personal_data():
    s = _src("us-numerology.html")
    calls = re.findall(r"axEv\('([a-z_]+)'(?:,(\{[^}]*\}))?\)", s)
    assert "function axEv(n,p)" in s and not re.search(r"function\s*\(\s*axEv\b|var axEv\b", s)   # never shadowed (a handler's `ev` once was)
    assert {c[0] for c in calls} == {"form_validation_error", "preview_submit_success", "preview_submit_error", "preview_rendered"}
    for name, payload in calls:
        assert not re.search(r"name|email|em\b|dob|phone|v\.", payload.replace("reason", "").replace("field:", "")), (name, payload)
    assert "gtag('event','form_start')" in s                    # the existing form-start event is kept


def test_us_sample_report_is_its_own_file_and_the_page_quotes_it():
    us = open(os.path.join(ROOT, "static", "numerology-sample-us.json"), encoding="utf-8").read()
    india = open(os.path.join(ROOT, "static", "numerology-sample.json"), encoding="utf-8").read()
    assert "Mulank" in india and "Mulank" not in us and "Bhagyank" not in us
    assert "Life Path Number" in us and "Birthday Number" in us and "Name Number" in us
    assert open(os.path.join(ROOT, "static", "numerology-sample-us.pdf"), "rb").read(4) == b"%PDF"
    s = _src("us-numerology.html")
    assert "/static/numerology-sample-us.pdf" in s and "/static/numerology-sample-us.json" in s
    for quote in re.findall(r'<p class="us-quote">([^<]+)</p>', s):  # the excerpt is real report text, not invented
        assert quote in us, quote


def test_us_page_is_dark_until_switched_on(monkeypatch):
    c = TestClient(api.app)
    monkeypatch.delenv("US_PAGES_ENABLED", raising=False)
    assert c.get("/us/numerology").status_code == 404
    monkeypatch.setenv("US_PAGES_ENABLED", "1")
    r = c.get("/us/numerology")
    assert r.status_code == 200
    _no_rupee(r.text, "landing page")
    assert "<!--MK_" not in r.text


def test_not_in_the_sitemap():
    assert "/us/numerology" not in TestClient(api.app).get("/sitemap.xml").text


# ================================================================== database (end to end)
INTL_WH, INTL_SECRET = "intl-wh-numerology", "intl-secret-numerology"


class _Orders:
    def __init__(self):
        self.created, self.paid = [], {}

    def create(self, p):
        self.created.append(p)
        return {"id": "order_" + p["receipt"], "amount": p["amount"], "currency": p["currency"]}

    def payments(self, oid):
        return {"items": self.paid.get(oid, [])}


class _Pay:
    def __init__(self):
        self.ents = {}

    def fetch(self, pid):
        return self.ents[pid]


class _Client:
    def __init__(self):
        self.order, self.payment = _Orders(), _Pay()


@pytest.fixture
def accts(monkeypatch):
    ic, nc = _Client(), _Client()
    monkeypatch.setattr(api, "RZP_INTL_KEY", "rzp_test_intl_num")
    monkeypatch.setattr(api, "RZP_INTL_SECRET", INTL_SECRET)
    monkeypatch.setattr(api, "RZP_INTL_WEBHOOK_SECRET", INTL_WH)
    monkeypatch.setattr(api, "rzp_intl_client", lambda: ic)
    monkeypatch.setattr(api, "rzp_client", lambda: nc)
    monkeypatch.setattr(api, "RZP_SECRET", "india-secret-numerology")
    return ic, nc


@pytest.fixture
def no_fulfil(monkeypatch):
    import mulank_routes
    done = []
    monkeypatch.setattr(mulank_routes, "FULFIL", lambda rid, bg: done.append(rid))
    return done


def _create_us(client, n, **kw):
    body = {"name": "Sarah Miller", "dob": "1991-04-17", "email": f"buyer{n}@us-numerology.example",
            "consent_terms": True, "variant": "/us/numerology", **kw}
    r = client.post("/api/mulank", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _rec(rid):
    import db_v2
    import reports_v2
    conn = db_v2.get_conn()
    try:
        return reports_v2.read_report(conn, rid)
    finally:
        conn.close()


def _pay_row(rid):
    import db_v2
    conn = db_v2.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT amount_paise, currency, status FROM payments WHERE report_id=%s "
                        "ORDER BY created_at DESC LIMIT 1", (rid,))
            return cur.fetchone()
    finally:
        conn.close()


def _hook(client, path, secret, ent):
    body = json.dumps({"event": "payment.captured", "payload": {"payment": {"entity": ent}}}).encode()
    sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return client.post(path, content=body, headers={"X-Razorpay-Signature": sig})


def _ent(rid, oid, pid, amount=999, currency="USD", status="captured"):
    return {"id": pid, "order_id": oid, "amount": amount, "currency": currency, "status": status,
            "method": "card", "email": "x@us-numerology.example", "notes": {"report_id": rid}}


def test_us_create_stores_market_email_and_an_email_only_account(client):
    d = _create_us(client, 1)
    assert d["offer"]["price"] == "$9.99" and d["offer"]["list_price"] == "$24.99"
    rec = _rec(d["report_id"])
    meta = rec["payload"]["meta"]
    assert meta["market"] == "us" and meta["variant"] == "/us/numerology" and meta["_email"] == "buyer1@us-numerology.example"
    assert rec["user_phone"] == ""                             # email-only account: no phone


def test_us_sample_is_served_and_downloads(client):
    j = client.get("/static/numerology-sample-us.json")
    assert j.status_code == 200 and set(j.json()) == {"css", "html"}
    p = client.get("/static/numerology-sample-us.pdf")
    assert p.status_code == 200 and p.headers["content-type"] == "application/pdf" and "attachment" in p.headers["content-disposition"]


def test_us_create_exactly_as_the_page_sends_it(client):
    """The US form has no WhatsApp field: it sends phone=null and the new consent version. No phone is made up."""
    d = _create_us(client, 14, phone=None, consent_v=numerology_us.CONSENT_V, marketing_optin=False, website="")
    rec = _rec(d["report_id"])
    assert rec["user_phone"] == "" and rec["payload"]["meta"]["consent_v"] == numerology_us.CONSENT_V


def test_us_create_with_whatsapp_keeps_the_number(client):
    d = _create_us(client, 2, phone="+1 4155550302")
    assert _rec(d["report_id"])["user_phone"] == "+14155550302"


def test_a_10_digit_foreign_number_is_never_stored_as_indian(client):
    """Audit 2026-12-22 finding 1: +65 8123 4567 used to become +91 6581234567 (a stranger's account and WhatsApp)."""
    d = _create_us(client, 12, phone="+65 8123 4567")
    assert _rec(d["report_id"])["user_phone"] == "+6581234567"
    import db_v2
    conn = db_v2.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT u.country_code, u.mobile FROM reports r JOIN users u ON u.id=r.user_id WHERE r.id=%s",
                        (d["report_id"],))
            assert cur.fetchone() == ("+65", "81234567")
    finally:
        conn.close()


def test_us_order_is_49_usd_on_the_international_account(client, accts):
    ic, nc = accts
    rid = _create_us(client, 3)["report_id"]
    o = client.post("/api/mulank/order", json={"report_id": rid})
    assert o.status_code == 200, o.text
    assert (o.json()["amount"], o.json()["currency"], o.json()["key_id"]) == (999, "USD", "rzp_test_intl_num")
    assert ic.order.created and not nc.order.created
    assert _pay_row(rid) == (999, "USD", "created")


def test_us_order_without_international_keys_is_503(client, monkeypatch):
    monkeypatch.setattr(api, "RZP_INTL_KEY", "")
    rid = _create_us(client, 4)["report_id"]
    assert client.post("/api/mulank/order", json={"report_id": rid}).status_code == 503


def test_intl_webhook_settles_a_us_numerology_payment(client, accts, no_fulfil):
    rid = _create_us(client, 5)["report_id"]
    oid = client.post("/api/mulank/order", json={"report_id": rid}).json()["razorpay_order_id"]
    assert _hook(client, "/api/mulank/webhook/intl", INTL_WH, _ent(rid, oid, "pay_num_us_5")).status_code == 200
    assert _rec(rid)["paid"] and _pay_row(rid) == (999, "USD", "captured") and no_fulfil == [rid]


@pytest.mark.parametrize("amount,currency", [(2999, "USD"), (4900, "USD"), (99900, "INR"), (999, "INR")])
def test_intl_webhook_refuses_anything_but_exactly_49_usd(client, accts, no_fulfil, amount, currency):
    rid = _create_us(client, f"6{amount}{currency}")["report_id"]
    oid = client.post("/api/mulank/order", json={"report_id": rid}).json()["razorpay_order_id"]
    _hook(client, "/api/mulank/webhook/intl", INTL_WH, _ent(rid, oid, f"pay_num_bad_{amount}{currency}", amount, currency))
    assert not _rec(rid)["paid"] and no_fulfil == []


def test_india_webhook_never_settles_a_us_order(client, accts, no_fulfil):
    rid = _create_us(client, 7)["report_id"]
    oid = client.post("/api/mulank/order", json={"report_id": rid}).json()["razorpay_order_id"]
    _hook(client, "/api/mulank/webhook", os.environ["RAZORPAY_WEBHOOK_SECRET"], _ent(rid, oid, "pay_num_wrong_7"))
    assert not _rec(rid)["paid"]


def test_verify_uses_the_international_secret_and_client(client, accts, no_fulfil):
    ic, _ = accts
    rid = _create_us(client, 8)["report_id"]
    oid = client.post("/api/mulank/order", json={"report_id": rid}).json()["razorpay_order_id"]
    ic.payment.ents["pay_num_v_8"] = _ent(rid, oid, "pay_num_v_8")

    def sig(secret):
        return hmac.new(secret.encode(), f"{oid}|pay_num_v_8".encode(), hashlib.sha256).hexdigest()
    body = {"razorpay_order_id": oid, "razorpay_payment_id": "pay_num_v_8"}
    assert client.post("/api/mulank/verify", json={**body, "razorpay_signature": sig("india-secret-numerology")}).status_code == 400
    r = client.post("/api/mulank/verify", json={**body, "razorpay_signature": sig(INTL_SECRET)})
    assert r.status_code == 200 and r.json()["ok"] and _rec(rid)["paid"]


def test_recovery_asks_each_account_only_about_its_own_orders(client, accts):
    import mulank_recovery
    ic, nc = accts
    rid = _create_us(client, 9)["report_id"]
    oid = client.post("/api/mulank/order", json={"report_id": rid}).json()["razorpay_order_id"]
    ic.order.paid[oid] = [_ent(rid, oid, "pay_num_rc_9")]
    asked = []
    nc.order.payments = lambda o: asked.append(o) or {"items": []}
    assert mulank_recovery.recover(nc, rid=rid)["recovered"] == 0 and asked == []     # India client never sees it
    assert mulank_recovery.recover(ic, rid=rid, currency="USD")["paid"] == [rid]
    assert _rec(rid)["paid"]


def test_paid_us_report_is_emailed_with_no_whatsapp(client, accts, monkeypatch):
    import delivery
    import mulank_fulfilment
    import pdfgen
    import whatsapp_sender
    sent, wa = [], []
    monkeypatch.setattr(api, "PUBLIC_BASE_URL", "https://example.test")
    monkeypatch.setattr(delivery, "email_configured", lambda: True)
    monkeypatch.setattr(delivery, "send_email", lambda to, subj, body, pdf=None, pdf_name="": sent.append((to, subj, body, pdf)) or True)
    monkeypatch.setattr(whatsapp_sender, "send_whatsapp", lambda *a, **k: wa.append(k) or True)
    monkeypatch.setattr(pdfgen, "get_cached", lambda rid: b"%PDF-1.4 test")
    monkeypatch.delenv("AISENSY_CAMPAIGN_INTL", raising=False)
    rid = _create_us(client, 10, phone="+1 4155550310")["report_id"]
    oid = client.post("/api/mulank/order", json={"report_id": rid}).json()["razorpay_order_id"]
    _hook(client, "/api/mulank/webhook/intl", INTL_WH, _ent(rid, oid, "pay_num_em_10"))
    mulank_fulfilment.run_fulfilment(rid)
    mulank_fulfilment.run_fulfilment(rid)                      # a second run sends nothing again
    assert len(sent) == 1
    to, subj, body, pdf = sent[0]
    assert to == "buyer10@us-numerology.example" and pdf and f"/en/numerology/report/{rid}" in body
    assert "Namaste" not in body and "ji" not in body.split()
    assert wa == []                                            # no international WhatsApp template set: none sent


def test_the_paid_us_pdf_uses_the_us_wording(client, accts, monkeypatch):
    """Review 2026-12-22: the paid PDF (download and email attachment) was built before the US pass."""
    import mulank_fulfilment
    import pdfgen
    made = []
    monkeypatch.setattr(pdfgen, "get_or_generate", lambda key, html: made.append(html) or b"%PDF-1.4 test")
    rid = _create_us(client, 15)["report_id"]
    oid = client.post("/api/mulank/order", json={"report_id": rid}).json()["razorpay_order_id"]
    _hook(client, "/api/mulank/webhook/intl", INTL_WH, _ent(rid, oid, "pay_num_pdf_15"))
    mulank_fulfilment.run_fulfilment(rid)
    assert made and all("Mulank" not in h and "Life Path Number" in h for h in made)


def test_a_failed_us_email_is_retried_by_the_usd_loop(client, accts, monkeypatch):
    """Audit round 3: a failed send was never retried; for an email-only buyer it is the only delivery."""
    import delivery
    import mulank_fulfilment
    import mulank_recovery
    import pdfgen
    import db_v2
    ok = {"v": False}
    sent = []
    monkeypatch.setattr(api, "PUBLIC_BASE_URL", "https://example.test")
    monkeypatch.setattr(delivery, "email_configured", lambda: True)
    monkeypatch.setattr(delivery, "send_email", lambda to, s, b, pdf=None, pdf_name="": sent.append(to) or ok["v"])
    monkeypatch.setattr(pdfgen, "get_cached", lambda rid: b"%PDF-1.4 test")
    rid = _create_us(client, 13)["report_id"]
    oid = client.post("/api/mulank/order", json={"report_id": rid}).json()["razorpay_order_id"]
    _hook(client, "/api/mulank/webhook/intl", INTL_WH, _ent(rid, oid, "pay_num_rt_13"))
    mulank_fulfilment.run_fulfilment(rid)                       # SMTP refuses again (the webhook's own run was the 1st)
    conn = db_v2.get_conn()
    try:
        assert rid in mulank_recovery.unsent_us_emails(conn, limit=500)
        assert mulank_fulfilment.get_state(_rec(rid)["payload"]).get("em_tries") == 2
    finally:
        conn.close()
    ok["v"] = True
    mulank_fulfilment.run_fulfilment(rid)                       # what the loop does
    conn = db_v2.get_conn()
    try:
        assert rid not in mulank_recovery.unsent_us_emails(conn, limit=500)
    finally:
        conn.close()
    assert sent.count("buyer13@us-numerology.example") == 3     # 2 refused + 1 delivered, then never again
    mulank_fulfilment.run_fulfilment(rid)
    assert sent.count("buyer13@us-numerology.example") == 3


def test_us_report_pages_show_dollars(client):
    rid = _create_us(client, 11)["report_id"]
    for url in (f"/en/numerology/preview/{rid}", f"/en/numerology/preview/{rid}?fragment=1", f"/api/mulank/state/{rid}"):
        t = client.get(url).text
        assert "₹" not in t and "\\u20b9" not in t, url
    assert "$9.99" in client.get(f"/en/numerology/preview/{rid}").text


def test_india_numerology_is_unchanged(client, accts):
    _, nc = accts
    r = client.post("/api/mulank", json={"name": "Priya Sharma", "dob": "29/07/1990", "country_code": "+91",
                                         "phone": "9876500399", "consent_terms": True})
    assert r.status_code == 200, r.text
    assert "₹" in r.json()["offer"]["price"]
    rid = r.json()["report_id"]
    assert markets.market_of(_rec(rid)) == "in"
    o = client.post("/api/mulank/order", json={"report_id": rid}).json()
    assert (o["amount"], o["currency"]) == (mp.MULANK_PRICE_PAISE, "INR") and nc.order.created
    assert "₹" in client.get(f"/en/numerology/preview/{rid}").text
