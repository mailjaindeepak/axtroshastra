"""Build the Numerology SAMPLE report that the landing page's "View a sample report" button shows.

    python tools/make_numerology_sample.py          (India: static/numerology-sample.json + .pdf)
    python tools/make_numerology_sample.py --us     (US page: static/numerology-sample-us.json + .pdf, US wording)

Writes static/numerology-sample.json (the report cards, drawn inside the landing page like the preview) and static/numerology-sample.pdf
(the download). Run it again, and commit the two files, when the report content or design changes or when the sample's years go stale.

The sample is the REAL production render (the same approved text and layout a customer gets) for a made-up person and date of birth. It is
labelled as a sample in the document title and on the landing page. It is built ahead of time and served as plain files because sample mode of the
renderer refuses to run while live payment keys are configured, and a production server has them. Needs Chrome for the PDF (set CHROME_BIN)."""
import datetime
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "db"))

NAME = "Sample Reader"                      # clearly made up
DOB = (14, 3, 1991)                         # day, month, year: Mulank 5, Bhagyank 1 (neither is a 4 or 7 edge case)
PREPARED = datetime.date(2026, 11, 13)      # pinned, so the personal years in the sample are stable
TITLE_OLD = "<title>Your Mulank Numerology Report</title>"
TITLE_NEW = "<title>Sample Mulank Numerology Report (made-up person)</title>"


BP_TITLE_OLD = "<title>Numerology Blueprint</title>"
BP_TITLE_NEW = "<title>Sample Numerology Blueprint (made-up person)</title>"


def build_us() -> tuple[dict, bytes | None, str]:
    """The US sample: the 21-page Numerology Blueprint that /api/mulank buyers get today (product numerology_blueprint,
    blueprint_report), not the older two-number report the India sample shows. Built with the report's own standard text
    (no LLM narrative, which needs a model key and varies per buyer), then the US pass a US buyer's report goes through."""
    import blueprint_report
    import numerology_us
    import numerology_viewer
    import pdfgen
    res = blueprint_report.build_report(DOB[0], DOB[1], DOB[2], NAME, today=PREPARED)
    html = res["html"]
    if BP_TITLE_OLD not in html:
        raise SystemExit(f"expected text not found in the report, so it cannot be labelled as a sample: {BP_TITLE_OLD}")
    if res["pages"] != 21:
        raise SystemExit(f"the blueprint sample must have 21 pages, got {res['pages']}")
    html = numerology_us.localize(html.replace(BP_TITLE_OLD, BP_TITLE_NEW))
    frag = numerology_viewer.render_fragment(html)
    return frag, pdfgen.generate(html), html


def build(us: bool = False) -> tuple[dict, bytes | None, str]:
    import mulank_qc
    import numerology_report
    import numerology_viewer
    import pdfgen
    res = numerology_report.build_report(DOB[0], DOB[1], DOB[2], NAME, today=PREPARED, mode="production")
    html = res["html"]
    issues = mulank_qc.lint_report_html(html, slots=True)       # the release-gate lint, BEFORE the sample label (which the lint rightly treats as a marker)
    if issues:
        raise SystemExit("the report fails the release lint, so no sample was written: " + "; ".join(i[1] for i in issues))
    for old in (TITLE_OLD,):
        if old not in html:
            raise SystemExit(f"expected text not found in the report, so it cannot be labelled as a sample: {old}")
    html = html.replace(TITLE_OLD, TITLE_NEW)
    if res["n_cards"] != 15 or "rp-foot" in html.replace(".rp-foot", ""):
        raise SystemExit("the sample must have 15 cards and no per-card footer line")
    frag = numerology_viewer.render_fragment(html)
    return frag, pdfgen.generate(html), html


def main() -> int:
    us = "--us" in sys.argv[1:]
    stem = "numerology-sample-us" if us else "numerology-sample"
    frag, pdf, _html = build_us() if us else build()
    out = os.path.join(ROOT, "static")
    with open(os.path.join(out, stem + ".json"), "w", encoding="utf-8") as f:
        json.dump(frag, f, ensure_ascii=False, separators=(",", ":"))
    print(f"wrote static/{stem}.json", len(json.dumps(frag)), "bytes")
    if pdf and pdf[:4] == b"%PDF":
        with open(os.path.join(out, stem + ".pdf"), "wb") as f:
            f.write(pdf)
        print(f"wrote static/{stem}.pdf", len(pdf), "bytes")
    else:
        print("PDF NOT written: Chrome was not found or failed (set CHROME_BIN)")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
