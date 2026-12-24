"""explore_block.py: the "other reports" block, one source for every page that shows it.

A page opts in with two HTML comments and api._serve_page_with_nav fills them:
    <!--AX-EXPLORE:<report>-->          the section on the page (below the form)
    <!--AX-EXPLORE-PREVIEW:<report>-->  the list at the end of the free preview, after the pay button
<report> is the page's own report (a key of REPORTS) and is left out of the list.

Hindi pages link only to reports that have a Hindi page. Clicks are handled by static/ax-explore.js.
"""
import re
from html import escape

# key -> (icon colour, icon paths, {lang: (path, question, description, report name)})
REPORTS = {
    "life-blueprint": ("#B8860B", '<circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/><path d="M2 12h20"/>', {
        "en": ("/en/life-blueprint", "What does my chart say about my life?",
               "Your nature, strengths, relationships and the phases ahead.", "Life Blueprint"),
        "hi": ("/hi/life-blueprint", "मेरी कुंडली मेरे जीवन के बारे में क्या कहती है?",
               "आपका स्वभाव, ताकत, रिश्ते और आगे आने वाले दौर।", "जीवन ब्लूप्रिंट"),
    }),
    "marriage": ("#C93B2E", '<path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"/>', {
        "en": ("/en/marriage", "When might I get married?",
               "Likely timing windows, a Manglik check and partner themes.", "Marriage Timing"),
        "hi": ("/hi/marriage", "मेरी शादी कब हो सकती है?",
               "शादी के संभावित समय, मांगलिक जाँच और जीवनसाथी के संकेत।", "मैरिज टाइमिंग"),
    }),
    "compatibility": ("#8A5CF6", '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>', {
        "en": ("/en/compatibility", "Are we a good match?",
               "Both kundlis compared on all 36 gunas, with dosha checks.", "Kundli Milan"),
        "hi": ("/hi/compatibility", "क्या हमारी जोड़ी ठीक रहेगी?",
               "दोनों कुंडलियों का 36 गुण मिलान, दोष जाँच के साथ।", "कुंडली मिलान"),
    }),
    "career-growth": ("#2E7D53", '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>', {
        "en": ("/en/career-growth", "Should I switch jobs now?",
               "Timing for a move, the right direction and a 90-day plan.", "Career Growth"),
        "hi": ("/hi/career-growth", "क्या अभी नौकरी बदलनी चाहिए?",
               "बदलाव का समय, सही दिशा और 90 दिन की योजना।", "करियर ग्रोथ"),
    }),
    "career-intelligence": ("#2B5C8A", '<rect x="2" y="7" width="20" height="14" rx="2"/><path d="M16 7V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v2"/><path d="M2 13h20"/>', {
        "en": ("/en/career-intelligence", "What kind of work am I built for?",
               "How you work and decide, and your next three years.", "Career Intelligence"),
        "hi": ("/hi/career-intelligence", "मैं किस तरह के काम के लिए बना हूँ?",
               "आपके काम और फ़ैसलों का तरीका, और अगले तीन साल। पूरी रिपोर्ट अंग्रेज़ी में है।", "करियर इंटेलिजेंस"),
    }),
    "business-growth": ("#B4674A", '<path d="M3 21h18"/><path d="M5 21V9l7-5 7 5v12"/><path d="M9 21v-6h6v6"/>', {
        "en": ("/en/business-growth", "Why isn't my business moving?",
               "Which work suits your chart, and when things may turn.", "Business Growth"),
        "hi": ("/hi/business-growth", "मेरा व्यापार आगे क्यों नहीं बढ़ रहा?",
               "कौन-सा काम आपकी कुंडली से मेल खाता है, और हालात कब बदल सकते हैं।", "व्यापार ग्रोथ"),
    }),
    "annual-report": ("#2D1B4E", '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>', {
        "en": ("/en/annual-report", "How will my next 12 months go?",
               "Month by month for career, money and marriage.", "Annual Report"),
        # no Hindi page yet
    }),
}

# Closest questions first; reports not named here follow in REPORTS order.
FIRST = {
    "career-intelligence": ("career-growth", "business-growth", "life-blueprint"),
    "life-blueprint": ("career-intelligence", "marriage", "annual-report"),
    "marriage": ("compatibility", "life-blueprint", "annual-report"),
}

TEXT = {
    "en": {"eyebrow": "Other reports", "title": "Have a different question?",
           "sub": "Each report answers one question from your birth chart.",
           "preview": "Is something else on your mind too?"},
    "hi": {"eyebrow": "दूसरी रिपोर्ट", "title": "मन में कोई और सवाल है?",
           "sub": "हर रिपोर्ट आपकी जन्म-कुंडली से एक सवाल का जवाब देती है।",
           "preview": "क्या कोई और सवाल भी मन में है?"},
}

_CSS = """<style>
.axx{background:#FAF6ED;color:#23253B;padding:52px 0}
.axx-in{max-width:680px;margin:0 auto;padding:0 20px}
.axx-eb{font-size:12px;font-weight:700;color:#C93B2E;margin:0 0 6px}
.axx-h{font-family:var(--display,inherit);font-size:clamp(24px,6vw,30px);font-weight:800;line-height:1.25;margin:0}
.axx-sub{font-size:14.5px;color:#6B6D82;line-height:1.5;margin:8px 0 0}
.axx-list{display:grid;gap:10px;margin-top:20px}
.axx-card{display:flex;gap:14px;align-items:center;background:#fff;border:1.5px solid #E7E0D2;border-radius:14px;padding:14px 16px;color:#23253B;text-decoration:none;text-align:left}
.axx-card:hover,.axx-card:focus-visible{border-color:#E4B04A}
.axx-ic{flex:0 0 auto;width:40px;height:40px;border-radius:11px;background:#FAF3E3;display:flex;align-items:center;justify-content:center}
.axx-b{flex:1;min-width:0;display:block}
.axx-q{display:block;font-family:var(--display,inherit);font-weight:700;font-size:15.5px;line-height:1.35}
.axx-d{display:block;font-size:13px;color:#6B6D82;line-height:1.45;margin-top:2px}
.axx-n{display:block;font-size:12.5px;font-weight:700;color:#C93B2E;margin-top:5px}
.axx-ar{flex:0 0 auto;color:#A97A22}
.axx-pv{max-width:560px;margin:30px auto 0;position:relative;z-index:1;padding:0 2px}
.axx-pv .axx-h{font-size:20px;text-align:center}
.axx-pv .axx-d{display:none}
.axx-pv .axx-card{padding:11px 14px}
@media(min-width:760px){.axx-in{max-width:860px}.axx .axx-list{grid-template-columns:1fr 1fr}}
@media print{.axx,.axx-pv{display:none}}
</style>"""
_SCRIPT = '<script src="/static/ax-explore.js?v=1" defer></script>'
_SECTION = re.compile(r"<!--AX-EXPLORE:([a-z-]+)-->")
_PREVIEW = re.compile(r"<!--AX-EXPLORE-PREVIEW:([a-z-]+)-->")


def reports_for(source: str, lang: str) -> list:
    """Report keys to list on `source`'s page: everything sold in `lang` except itself."""
    first = [k for k in FIRST.get(source, ()) if k in REPORTS]
    return [k for k in first + [k for k in REPORTS if k not in first]
            if k != source and lang in REPORTS[k][2]]


def _card(key: str, lang: str) -> str:
    colour, paths, langs = REPORTS[key]
    path, question, desc, name = langs[lang]
    return (f'<a class="axx-card" href="{path}" data-report="{key}">'
            f'<span class="axx-ic"><svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="{colour}" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{paths}</svg></span>'
            f'<span class="axx-b"><span class="axx-q">{escape(question, quote=False)}</span>'
            f'<span class="axx-d">{escape(desc, quote=False)}</span><span class="axx-n">{escape(name, quote=False)}</span></span>'
            '<span class="axx-ar"><svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" '
            'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 18l6-6-6-6"/></svg></span></a>')


def _cards(source: str, lang: str) -> str:
    return '<div class="axx-list">' + "".join(_card(k, lang) for k in reports_for(source, lang)) + "</div>"


def section_html(source: str, lang: str) -> str:
    t = TEXT[lang]
    return (f'<section class="axx" data-from="{source}" data-place="page"><div class="axx-in"><p class="axx-eb">{t["eyebrow"]}</p>'
            f'<h2 class="axx-h">{t["title"]}</h2><p class="axx-sub">{t["sub"]}</p>{_cards(source, lang)}</div></section>')


def preview_html(source: str, lang: str) -> str:
    return (f'<div class="axx-pv" data-from="{source}" data-place="preview"><h3 class="axx-h">{TEXT[lang]["preview"]}</h3>'
            f'{_cards(source, lang)}</div>')


def inject(html: str, lang: str = "en") -> str:
    """Fill the markers. A page without markers comes back unchanged."""
    lang = "hi" if lang == "hi" else "en"
    out, a = _SECTION.subn(lambda m: section_html(m.group(1), lang), html)
    out, b = _PREVIEW.subn(lambda m: preview_html(m.group(1), lang), out)
    if not (a or b):
        return html
    out = out.replace("</head>", _CSS + "</head>", 1)
    i = out.rfind("</body>")
    return out[:i] + _SCRIPT + out[i:] if i >= 0 else out + _SCRIPT
