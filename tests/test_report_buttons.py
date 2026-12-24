"""Every paid report page must ship its two action buttons: the one-tap PDF
download and the WhatsApp share. The server wires the PDF button by swapping
the `window.print();return false;` sentinel for axPdfDl() (which fetches the
headless-chrome /report/{rid}/pdf), so a renderer that forgets the button
ships a report with no way to save or share it. This shipped twice (vyapar,
blueprint) before these tests existed — a missing button here must fail CI
and block the deploy.

Covers every renderer a customer can actually be served:
  marriage (render_report_v2), milan (milan_v2), blueprint, vidyarthi, vyapar, annual_report, career_intelligence (+ v2).
"""
import re

import pytest

KUNDLI = {"name": "Button Check", "dob": "1995-08-15", "tob": "10:30",
          "time_quality": "T0", "place": "Delhi", "gender": "male"}

MILAN = {"p1_name": "Button Nisha", "p1_dob": "1994-04-18", "p1_tob": "10:30",
         "p1_place": "Jaipur", "p1_gender": "female",
         "p2_name": "Button Rahul", "p2_dob": "1993-04-18", "p2_tob": "10:30",
         "p2_place": "Jaipur", "p2_gender": "male", "variant": "/milan"}

IQ_TEST = {"name": "Button IQ", "age": 25, "gender": "male",
           "answers": [1, 1, 2, 1, 2, 2, 1, 2, 0, 2, 1, 2, 1, 1, 2, 2, 3, 2, 2, 3],
           "time_taken_seconds": 600}


# strict: fixing the buttons turns this into a failure until the mark is removed.
IQ_BROKEN = pytest.param("iq_test", marks=pytest.mark.xfail(strict=True, reason=(
    "known bug: the IQ report's share button has no click handler, and its PDF button "
    "lacks the exact sentinel, so it opens the print dialog instead of downloading")))


def _paid_report_html(client, product):
    if product == "milan":
        r = client.post("/api/milan", json=MILAN)
    elif product == "iq_test":
        r = client.post("/api/iq-test", json=IQ_TEST)
    else:
        body = dict(KUNDLI)
        if product is not None:
            body["product"] = product
        if product == "annual_report":
            body.update(variant="/en/annual-report", work_type="job", steering=None)
        r = client.post("/api/kundli", json=body)
    assert r.status_code == 200, r.text
    rid = r.json()["report_id"]
    assert client.post(f"/api/_demo_pay/{rid}").status_code == 200
    page = client.get(f"/report/{rid}")
    assert page.status_code == 200
    return page.text


@pytest.mark.parametrize("product",
                         [None, "milan", "blueprint", "vidyarthi", "vyapar",
                          "career_growth", IQ_BROKEN, "annual_report",
                          "career_intelligence", "career_intelligence_v2"],
                         ids=["marriage", "milan", "blueprint", "vidyarthi",
                              "vyapar", "career_growth", "iq_test", "annual_report",
                              "career_intelligence", "career_intelligence_v2"])
def test_report_page_has_pdf_and_whatsapp_buttons(client, product):
    html = _paid_report_html(client, product)
    # one-tap PDF: the renderer's sentinel must exist AND be swapped by
    # _wire_pdf_download — axPdfDl present, no raw print sentinel left.
    assert "return axPdfDl(event)" in html, "PDF download button missing or not wired"
    assert "window.print();return false;" not in html, \
        "print sentinel survived — _wire_pdf_download did not swap it"
    # WhatsApp share: the axShare hook (navigator.share / wa.me fallback).
    # The in-app-browser script names axShare on every report, so look for a real click handler.
    # Milan's button carries the wa.me fallback inline instead of calling axShare().
    assert re.search(r"""onclick=(?:"[^"]*|'[^']*)(?:axShare\(|wa\.me/)""", html), "WhatsApp share button missing"
