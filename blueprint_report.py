"""Complete Numerology Blueprint — paid report renderer (15 chapters).

Uses _VYAPAR_CSS/_VYAPAR_DEFS from report_view.py for the shared card theme
(CLAUDE.md §8). LLM narrative prose is used where present, with blueprint_bank.py
as the deterministic fallback — same `narr(payload, key) or bank` pattern as
every other product.

Chapter list:
  1  Core Numbers Overview       6  Career & Working Style     11  12-Month Personal Guide
  2  Personality Portrait         7  Wealth & Money Patterns    12  Compound Numbers
  3  Your Name Decoded            8  Relationships & Bonds      13  Personal Growth Blueprint
  4  Lo Shu Grid Deep Dive       9  Three-Number Interplay     14  Quick Reference
  5  Strengths & Blind Spots    10  9-Year Personal Timeline   15  Closing Note
"""

import calendar
from html import escape

import blueprint_bank as bank
import numerology
from narrative import narr
from report_view import _VYAPAR_CSS, _VYAPAR_DEFS

PLANETS = numerology.PLANETS

FONT_LINKS = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
    '<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,400;9..144,600;9..144,700'
    '&family=Inter:wght@400;600;700&display=swap" rel="stylesheet">'
)

_EXTRA_CSS = r"""
/* ---- numerology report extras on top of _VYAPAR_CSS ---- */
.nb-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;width:100%;margin:14px 0}
.nb-card{background:linear-gradient(162deg,#fff,#FBF5EA);border:1px solid var(--box-line);
  border-radius:13px;padding:16px 12px;text-align:center}
.nb-card .nb-num{font-family:var(--serif);font-weight:700;font-size:32px;color:var(--gold);line-height:1}
.nb-card .nb-lbl{font-family:var(--sans);font-weight:700;font-size:9px;letter-spacing:.08em;
  text-transform:uppercase;color:var(--mauve);margin-top:6px}
.nb-card .nb-planet{font-family:var(--sans);font-size:11px;color:var(--muted);margin-top:3px}
.nb-card .nb-work{font-family:var(--sans);font-size:10px;color:var(--faint);margin-top:4px}

.ls-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:5px;width:180px;margin:14px auto}
.ls-cell{width:100%;aspect-ratio:1;display:flex;align-items:center;justify-content:center;
  font-family:var(--serif);font-weight:600;font-size:18px;border-radius:8px;border:1px solid var(--box-line)}
.ls-cell.present{background:linear-gradient(150deg,#E7F1EA,#D4E6DA);color:var(--green);border-color:#A8CAB5}
.ls-cell.missing{background:var(--cream);color:var(--faint);border-color:var(--box-line)}
.ls-cell.repeated{background:linear-gradient(150deg,#FDF5E1,#F6E9CB);color:var(--gold);
  border-color:rgba(185,134,46,.34);font-weight:700}
.ls-count{font-family:var(--sans);font-size:9px;color:var(--mauve);margin-top:1px;display:block}

.plane-row{display:flex;align-items:center;gap:10px;width:100%;text-align:left;margin-top:8px}
.plane-dot{width:10px;height:10px;border-radius:50%;flex:0 0 auto}
.plane-dot.on{background:var(--green)}.plane-dot.off{background:var(--faint)}
.plane-name{font-family:var(--sans);font-weight:700;font-size:11px;text-transform:uppercase;
  letter-spacing:.06em;color:var(--ink);flex:0 0 70px}
.plane-desc{font-family:var(--sans);font-size:12px;color:var(--muted);line-height:1.4}

.yr-row{display:flex;gap:8px;width:100%;margin-top:8px}
.yr-card{flex:1;background:linear-gradient(162deg,#fff,#FBF5EA);border:1px solid var(--box-line);
  border-radius:11px;padding:10px 9px;text-align:center}
.yr-card.now{border-color:var(--gold);box-shadow:0 0 0 1.5px var(--gold)}
.yr-num{font-family:var(--serif);font-weight:700;font-size:20px;color:var(--gold);line-height:1}
.yr-year{font-family:var(--sans);font-weight:700;font-size:9px;letter-spacing:.06em;color:var(--mauve);
  margin-top:3px;text-transform:uppercase}
.yr-theme{font-family:var(--sans);font-size:10.5px;color:var(--muted);margin-top:4px;line-height:1.3}
.yr-badge{font-family:var(--sans);font-weight:700;font-size:8px;color:#fff;background:var(--gold);
  border-radius:999px;padding:2px 7px;display:inline-block;margin-bottom:4px}

.mo-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;width:100%;margin-top:12px}
.mo-card{background:linear-gradient(162deg,#fff,#FBF5EA);border:1px solid var(--box-line);
  border-radius:11px;padding:10px 8px;text-align:center}
.mo-card.now{border-color:var(--green);box-shadow:0 0 0 1.5px var(--green)}
.mo-month{font-family:var(--sans);font-weight:700;font-size:9px;letter-spacing:.06em;
  text-transform:uppercase;color:var(--mauve)}
.mo-num{font-family:var(--serif);font-weight:700;font-size:18px;color:var(--gold);line-height:1;margin-top:2px}
.mo-theme{font-family:var(--sans);font-size:10px;color:var(--muted);margin-top:3px;line-height:1.3}

.cmpd-row{display:flex;gap:12px;align-items:flex-start;width:100%;text-align:left;margin-top:12px}
.cmpd-num{font-family:var(--serif);font-weight:700;font-size:28px;color:var(--gold);flex:0 0 40px;
  text-align:center;line-height:1}
.cmpd-body{flex:1}
.cmpd-title{font-family:var(--serif);font-weight:600;font-size:14px;color:var(--ink)}
.cmpd-text{font-family:var(--sans);font-size:12.5px;color:var(--muted);margin-top:3px;line-height:1.5}

.ref-table{width:100%;border-collapse:collapse;margin-top:12px;text-align:left}
.ref-table th{font-family:var(--sans);font-weight:700;font-size:9px;letter-spacing:.06em;
  text-transform:uppercase;color:var(--mauve);padding:6px 8px;border-bottom:1.5px solid var(--line)}
.ref-table td{font-family:var(--sans);font-size:13px;color:var(--body);padding:7px 8px;
  border-bottom:1px solid var(--box-line)}
.ref-table td:first-child{color:var(--ink);font-weight:600}

@media print{.no-print{display:none!important}}

/* ---- PDF fit (see _FIT_JS): a print page is a fixed 430x830 with overflow hidden, so a page that is too long lost
   its first and last lines. .nb-tight closes the gaps, --fit scales what is still too tall, .nb-long flows over. ---- */
@media print{
  .page{padding:40px 30px 44px!important}
  .nb-tight .pts{gap:12px;margin-top:10px!important}
  .nb-tight .pt .tx{line-height:1.5}
  .nb-tight .lead{line-height:1.45;margin-top:10px}
  .nb-tight .col{zoom:var(--fit,1)}
  .page.nb-long{height:auto!important;overflow:visible!important;break-inside:auto!important;page-break-inside:auto!important}
}
.nb-measure .page{width:430px!important;height:auto!important;min-height:0!important;padding:40px 30px 44px!important}
.nb-measure .nb-tight .pts{gap:12px;margin-top:10px!important}
.nb-measure .nb-tight .pt .tx{line-height:1.5}
.nb-measure .nb-tight .lead{line-height:1.45;margin-top:10px}
.nb-measure .nb-tight .col{zoom:var(--fit,1)}
"""

# Runs in headless Chrome before the PDF is printed (and in a browser before "Save as PDF"). It changes print styles only;
# on screen pages grow with their content, and the landing page's fragment carries no script. Prose length varies per buyer
# (LLM narrative, missing numbers), so the fit is measured, not assumed. Below FLOOR text gets too small: flow over instead.
_FIT_JS = """<script>
(function(){
  var MAX=830, FLOOR=0.74;
  function fit(){
    var b=document.body; b.classList.add('nb-measure');
    [].forEach.call(document.querySelectorAll('section.page'),function(p){
      p.classList.remove('nb-tight','nb-long'); p.style.removeProperty('--fit');
      if(p.offsetHeight<=MAX) return;
      p.classList.add('nb-tight');
      for(var z=1; p.offsetHeight>MAX && z>FLOOR; ){ z=Math.round((z-0.02)*100)/100; p.style.setProperty('--fit',z); }
      if(p.offsetHeight>MAX){ p.style.removeProperty('--fit'); p.classList.add('nb-long'); }
    });
    b.classList.remove('nb-measure');
  }
  fit();
  if(document.fonts&&document.fonts.ready) document.fonts.ready.then(fit);
  window.addEventListener('load',fit); window.addEventListener('beforeprint',fit);
})();
</script>"""


def _clean_name(raw: str) -> str:
    return " ".join((raw or "").split()).strip()[:80]


def _first(name: str) -> str:
    return _clean_name(name).split(" ")[0] or "there"


def _working_str(steps: list) -> str:
    return " + ".join(str(s) for s in steps[:-1]) + f" = {steps[-1]}" if len(steps) > 1 else str(steps[0])


def _month_name(n: int) -> str:
    return calendar.month_abbr[n]


# ------------------------------------------------------------------ page helpers
def _page(body: str, cls: str = "", pno: int = 0) -> str:
    pc = f' {cls}' if cls else ''
    pn = f'<div class="pno">{pno}</div>' if pno else ''
    return f'<section class="page{pc}"><div class="col">{body}</div>{pn}</section>'


def _eyebrow(text: str, cls: str = "") -> str:
    c = f' {cls}' if cls else ''
    return f'<div class="eyebrow{c}">{escape(text)}</div>'


def _head(text: str) -> str:
    return f'<h2 class="head">{escape(text)}</h2>'


def _rule() -> str:
    return '<div class="rule"></div>'


def _lead(html: str) -> str:
    return f'<div class="lead">{html}</div>'


def _prose_block(text: str) -> str:
    if not text:
        return ''
    return f'<div class="lead">{escape(text)}</div>'


# ------------------------------------------------------------------ chapter pages

def _cover(E: dict, name: str) -> str:
    safe = escape(_clean_name(name))
    first = _first(name)
    m_num = E["mulank"]["number"]
    b_num = E["bhagyank"]["number"]
    arch = bank.archetype(m_num)
    return _page(
        '<div class="cov-brand">AXTROSHASTRA</div>'
        f'<h1 class="cov-name">{safe}</h1>'
        '<div class="rule"></div>'
        f'{_eyebrow("COMPLETE NUMEROLOGY BLUEPRINT")}'
        '<div style="margin-top:16px">'
        f'<div class="cov-pills">'
        f'<span class="cp"><span class="g">&#9679;</span> Mulank {m_num} &middot; {PLANETS[m_num]}</span>'
        f'<span class="cp"><span class="g">&#9679;</span> Bhagyank {b_num} &middot; {PLANETS[b_num]}</span>'
        f'<span class="cp"><span class="g">&#9679;</span> {escape(arch["name"])}</span>'
        '</div></div>'
        f'<div class="cov-comfort">{escape(arch["tagline"])}</div>'
        '<div class="cov-trust">Calculated &middot; not opinion</div>',
        cls='sand'
    )


def _ch_core_numbers(E: dict, name: str, prose) -> str:
    safe = escape(_clean_name(name))
    m = E["mulank"]
    b = E["bhagyank"]
    n = E["namank"]
    intro = prose("core_intro",
                  f"Your three core numbers — Mulank {m['number']}, Bhagyank {b['number']} "
                  f"and Namank {n['number']} — form the foundation of your numerology blueprint. "
                  f"Together they reveal who you are, where life takes you and how the world sees you.")
    return _page(
        f'{_eyebrow("CHAPTER 1")}'
        f'{_head("Core Numbers")}'
        f'{_rule()}'
        f'{_prose_block(intro)}'
        '<div class="nb-grid">'
        f'<div class="nb-card"><div class="nb-num">{m["number"]}</div>'
        f'<div class="nb-lbl">Mulank</div>'
        f'<div class="nb-planet">{PLANETS[m["number"]]}</div>'
        f'<div class="nb-work">{_working_str(m["working"])}</div></div>'
        f'<div class="nb-card"><div class="nb-num">{b["number"]}</div>'
        f'<div class="nb-lbl">Bhagyank</div>'
        f'<div class="nb-planet">{PLANETS[b["number"]]}</div>'
        f'<div class="nb-work">{_working_str(b["working"])}</div></div>'
        f'<div class="nb-card"><div class="nb-num">{n["number"]}</div>'
        f'<div class="nb-lbl">Namank</div>'
        f'<div class="nb-planet">{PLANETS[n["number"]]}</div>'
        f'<div class="nb-work">Total {n["total"]}</div></div>'
        '</div>'
        f'<div class="sfoot">Report prepared for <b>{safe}</b></div>',
        pno=2
    )


def _ch_personality(E: dict, prose) -> str:
    m_num = E["mulank"]["number"]
    arch = bank.archetype(m_num)
    text = prose("personality", arch["preview"])
    return _page(
        f'{_eyebrow("CHAPTER 2")}'
        f'{_head("Personality Portrait")}'
        f'{_rule()}'
        f'<div class="verdict gold"><svg class="ic"><use href="#i-gem"/></svg>'
        f'{escape(arch["name"])} &mdash; Mulank {m_num}</div>'
        f'<div style="font-family:var(--serif);font-style:italic;font-size:15px;color:var(--brown);'
        f'margin-top:6px">{escape(arch["tagline"])}</div>'
        f'{_prose_block(text)}',
        pno=3
    )


def _ch_name_decoded(E: dict, prose) -> str:
    n = E["namank"]
    trait = bank.namank_text(n["number"])
    compound = E["compound_numbers"]["namank"]
    cmpd = bank.compound_meaning(compound) if compound else None
    text = prose("name_decoded", trait["text"])
    cmpd_html = ''
    if cmpd:
        cmpd_html = (
            f'<div class="callout" style="margin-top:14px">'
            f'<div class="ch">Compound {compound} &mdash; {escape(cmpd[0])}</div>'
            f'<p>{escape(cmpd[1])}</p></div>'
        )
    return _page(
        f'{_eyebrow("CHAPTER 3")}'
        f'{_head("Your Name Decoded")}'
        f'{_rule()}'
        f'<div class="verdict gold"><svg class="ic"><use href="#i-book"/></svg>'
        f'Namank {n["number"]} &middot; {escape(trait["trait"])}</div>'
        f'{_prose_block(text)}'
        f'{cmpd_html}',
        pno=4
    )


def _ch_lo_shu_grid(E: dict) -> str:
    ls = E["lo_shu"]
    layout = numerology.LO_SHU_LAYOUT
    counts = ls["counts"]
    cells = ''
    for row in layout:
        for digit in row:
            c = counts.get(digit, 0)
            if c == 0:
                cls, label = 'missing', '&ndash;'
            elif c > 1:
                cls, label = 'repeated', f'{digit}<span class="ls-count">&times;{c}</span>'
            else:
                cls, label = 'present', str(digit)
            cells += f'<div class="ls-cell {cls}">{label}</div>'
    present_str = ", ".join(str(d) for d in sorted(ls["present"]))
    missing_str = ", ".join(str(d) for d in sorted(ls["missing"])) or "None"
    repeated = {d: c for d, c in counts.items() if c > 1}
    repeated_str = ", ".join(f"{d}&times;{c}" for d, c in sorted(repeated.items())) or "None"
    return _page(
        f'{_eyebrow("CHAPTER 4")}'
        f'{_head("Lo Shu Grid")}'
        f'{_rule()}'
        f'<div class="ls-grid">{cells}</div>'
        f'<div class="sgrid">'
        f'<div class="scard"><div class="sl">Present</div><div class="sv">{present_str}</div></div>'
        f'<div class="scard"><div class="sl">Missing</div><div class="sv">{missing_str}</div></div>'
        f'<div class="scard"><div class="sl">Repeated</div><div class="sv">{repeated_str}</div></div>'
        f'<div class="scard"><div class="sl">Active planes</div>'
        f'<div class="sv">{len(ls["active_planes"])} of 6</div></div>'
        '</div>',
        pno=5
    )


def _ch_lo_shu_deep(E: dict, prose) -> str:
    ls = E["lo_shu"]
    text = prose("lo_shu_deep",
                 "Your Lo Shu Grid reveals which energies are naturally strong, "
                 "which are absent and where conscious effort will help you grow.")
    planes_html = ''
    for plane_name in ("mental", "emotional", "practical", "thought", "will", "action"):
        active = plane_name in ls["active_planes"]
        dot_cls = 'on' if active else 'off'
        desc = bank.lo_shu_plane_text(plane_name, active)
        planes_html += (
            f'<div class="plane-row">'
            f'<div class="plane-dot {dot_cls}"></div>'
            f'<div class="plane-name">{plane_name}</div>'
            f'<div class="plane-desc">{escape(desc)}</div>'
            '</div>'
        )
    return _page(
        f'{_eyebrow("CHAPTER 4 — CONTINUED")}'
        f'{_head("Lo Shu Deep Dive")}'
        f'{_rule()}'
        f'{_prose_block(text)}'
        f'{planes_html}',
        pno=6
    )


def _ch_lo_shu_numbers(E: dict) -> str:
    ls = E["lo_shu"]
    missing_html = ''
    for d in sorted(ls["missing"]):
        txt = bank.lo_shu_missing_text(d)
        missing_html += (
            f'<div class="pt warn"><div class="pi"><svg class="ic"><use href="#i-alert"/></svg></div>'
            f'<div class="tx"><b>Missing {d}</b>{escape(txt)}</div></div>'
        )
    repeated_html = ''
    for d, c in sorted(((d, ls["counts"][d]) for d in ls["repeated"]), key=lambda x: x[0]):
        txt = bank.lo_shu_repeated_text(d)
        repeated_html += (
            f'<div class="pt good"><div class="pi"><svg class="ic"><use href="#i-gem"/></svg></div>'
            f'<div class="tx"><b>{d} appears {c} times</b>{escape(txt)}</div></div>'
        )
    body = missing_html + repeated_html
    if not body:
        body = '<div class="lead">Your grid is evenly distributed with no missing or repeated numbers.</div>'
    return _page(
        f'{_eyebrow("CHAPTER 4 — CONTINUED")}'
        f'{_head("Grid Numbers")}'
        f'{_rule()}'
        f'<div class="pts">{body}</div>',
        pno=7
    )


def _ch_strengths(E: dict, prose) -> str:
    m_num = E["mulank"]["number"]
    b_num = E["bhagyank"]["number"]
    n_num = E["namank"]["number"]
    text = prose("strengths",
                 f"Your Mulank {m_num} gives you {bank.strength_text(m_num).lower()} "
                 f"Your Bhagyank {b_num} adds {bank.strength_text(b_num).lower()} "
                 f"And your Namank {n_num} brings {bank.strength_text(n_num).lower()}")
    return _page(
        f'{_eyebrow("CHAPTER 5")}'
        f'{_head("Strengths & Blind Spots")}'
        f'{_rule()}'
        f'{_prose_block(text)}'
        '<div class="pts">'
        f'<div class="pt good"><div class="pi"><svg class="ic"><use href="#i-check"/></svg></div>'
        f'<div class="tx"><b>Mulank {m_num} strength</b>{escape(bank.strength_text(m_num))}</div></div>'
        f'<div class="pt good"><div class="pi"><svg class="ic"><use href="#i-check"/></svg></div>'
        f'<div class="tx"><b>Bhagyank {b_num} strength</b>{escape(bank.strength_text(b_num))}</div></div>'
        f'<div class="pt good"><div class="pi"><svg class="ic"><use href="#i-check"/></svg></div>'
        f'<div class="tx"><b>Namank {n_num} strength</b>{escape(bank.strength_text(n_num))}</div></div>'
        '</div>',
        pno=8
    )


def _ch_career(E: dict, prose) -> str:
    m_num = E["mulank"]["number"]
    insight = bank.career_insight(m_num)
    text = prose("career", insight)
    return _page(
        f'{_eyebrow("CHAPTER 6")}'
        f'{_head("Career & Working Style")}'
        f'{_rule()}'
        f'<div class="verdict gold"><svg class="ic"><use href="#i-compass"/></svg>'
        f'Mulank {m_num} career personality</div>'
        f'{_prose_block(text)}',
        pno=9
    )


def _ch_wealth(E: dict, prose) -> str:
    text = prose("wealth",
                 "Your numbers point to a practical, grounded relationship with money. "
                 "Earning tends to follow the rhythm of your personal year cycle — "
                 "years 1 and 8 often bring the strongest financial momentum.")
    return _page(
        f'{_eyebrow("CHAPTER 7")}'
        f'{_head("Wealth & Money Patterns")}'
        f'{_rule()}'
        f'<div class="verdict gold"><svg class="ic"><use href="#i-coins"/></svg>'
        f'Financial profile</div>'
        f'{_prose_block(text)}',
        pno=10
    )


def _ch_relationships(E: dict, prose) -> str:
    text = prose("relationships",
                 "How you love and what you need in a partner is shaped by all three "
                 "of your core numbers working together. The Mulank sets the emotional "
                 "baseline, the Bhagyank shapes what you attract, and the Namank "
                 "colours how others first perceive you.")
    return _page(
        f'{_eyebrow("CHAPTER 8")}'
        f'{_head("Relationships & Bonds")}'
        f'{_rule()}'
        f'<div class="verdict gold"><svg class="ic"><use href="#i-people"/></svg>'
        f'Relationship patterns</div>'
        f'{_prose_block(text)}',
        pno=11
    )


def _ch_interplay(E: dict, prose) -> str:
    ip = E["interplay"]
    lbl = bank.interplay_label(ip["overall"])
    text = prose("interplay", lbl["text"])
    rels = ip["relations"]
    m_num = E["mulank"]["number"]
    b_num = E["bhagyank"]["number"]
    n_num = E["namank"]["number"]
    return _page(
        f'{_eyebrow("CHAPTER 9")}'
        f'{_head("Three-Number Interplay")}'
        f'{_rule()}'
        f'<div class="verdict gold">{escape(lbl["label"])}</div>'
        f'{_prose_block(text)}'
        '<div class="sgrid">'
        f'<div class="scard"><div class="sl">Mulank {m_num} &harr; Bhagyank {b_num}</div>'
        f'<div class="sv">{escape(rels["mulank_bhagyank"])}</div></div>'
        f'<div class="scard"><div class="sl">Mulank {m_num} &harr; Namank {n_num}</div>'
        f'<div class="sv">{escape(rels["mulank_namank"])}</div></div>'
        f'<div class="scard"><div class="sl">Bhagyank {b_num} &harr; Namank {n_num}</div>'
        f'<div class="sv">{escape(rels["bhagyank_namank"])}</div></div>'
        '</div>',
        pno=12
    )


def _ch_year_timeline(E: dict, prose, ref_year: int) -> list:
    cycle = E["personal_year_cycle"]
    intro = prose("year_timeline_intro",
                  "You are part of a nine-year cycle that repeats throughout your life. "
                  "Each year carries a different energy and purpose. Understanding where "
                  "you are in this cycle helps you work with the natural rhythm instead "
                  "of against it.")
    pages = []
    page1_cards = cycle[:3]
    page2_cards = cycle[3:6]
    page3_cards = cycle[6:9]
    for idx, chunk in enumerate([page1_cards, page2_cards, page3_cards]):
        if idx == 0:
            top = (f'{_eyebrow("CHAPTER 10")}'
                   f'{_head("9-Year Personal Timeline")}'
                   f'{_rule()}'
                   f'{_prose_block(intro)}')
        else:
            top = (f'{_eyebrow("CHAPTER 10 — CONTINUED")}'
                   f'{_head("Personal Timeline")}'
                   f'{_rule()}')
        rows = ''
        for entry in chunk:
            yr = entry["year"]
            num = entry["number"]
            theme = bank.year_theme(num)
            now_cls = ' now' if yr == ref_year else ''
            badge = f'<div class="yr-badge">Now</div>' if yr == ref_year else ''
            rows += (
                f'<div class="yr-card{now_cls}">'
                f'{badge}'
                f'<div class="yr-num">{num}</div>'
                f'<div class="yr-year">{yr}</div>'
                f'<div class="yr-theme">{escape(theme["theme"])}</div>'
                '</div>'
            )
        detail = ''
        for entry in chunk:
            yr = entry["year"]
            num = entry["number"]
            theme = bank.year_theme(num)
            detail += (
                f'<div class="pt"><div class="pi"><svg class="ic"><use href="#i-clock"/></svg></div>'
                f'<div class="tx"><b>{yr} &mdash; {escape(theme["theme"])}</b>'
                f'{escape(theme["text"])}<br><i>Focus: {escape(theme["focus"])}</i></div></div>'
            )
        pages.append(_page(
            f'{top}'
            f'<div class="yr-row">{rows}</div>'
            f'<div class="pts" style="margin-top:14px">{detail}</div>',
            pno=13 + idx
        ))
    return pages


def _ch_monthly_guide(E: dict, prose) -> list:
    months = E["personal_months"]                 # 12 months from the purchase month on
    first, last = (f'{calendar.month_name[e["month"]]} {e["year"]}' for e in (months[0], months[-1]))
    intro = prose("monthly_guide_intro",
                  f"Here is your month-by-month guide from {first} to {last}. Each month carries "
                  "its own theme — use it to plan, prepare and make the most of the "
                  "energy available.")
    pages = []
    chunks = [months[:6], months[6:]]
    for idx, chunk in enumerate(chunks):
        if idx == 0:
            top = (f'{_eyebrow("CHAPTER 11")}'
                   f'{_head("Your Next 12 Months")}'
                   f'{_rule()}'
                   f'{_prose_block(intro)}')
        else:
            top = (f'{_eyebrow("CHAPTER 11 — CONTINUED")}'
                   f'{_head("Your Next 12 Months")}'
                   f'{_rule()}')
        grid = ''
        for entry in chunk:
            mn = entry["month"]
            num = entry["number"]
            theme = bank.monthly_theme(num)
            grid += (
                f'<div class="mo-card">'
                f'<div class="mo-month">{_month_name(mn)} {entry["year"]}</div>'
                f'<div class="mo-num">{num}</div>'
                f'<div class="mo-theme">{escape(theme["theme"])}</div>'
                '</div>'
            )
        detail = ''
        for entry in chunk:
            mn = entry["month"]
            num = entry["number"]
            theme = bank.monthly_theme(num)
            detail += (
                f'<div class="pt"><div class="pi"><svg class="ic"><use href="#i-clock"/></svg></div>'
                f'<div class="tx"><b>{_month_name(mn)} {entry["year"]} &mdash; {escape(theme["theme"])}</b>'
                f'{escape(theme["text"])}</div></div>'
            )
        pages.append(_page(
            f'{top}'
            f'<div class="mo-grid">{grid}</div>'
            f'<div class="pts" style="margin-top:12px">{detail}</div>',
            pno=16 + idx
        ))
    return pages


def _ch_compounds(E: dict, prose) -> str:
    cn = E["compound_numbers"]
    text = prose("compounds",
                 "Behind every single-digit core number lies a compound — the multi-digit "
                 "total before the final reduction. Compound numbers add nuance and depth "
                 "to what the single digit tells you.")
    items = []
    for label, val in [("Mulank", cn["mulank"]), ("Bhagyank", cn["bhagyank"]), ("Namank", cn["namank"])]:
        if val is None:
            continue
        meaning = bank.compound_meaning(val)
        if meaning:
            items.append(
                f'<div class="cmpd-row">'
                f'<div class="cmpd-num">{val}</div>'
                f'<div class="cmpd-body"><div class="cmpd-title">{label} &mdash; {escape(meaning[0])}</div>'
                f'<div class="cmpd-text">{escape(meaning[1])}</div></div></div>'
            )
    compounds_html = ''.join(items) if items else '<div class="lead">No multi-digit compounds to interpret.</div>'
    return _page(
        f'{_eyebrow("CHAPTER 12")}'
        f'{_head("Compound Numbers")}'
        f'{_rule()}'
        f'{_prose_block(text)}'
        f'{compounds_html}',
        pno=18
    )


def _ch_growth(E: dict, prose) -> str:
    text = prose("growth",
                 "Your numbers suggest a clear growth path: lean into the strengths "
                 "your core numbers give you, build deliberately in the areas your "
                 "Lo Shu Grid marks as missing, and use the rhythm of your personal "
                 "year cycle to time your biggest moves.")
    return _page(
        f'{_eyebrow("CHAPTER 13")}'
        f'{_head("Personal Growth Blueprint")}'
        f'{_rule()}'
        f'<div class="verdict green"><svg class="ic"><use href="#i-trend"/></svg>'
        f'Your growth path</div>'
        f'{_prose_block(text)}',
        pno=19
    )


def _ch_quick_ref(E: dict) -> str:
    m = E["mulank"]
    b = E["bhagyank"]
    n = E["namank"]
    ls = E["lo_shu"]
    ip = E["interplay"]
    arch = bank.archetype(m["number"])
    lbl = bank.interplay_label(ip["overall"])
    rows = [
        ("Mulank (Birth Day)", f'{m["number"]} &middot; {PLANETS[m["number"]]}'),
        ("Bhagyank (Life Path)", f'{b["number"]} &middot; {PLANETS[b["number"]]}'),
        ("Namank (Name Number)", f'{n["number"]} &middot; {PLANETS[n["number"]]}'),
        ("Archetype", escape(arch["name"])),
        ("Lo Shu present", ", ".join(str(d) for d in sorted(ls["present"]))),
        ("Lo Shu missing", ", ".join(str(d) for d in sorted(ls["missing"])) or "None"),
        ("Active planes", f'{len(ls["active_planes"])} of 6'),
        ("Interplay", escape(lbl["label"])),
    ]
    tbody = ''.join(f'<tr><td>{label}</td><td>{val}</td></tr>' for label, val in rows)
    return _page(
        f'{_eyebrow("CHAPTER 14")}'
        f'{_head("Quick Reference")}'
        f'{_rule()}'
        f'<table class="ref-table"><thead><tr><th>Parameter</th><th>Value</th></tr></thead>'
        f'<tbody>{tbody}</tbody></table>',
        pno=20
    )


def _ch_closing(E: dict, name: str, prose) -> str:
    first = _first(name)
    text = prose("closing_note",
                 f"Thank you for reading your Complete Numerology Blueprint, {first}. "
                 "These numbers are a map, not a verdict. They show your natural "
                 "tendencies and the energies available to you — what you do with them "
                 "is always your choice. We wish you clarity, courage and good timing.")
    return _page(
        f'{_head("A Note for You")}'
        f'{_rule()}'
        f'{_prose_block(text)}'
        '<div style="margin-top:24px;font-family:var(--sans);font-size:11px;color:var(--faint)">'
        'AxtroShastra &middot; Calculated, not opinion</div>',
        cls='sand',
        pno=21
    )


# ------------------------------------------------------------------ assembly

def build_report(day: int, month: int, year: int, name: str,
                 today=None, narrative: dict = None) -> dict:
    """Build the complete 15-chapter paid report HTML.

    Returns {"html": str, "pages": int}. The `narrative` dict (from
    narrative.generate_narrative) provides LLM prose; when absent or empty,
    every section falls back to blueprint_bank.py deterministic text.
    """
    E = numerology.compute_numerology_blueprint(day, month, year, name, today=today)
    payload = dict(E)
    if narrative:
        payload["narrative"] = narrative

    ref_year = (today or numerology.date.today()).year

    def prose(key, fallback=""):
        return narr(payload, key) or fallback

    pages = []
    pages.append(_cover(E, name))                           # cover
    pages.append(_ch_core_numbers(E, name, prose))          # ch 1
    pages.append(_ch_personality(E, prose))                  # ch 2
    pages.append(_ch_name_decoded(E, prose))                 # ch 3
    pages.append(_ch_lo_shu_grid(E))                         # ch 4a
    pages.append(_ch_lo_shu_deep(E, prose))                  # ch 4b
    pages.append(_ch_lo_shu_numbers(E))                      # ch 4c
    pages.append(_ch_strengths(E, prose))                    # ch 5
    pages.append(_ch_career(E, prose))                       # ch 6
    pages.append(_ch_wealth(E, prose))                       # ch 7
    pages.append(_ch_relationships(E, prose))                # ch 8
    pages.append(_ch_interplay(E, prose))                    # ch 9
    pages.extend(_ch_year_timeline(E, prose, ref_year))      # ch 10 (3 pages)
    pages.extend(_ch_monthly_guide(E, prose))      # ch 11 (2 pages)
    pages.append(_ch_compounds(E, prose))                    # ch 12
    pages.append(_ch_growth(E, prose))                       # ch 13
    pages.append(_ch_quick_ref(E))                           # ch 14
    pages.append(_ch_closing(E, name, prose))                # ch 15

    body = '\n'.join(pages)
    html = (
        '<!DOCTYPE html><html lang="en"><head>'
        '<meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="robots" content="noindex,nofollow">'
        '<meta name="referrer" content="no-referrer">'
        f'<title>Numerology Blueprint</title>'
        f'{FONT_LINKS}'
        f'<style>{_VYAPAR_CSS}{_EXTRA_CSS}</style>\n'
        f'</head><body>\n'
        f'{_VYAPAR_DEFS}'
        f'{body}'
        f'{_FIT_JS}'
        '</body></html>'
    )
    return {"html": html, "pages": len(pages)}
