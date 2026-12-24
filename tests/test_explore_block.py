"""The "other reports" block (explore_block.py) on the landing pages and at the end of the free preview."""
import re

import pytest

import explore_block as xb

PAGES = {"/en/life-blueprint": "life-blueprint", "/hi/life-blueprint": "life-blueprint",
         "/en/marriage-v2": "marriage", "/hi/marriage-v2": "marriage",
         "/en/career-intelligence": "career-intelligence", "/hi/career-intelligence": "career-intelligence"}


@pytest.mark.parametrize("path,source", PAGES.items())
def test_block_is_on_the_page_and_in_the_preview(client, path, source):
    html = client.get(path).text
    lang = path[1:3]
    assert "AX-EXPLORE" not in html                                    # every marker was filled
    want = [xb.REPORTS[k][2][lang][0] for k in xb.reports_for(source, lang)]
    page = html.split('data-place="page"')[1].split("</section>")[0]
    preview = html.split('data-place="preview"')[1].split("</section>")[0]
    for block in (page, preview):
        assert re.findall(r'class="axx-card" href="([^"]+)"', block) == want
    assert html.index('id="kundliForm"') < html.index('data-place="page"')      # below the form
    assert html.count("/static/ax-explore.js") == 1 and "window.__axApplyCity=pick" in html
    if lang == "hi":
        assert not re.search("[A-Za-z]{2,}", re.sub(r"<[^>]+>", " ", '<x ' + page))


@pytest.mark.parametrize("lang", ["en", "hi"])
def test_every_linked_page_exists_in_that_language(client, lang):
    for _, _, langs in xb.REPORTS.values():
        if lang in langs:
            path = langs[lang][0]
            assert path.startswith(f"/{lang}/")
            r = client.get(path, follow_redirects=False)
            assert r.status_code == 200 and f'<html lang="{lang}"' in r.text, path


def test_a_report_never_lists_itself():
    for key in xb.REPORTS:
        for lang in ("en", "hi"):
            assert key not in xb.reports_for(key, lang)
    assert "annual-report" not in xb.reports_for("marriage", "hi")     # no Hindi page yet


def test_pages_without_markers_are_untouched():
    assert xb.inject("<html><head></head><body>x</body></html>", "en") == "<html><head></head><body>x</body></html>"
