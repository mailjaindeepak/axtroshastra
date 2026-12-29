"""The Marriage / Business Growth / Hindi Career Intelligence sample reports: every page image is shown, none is missing, and the PDFs carry no health vocabulary."""
import glob
import importlib.util
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("make_report_samples", os.path.join(ROOT, "tools", "make_report_samples.py"))
ms = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ms)

NAMES = ms.NAMES
# pages that show a few sample pages as pictures instead of the full sample report
EXCERPT_PAGES = {"career-intelligence-v3.hi.html", "career-intelligence-v4.hi.html"}


@pytest.mark.parametrize("name", NAMES)
def test_pages_show_exactly_the_sample_images_on_disk(name):
    rx = re.compile(r"/static/(" + re.escape(name) + r"-\d\d\.jpg)")
    on_disk = sorted(os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "static", name + "-[0-9][0-9].jpg")))
    shown = 0
    for page in glob.glob(os.path.join(ROOT, "pages", "*.html")):
        with open(page, encoding="utf-8") as f:
            listed = rx.findall(f.read())
        if os.path.basename(page) in EXCERPT_PAGES:
            assert set(listed) <= set(on_disk), f"{os.path.basename(page)} shows a page that is not on disk"
        elif listed:
            shown += 1
            assert listed == on_disk, f"{os.path.basename(page)} lists {len(listed)} of {len(on_disk)} pages"
    assert on_disk and shown


@pytest.mark.parametrize("name", NAMES)
def test_sample_pdf_matches_its_images_and_has_no_health_words(name):
    pypdf = pytest.importorskip("pypdf")
    pages = pypdf.PdfReader(os.path.join(ROOT, "static", name + ".pdf")).pages
    assert len(pages) == len(glob.glob(os.path.join(ROOT, "static", name + "-[0-9][0-9].jpg")))
    text = re.sub(r"\s+", " ", " ".join(p.extract_text() for p in pages))
    assert not ms.BANNED.findall(text)


def test_reword_changes_only_visible_text_and_refuses_leftovers():
    html = '<style>.remedies{}</style><p class="remedies">Remedies for Cancer</p>'
    assert ms.reword(html, "en") == '<style>.remedies{}</style><p class="remedies">Upay for Karka</p>'
    with pytest.raises(SystemExit):
        ms.reword("<p>see a doctor</p>", "en")
