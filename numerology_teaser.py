"""The free preview as shown inside the /en/numerology landing page: dark cover, stats strip,
compact cream cards, a dashed 'your answers are ready' card with the unlock button — filled
with Complete Numerology Blueprint content (Mulank, Bhagyank, Namank and Lo Shu Grid).

render() returns {css, html}; the landing page draws it inside a shadow root.
The unlock button is present only when the customer's complete report is eligible
(always true for Blueprint). E must come from compute_numerology_blueprint()."""
import calendar
from datetime import date

import blueprint_bank as BB
import mulank_pricing
import numerology
import numerology_preview as P

esc = P.esc

CSS = """
:host{display:block;--cream:#FBF7EF;--line:#E7DCC6;--gold:#B9862E;--gold2:#C9A34E;--ink:#2A2015;--muted:#8A8251;--body:#4A3F2C;
  font-family:'Inter',-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:var(--ink);line-height:1.5}
*{box-sizing:border-box;margin:0;padding:0}
.tz{width:min(430px,92vw);margin:0 auto}
.tz-cap{text-align:center;font:500 11.5px 'Inter',sans-serif;color:var(--muted);margin:2px 0 12px}
.tz-cover{background:#1F1E1C;color:#F5EEE0;border-radius:16px;padding:30px 22px 24px;text-align:center;position:relative;overflow:hidden;box-shadow:0 14px 38px rgba(48,34,14,.2)}
.tz-cover:before{content:"";position:absolute;right:-50px;top:-50px;width:170px;height:170px;border-radius:50%;background:radial-gradient(circle,rgba(201,163,78,.28),rgba(201,163,78,0) 70%)}
.tz-cover:after{content:"";position:absolute;left:-60px;bottom:-60px;width:170px;height:170px;border-radius:50%;background:radial-gradient(circle,rgba(201,163,78,.14),rgba(201,163,78,0) 70%)}
.tz-cover>*{position:relative;z-index:1}
.tz-brand{font:700 10.5px 'Inter',sans-serif;letter-spacing:.22em;color:var(--gold2)}
.tz-cover h2{font:500 25px/1.2 'Fraunces',Georgia,serif;color:#fff;margin:12px 0 12px}
.tz-name{font:600 16px 'Fraunces',Georgia,serif;color:#fff;overflow-wrap:anywhere}
.tz-born{font:400 12px 'Inter',sans-serif;color:#B9B2A2;margin-top:3px}
.tz-prep{font:400 11px 'Inter',sans-serif;color:#7d776a;margin-top:12px}
.tz-q{list-style:none;text-align:left;margin:14px auto 0;max-width:330px}
.tz-q li{font:500 13px/1.35 'Inter',sans-serif;color:#E7CE8F;padding:8px 0;border-bottom:1px solid rgba(231,206,143,.2)}
.tz-q li:last-child{border-bottom:0}
.tz-stats{display:grid;grid-template-columns:repeat(3,1fr);background:#1F1E1C;border-radius:12px;margin-top:8px;overflow:hidden}
.tz-stat{padding:12px 6px 11px;text-align:center;border-right:1px solid rgba(255,255,255,.14)}
.tz-stat:last-child{border-right:0}
.tz-stat b{display:block;font:600 18px 'Fraunces',Georgia,serif;color:#fff;line-height:1.2}
.tz-stat span{font:600 8.5px 'Inter',sans-serif;letter-spacing:.14em;text-transform:uppercase;color:#9a937f}
.tz-card{background:var(--cream);border:1px solid var(--line);border-radius:14px;padding:16px 18px 18px;margin-top:10px;box-shadow:0 2px 10px rgba(90,60,20,.06)}
.tz-label{font:700 9.5px 'Inter',sans-serif;letter-spacing:.14em;text-transform:uppercase;color:var(--gold2);margin-bottom:12px}
.tz-tiles{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.tz-tile{background:linear-gradient(155deg,#FBF4E7,#F6E9CB);border:1px solid #EBDFC4;border-radius:12px;padding:10px 8px 9px;text-align:center}
.tz-tile.full{grid-column:1/-1}
.tz-tile .k{font:700 9px 'Inter',sans-serif;letter-spacing:.14em;text-transform:uppercase;color:var(--gold)}
.tz-tile .n{font:600 40px/1.1 'Fraunces',Georgia,serif;color:var(--gold2);margin-top:2px}
.tz-tile .p{font:500 12px 'Inter',sans-serif;color:var(--body)}
.tz-tab{width:100%;border-collapse:collapse;margin-top:10px}
.tz-tab th{font:700 8.5px 'Inter',sans-serif;letter-spacing:.14em;text-transform:uppercase;color:var(--gold);text-align:left;padding:0 0 6px}
.tz-tab td{font:500 12.5px/1.45 'Inter',sans-serif;color:var(--body);padding:8px 0;vertical-align:top;border-top:1px dashed #E3D7BA}
.tz-tab td:first-child{font-weight:700;color:var(--ink);width:34%}
.tz-note{background:#F7EEDA;border:1px solid #EBDFC4;border-radius:10px;padding:10px 12px;margin-top:10px;font:400 12px/1.5 'Inter',sans-serif;color:var(--body)}
.tz-note b{display:block;font:700 9px 'Inter',sans-serif;letter-spacing:.14em;text-transform:uppercase;color:var(--gold);margin-bottom:3px}
.tz-small{font:400 11px/1.45 'Inter',sans-serif;color:var(--muted);margin-top:8px}
.tz-arch{padding-top:12px;border-top:1px dashed #E3D7BA}.tz-arch:first-of-type{padding-top:0;border-top:0}
.tz-arch-hd{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap}
.tz-arch-num{font:700 9px 'Inter',sans-serif;letter-spacing:.12em;text-transform:uppercase;color:var(--gold);white-space:nowrap}
.tz-arch-name{font:600 16px 'Fraunces',Georgia,serif;color:var(--ink)}
.tz-arch-tag{font:italic 400 12px/1.4 'Inter',sans-serif;color:var(--muted);margin:2px 0 6px}
.tz-arch-txt{font:400 12.5px/1.55 'Inter',sans-serif;color:var(--body)}
.tz-nlet{display:flex;gap:16px;flex-wrap:wrap;justify-content:center;margin-top:4px}
.tz-nw{display:flex;gap:2px}
.tz-nl{width:28px;text-align:center;padding:4px 0}
.tz-nl span{display:block;font:600 14px 'Inter',sans-serif;color:var(--ink)}
.tz-nl b{display:block;font:600 13px 'Fraunces',Georgia,serif;color:var(--gold2)}
.tz-ntot{text-align:center;margin-top:8px;padding-top:8px;border-top:1px dashed #E3D7BA;font:500 13px/1.5 'Inter',sans-serif;color:var(--body)}
.tz-ntot b{font-weight:700;color:var(--ink)}
.tz-yr{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap}
.tz-yr-num{font:600 36px/1 'Fraunces',Georgia,serif;color:var(--gold2)}
.tz-yr-meta{flex:1;min-width:140px}
.tz-yr-theme{display:block;font:600 15px/1.3 'Fraunces',Georgia,serif;color:var(--ink)}
.tz-yr-y{display:block;font:700 9px 'Inter',sans-serif;letter-spacing:.12em;text-transform:uppercase;color:var(--gold);margin-top:1px}
.tz-yr-txt{font:400 12.5px/1.55 'Inter',sans-serif;color:var(--body);margin-top:10px}
.tz-yr-focus{background:#F7EEDA;border:1px solid #EBDFC4;border-radius:10px;padding:10px 12px;margin-top:10px;font:400 12.5px/1.5 'Inter',sans-serif;color:var(--body)}
.tz-yr-focus b{font-weight:700;color:var(--ink)}
.tz-lgrid{display:grid;grid-template-columns:repeat(3,1fr);gap:4px;margin-top:8px}
.tz-lc{background:linear-gradient(155deg,#FBF4E7,#F6E9CB);border:1px solid #EBDFC4;border-radius:8px;padding:8px 4px;text-align:center}
.tz-lc b{font:600 20px 'Fraunces',Georgia,serif;color:var(--gold2)}
.tz-lc.empty{background:#F4F0E8;border-color:#E5DDD0}.tz-lc.empty b{color:#C5BBA8}
.tz-lc.multi{background:linear-gradient(155deg,#F6EDDA,#F0E2C0);border-color:var(--gold2)}
.tz-lx{display:block;font:600 10px 'Inter',sans-serif;color:var(--gold)}
.tz-ltag{display:block;font:700 7.5px 'Inter',sans-serif;font-style:normal;letter-spacing:.08em;text-transform:uppercase;color:var(--gold);margin-top:2px}
.tz-lsum{margin-top:8px}
.tz-lr{display:flex;justify-content:space-between;padding:4px 0;font:500 12px 'Inter',sans-serif;color:var(--body);border-top:1px dashed #E3D7BA}
.tz-ll{font-weight:700;color:var(--ink)}
.tz-lock{background:var(--cream);border:2px dashed #D9C9A3;border-radius:16px;padding:18px 16px 16px;margin-top:10px}
.tz-lock h3{font:600 17px 'Fraunces',Georgia,serif;color:var(--ink)}
.tz-lock .sub{font:400 11px 'Inter',sans-serif;color:var(--muted);margin:2px 0 8px}
.tz-ans{display:flex;gap:10px;padding:11px 0;border-bottom:1px solid #E7DCC6}
.tz-ans:last-of-type{border-bottom:0}
.tz-ic{flex:none;width:24px;height:24px;border-radius:7px;background:#F1E7D0;color:var(--gold);display:flex;align-items:center;justify-content:center}
.tz-ic svg{width:12px;height:12px}
.tz-ans b{display:block;font:600 13px/1.3 'Fraunces',Georgia,serif;color:var(--ink)}
.tz-ans span{font:400 11px/1.4 'Inter',sans-serif;color:var(--muted)}
.tz-chips{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:10px}
.tz-chip{border:1.5px dashed #D9C9A3;border-radius:9px;background:#F4EAD4;padding:8px 6px;text-align:center;font:600 11px 'Inter',sans-serif;color:var(--body)}
.tz-cta{display:block;width:100%;margin:18px auto 0;background:#B4674A;color:#fff;border:0;border-radius:100px;padding:15px 18px;font:700 15px/1.25 'Inter',sans-serif;cursor:pointer;box-shadow:0 10px 24px rgba(0,0,0,.2);text-align:center}
.tz-cta:hover{background:#9A4E35}
.tz-was{text-align:center;font:500 12px 'Inter',sans-serif;color:var(--muted);margin-top:14px}.tz-was s{color:#9a8f76}
.tz-fine{text-align:center;font:400 11px 'Inter',sans-serif;color:var(--muted);margin-top:8px}
.tz-na{margin-top:16px;text-align:center;background:#F4EAD4;border-radius:10px;padding:11px 12px;font:500 12.5px/1.45 'Inter',sans-serif;color:var(--body)}
.tz-disc{text-align:center;font:400 10.5px/1.5 'Inter',sans-serif;color:var(--muted);margin-top:12px;padding-top:10px;border-top:1px dashed #E3D7BA}
.tz-secure{display:flex;justify-content:center;margin-top:10px}
.tz-secure span{border:1px solid #E0D3B4;border-radius:100px;padding:4px 12px;font:600 10.5px 'Inter',sans-serif;color:var(--body);background:#F8F1E0}
"""

LOCK = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/></svg>')

QUESTIONS = ("What do your Mulank, Bhagyank and Namank reveal about you?",
             "What does your Lo Shu Grid say about your strengths and gaps?",
             "What is your personality archetype?",
             "What do this year and the next 9 years ask of you?",
             "What is your personal growth blueprint?")

ANSWERS = (("What does your complete personality look like?", "Portrait, strengths and blind spots from all three core numbers."),
           ("How do you work, earn and grow?", "Career direction, wealth patterns and professional strengths from your numbers."),
           ("What do your relationships reveal?", "How you connect, what you need and the patterns that repeat."),
           ("What does your 9-year timeline look like?", "Where you are in the cycle and when the turning points arrive."),
           ("What is your personal growth blueprint?", "A tailored action plan for working with your numbers, not against them."))

CHIPS = ("Name decoded", "12-month guide", "Lo Shu deep dive", "Quick reference")


def _personality(E) -> str:
    M, B = E["mulank"], E["bhagyank"]
    ma, ba = BB.archetype(M["number"]), BB.archetype(B["number"])
    return (f'<section class="tz-card"><div class="tz-label">Your personality</div>'
            f'<div class="tz-arch"><div class="tz-arch-hd"><span class="tz-arch-num">Mulank {M["number"]}</span>'
            f'<span class="tz-arch-name">{esc(ma["name"])}</span></div>'
            f'<div class="tz-arch-tag">{esc(ma["tagline"])}</div>'
            f'<div class="tz-arch-txt">{esc(ma["preview"])}</div></div>'
            f'<div class="tz-arch"><div class="tz-arch-hd"><span class="tz-arch-num">Bhagyank {B["number"]}</span>'
            f'<span class="tz-arch-name">{esc(ba["name"])}</span></div>'
            f'<div class="tz-arch-tag">{esc(ba["tagline"])}</div>'
            f'<div class="tz-arch-txt">{esc(ba["preview"])}</div></div></section>')


def _name_decoded(E, name: str) -> str:
    lv = E["namank"]["letter_values"]
    parts = name.split()
    words_html = ""
    idx = 0
    for word in parts:
        cells = ""
        for ch in word:
            if idx < len(lv):
                letter, val = lv[idx]
                cells += f'<div class="tz-nl"><span>{esc(letter.upper())}</span><b>{val}</b></div>'
                idx += 1
        words_html += f'<div class="tz-nw">{cells}</div>'
    compound = E["namank"]["compound"]
    final = E["namank"]["number"]
    planet = E["namank"]["planet"]
    working = " → ".join(str(s) for s in E["namank"]["working"])
    return (f'<section class="tz-card"><div class="tz-label">Your name decoded</div>'
            f'<div class="tz-nlet">{words_html}</div>'
            f'<div class="tz-ntot">{esc(name)} = {compound} → <b>{final}</b> ({planet})</div></section>')


YEAR_AHEAD_FROM_MONTH = 10


def _personal_year(E) -> str:
    # "Your year ahead": from October the current year is nearly over, so show the one that is about to start
    ahead = int(E["meta"]["reference_date"][5:7]) >= YEAR_AHEAD_FROM_MONTH
    py = E["personal_year"]["next" if ahead else "current"]
    starts = f' &middot; starts 1 January {py["year"]}' if ahead else ""
    yr_num = py["number"]
    yr = py["year"]
    theme = BB.year_theme(yr_num)
    return (f'<section class="tz-card"><div class="tz-label">Your year ahead</div>'
            f'<div class="tz-yr"><span class="tz-yr-num">{yr_num}</span>'
            f'<div class="tz-yr-meta"><span class="tz-yr-theme">{esc(theme["theme"])}</span>'
            f'<span class="tz-yr-y">Personal year {yr}{starts}</span></div></div>'
            f'<div class="tz-yr-txt">{esc(theme["text"])}</div>'
            f'<div class="tz-yr-focus"><b>Focus:</b> {esc(theme["focus"])}</div></section>')


def _lo_shu(E) -> str:
    ls = E["lo_shu"]
    mn, bn, nn = E["mulank"]["number"], E["bhagyank"]["number"], E["namank"]["number"]
    layout = numerology.LO_SHU_LAYOUT
    cells = ""
    for r in range(3):
        for c in range(3):
            d = layout[r][c]
            count = ls["counts"][d]
            tags = []
            if d == mn:
                tags.append("M")
            if d == bn:
                tags.append("B")
            if d == nn:
                tags.append("N")
            tag_html = f'<i class="tz-ltag">{"+".join(tags)}</i>' if tags else ""
            if count == 0:
                cls = "tz-lc empty"
            elif count > 1:
                cls = "tz-lc multi"
            else:
                cls = "tz-lc"
            count_html = f'<span class="tz-lx">×{count}</span>' if count > 1 else ""
            cells += f'<div class="{cls}"><b>{d}</b>{count_html}{tag_html}</div>'

    present = ", ".join(str(d) for d in ls["present"])
    missing = ", ".join(str(d) for d in ls["missing"]) or "None"
    n_active = len(ls["active_planes"])

    return (f'<div class="tz-lgrid">{cells}</div>'
            f'<div class="tz-lsum">'
            f'<div class="tz-lr"><span class="tz-ll">Present</span><span>{present}</span></div>'
            f'<div class="tz-lr"><span class="tz-ll">Missing</span><span>{missing}</span></div>'
            f'<div class="tz-lr"><span class="tz-ll">Active planes</span><span>{n_active} of 6</span></div>'
            f'</div>')


def render(E: dict, name: str, eligible: bool, today=None) -> dict:
    """{css, html} for the inline preview. E is from numerology.compute_numerology_blueprint()."""
    M, B, N = E["mulank"], E["bhagyank"], E["namank"]
    today = today or date.today()
    note11 = f"<br>{P.W_3A}" if P.passes_master(E) else ""
    prepared = f"{today.day} {calendar.month_name[today.month]} {today.year}"
    cover = (f'<div class="tz-cap">Your preview, worked out from your name and date of birth.</div>'
             f'<section class="tz-cover"><div class="tz-brand">AXTROSHASTRA</div><h2>Complete Numerology Blueprint</h2>'
             f'<div class="tz-name">{esc(name)}</div><div class="tz-born">Born {P.dob_text(E)}</div>'
             f'<div class="tz-prep">Preview prepared {prepared}</div>'
             f'<ul class="tz-q">{"".join(f"<li>{q}</li>" for q in QUESTIONS)}</ul></section>'
             f'<div class="tz-stats"><div class="tz-stat"><b>{M["number"]}</b><span>Mulank</span></div>'
             f'<div class="tz-stat"><b>{B["number"]}</b><span>Bhagyank</span></div>'
             f'<div class="tz-stat"><b>{N["number"]}</b><span>Namank</span></div></div>')
    core = (f'<section class="tz-card"><div class="tz-label">Your core numbers</div>'
            f'<div class="tz-tiles"><div class="tz-tile"><div class="k">Mulank</div><div class="n">{M["number"]}</div><div class="p">Ruling planet: {M["planet"]}</div></div>'
            f'<div class="tz-tile"><div class="k">Bhagyank</div><div class="n">{B["number"]}</div><div class="p">Ruling planet: {B["planet"]}</div></div>'
            f'<div class="tz-tile full"><div class="k">Namank</div><div class="n">{N["number"]}</div><div class="p">Ruling planet: {N["planet"]}</div></div></div>'
            f'<table class="tz-tab"><tr><th>Number</th><th>The working</th></tr>'
            f'<tr><td>Mulank</td><td>{P.mulank_working_html(E)}</td></tr>'
            f'<tr><td>Bhagyank</td><td>{P.bhagyank_working_html(E)}</td></tr>'
            f'<tr><td>Namank</td><td>{P.namank_working_html(E)}</td></tr></table>'
            f'<div class="tz-note"><b>How to read these</b>Mulank (from your birth day) shows how you go about things. '
            f'Bhagyank (from the full date) sets your direction. Namank (from your name) shapes how the world perceives you.{note11}</div></section>')
    personality = _personality(E)
    name_decoded = _name_decoded(E, name)
    lo_shu = (f'<section class="tz-card"><div class="tz-label">Your Lo Shu Grid</div>'
              f'{_lo_shu(E)}'
              f'<div class="tz-note"><b>What do the gaps mean?</b>Missing numbers point to growth areas. '
              f'Repeated numbers amplify specific traits. Your complete report maps all six planes and interprets every gap and cluster.</div></section>')
    personal_year = _personal_year(E)
    answers = "".join(f'<div class="tz-ans"><div class="tz-ic">{LOCK}</div><div><b>{a}</b><span>{d}</span></div></div>' for a, d in ANSWERS)
    if eligible:
        price, listp = mulank_pricing.MULANK_PRICE_PAISE, mulank_pricing.MULANK_LIST_PRICE_PAISE
        was = f'<div class="tz-was"><s>{P.inr(listp)}</s> {P.inr(price)}</div>' if mulank_pricing.show_list_price() else ""
        action = (f'{was}<button type="button" class="tz-cta" data-action="checkout">{P.CTA1.replace(chr(160), " ")}</button>'
                  '<div class="tz-fine">Personalised using your exact name and date of birth</div><div class="tz-secure"><span>Secure payment</span></div>')
        sub = "Locked. Unlock with your complete 21-page Numerology Blueprint"
    else:
        action = '<div class="tz-na">The complete report is not available for your numbers yet. Your free preview stays on this page.</div>'
        sub = "Locked. Part of the complete 21-page Numerology Blueprint"
    locked = (f'<section class="tz-lock"><h3>Your 5 answers are ready</h3><div class="sub">{sub}</div>{answers}'
              f'<div class="tz-chips">{"".join(f"<div class=tz-chip>{c}</div>" for c in CHIPS)}</div>{action}'
              '<div class="tz-disc">Numerology is a belief system, not a science. These readings follow contemporary numerology writing and are offered for reflection only.</div></section>')
    return {"css": CSS, "html": f'<div class="tz">{cover}{core}{personality}{name_decoded}{lo_shu}{personal_year}{locked}</div>'}
