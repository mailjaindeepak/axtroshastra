"""Complete Numerology Blueprint — free preview renderer.

Six visual pages with eight logical sections (A-H). Pages 1-4 carry real
personalised data from compute_numerology_blueprint() and blueprint_bank.py.
Pages 5-6 are conversion-focused: chapter teasers (real titles, locked
content) and the purchase CTA. No LLM — every preview value is deterministic.

All number pairs are eligible for the Blueprint product (the paid report is
LLM-generated for any combination). The old registry-based eligibility gate
no longer applies: it was needed when each pair required human-written text.

Public entry point: build_preview(). PDF bytes: render_pdf(html).
"""
import html as _html
import random
import re

import blueprint_bank as bank
import mulank_pricing
import numerology
from numerology_preview_theme import THEME_CSS, THEME_DEFS

MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]

# ---- approved wording ----
DISC_SHORT = ("Numerology is a belief system, not a science. Readings follow "
              "contemporary writing, for reflection only.")
DISC_LONG = ("Numerology is a belief system, not a science. These readings "
             "follow contemporary numerology writing and are offered for "
             "reflection, not prediction.")
CTA_HEAD = "Your Numbers Are Just the Beginning."
CTA_COPY = ("You have seen your core numbers, your personality archetype and "
            "a glimpse of what your Lo Shu Grid reveals. Your complete report "
            "goes deeper — personality, career, wealth, relationships, a full "
            "9-year timeline and a personal growth blueprint, all generated "
            "specifically for your numbers.")
_PRICE_TXT = "₹%d" % (mulank_pricing.MULANK_PRICE_PAISE // 100)
CTA1 = "Unlock My Complete Blueprint — " + _PRICE_TXT
CTA2 = CTA1
CTA_BAR = "Unlock My Full Report"
CTA_PREORDER_SHORT = "Pre-order My Report"
CTA_PREORDER = "Pre-order My Report for " + _PRICE_TXT

W_3A = "Some numerology writers retain 11 and 22 as special numbers; this report reduces them to single digits, so other readings may differ."
W_3B = "Contemporary Indian numerology writing reads Mulank as how you go about things and Bhagyank as your direction. Neither is ranked here."
W_4C = "Read together, Mulank {m} sets how you go about things and Bhagyank {b} sets where you are headed."
W_4H = "Your Mulank and Bhagyank are both {m}, linked with {X}."
W_PLANETS = "Planet links follow the scheme used in Indian numerology; some writers assign 4 and 7 differently."
Q_REFLECT = "Think of a goal you are working toward at the moment. How are you going about it, and how does that sit with where you hope to end up?"

FONT_LINKS = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">\n'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'
    '<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,400;9..144,500;9..144,600'
    '&family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">\n')

FOOT = '<div class="pv-foot">Axtroshastra &middot; Free preview</div></section>'


# ------------------------------------------------------------------ utilities
def passes_master(E):
    return any(x in (11, 22) for k in ("mulank", "bhagyank") for x in E[k]["working"][:-1])


def esc(s) -> str:
    return _html.escape(str(s), quote=True)


def fine(t=DISC_SHORT) -> str:
    return f'<p class="fine" style="text-align:center;margin-top:14px">{t}</p>'


def lock(px, extra="") -> str:
    return (f'<svg width="{px}" height="{px}" viewBox="0 0 24 24" fill="none" '
            f'stroke="currentColor" stroke-width="2" stroke-linecap="round" '
            f'style="color:var(--gold);flex:0 0 auto{extra}">'
            '<rect x="4.5" y="10.5" width="15" height="10" rx="2.2"/>'
            '<path d="M8 10.5V7a4 4 0 0 1 8 0v3.5"/></svg>')


def inr(paise: int) -> str:
    rupees, rem = divmod(int(paise), 100)
    return f"₹{rupees:,}" + (f".{rem:02d}" if rem else "")


def clean_name(raw) -> str:
    name = re.sub(r"[\x00-\x1f\x7f]", " ", str(raw or ""))
    name = re.sub(r"\s+", " ", name).strip()
    if not name or len(name) > 80:
        raise ValueError("name must be 1 to 80 characters")
    return name


def _cta_attrs(cta_url):
    if cta_url is None:
        return None
    if not (cta_url.startswith("https://") or
            (cta_url.startswith("/") and not cta_url.startswith("//"))):
        raise ValueError("cta_url must be an https URL or a site-relative path")
    return esc(cta_url)


def cta_button(label: str, cta_url, extra_style="", action="checkout") -> str:
    href = _cta_attrs(cta_url)
    st = f' style="{extra_style}"' if extra_style else ""
    if href:
        return (f'<a class="pv-cta wide" data-action="{action}" '
                f'href="{href}"{st}>{label}</a>')
    return (f'<button type="button" class="pv-cta wide" '
            f'data-action="{action}"{st}>{label}</button>')


# ------------------------------------------------------------------ synthetic blur for locked sections
_CONS, _VOW = "bdgjkpvxz", "aeiou"


def _syn(seed, n):
    rng = random.Random(seed * 7919 + 13)
    return " ".join(
        "".join(rng.choice(_CONS) + rng.choice(_VOW)
                for _ in range(rng.choice((2, 3)))) + rng.choice(("", "", "x", "z"))
        for _ in range(n))


def _veil(seed, n, size=11.5):
    return (
        '<span aria-hidden="true" style="position:relative;display:block">'
        '<span class="blurval" style="display:block;filter:blur(3.2px);'
        f'-webkit-filter:blur(3.2px);font-size:{size}px;line-height:1.4">'
        f'{_syn(seed, n)}</span>'
        '<i style="position:absolute;left:-3px;right:-3px;top:-2px;bottom:-2px;'
        'background:linear-gradient(180deg,rgba(247,241,228,.10),rgba(247,241,228,.42));'
        'pointer-events:none"></i></span>')


# ------------------------------------------------------------------ working-string formatters
def _steps(w):
    return [" + ".join(str(w[i])) + f" = {w[i + 1]}" for i in range(len(w) - 1)]


def dob_text(E):
    y, m, d = (int(x) for x in E["meta"]["dob"].split("-"))
    return f"{d} {MONTHS[m - 1]} {y}"


def mulank_working_html(E):
    w, day = E["mulank"]["working"], int(E["meta"]["dob"][8:10])
    if len(w) == 1:
        return f"Day {day} → <b>{w[0]}</b>"
    st = _steps(w)
    st[-1] = st[-1].rsplit("=", 1)[0] + f"= <b>{w[-1]}</b>"
    return f"Day {day} → " + " → ".join(st)


def bhagyank_working_html(E):
    w = E["bhagyank"]["working"]
    y, m, d = E["meta"]["dob"].split("-")
    digit_sum = "+".join(d + m + y) + f" = {w[0]}"
    if len(w) == 1:
        return f"{d}·{m}·{y} → <b>{w[0]}</b>"
    st = _steps(w)
    st[-1] = st[-1].rsplit("=", 1)[0] + f"= <b>{w[-1]}</b>"
    return f"{d}·{m}·{y} → {digit_sum} → " + " → ".join(st)


def namank_working_html(E):
    nk = E["namank"]
    total = nk["total"]
    w = nk["working"]
    if len(w) == 1:
        return f"Total = <b>{w[0]}</b>"
    st = _steps(w)
    st[-1] = st[-1].rsplit("=", 1)[0] + f"= <b>{w[-1]}</b>"
    return f"Total {total} → " + " → ".join(st)


# ------------------------------------------------------------------ page 1: core numbers (section A)
def page_core_numbers(E, name):
    M, B, N = E["mulank"], E["bhagyank"], E["namank"]
    return f'''<section class="page"><div class="col">
  <div class="eyebrow">Free preview &middot; Your core numbers</div>
  <h2 class="head">Your Numerology Blueprint</h2><div class="rule"></div>
  <div class="verdict gold" style="margin-top:10px;padding:9px 18px">
    <div class="vl">Prepared for</div>
    <div class="vt" style="font-size:20px;font-weight:600;margin-top:2px;overflow-wrap:anywhere" data-slot="name">{esc(name)}</div>
    <div style="font-size:13px;color:var(--muted);margin-top:2px">Born {dob_text(E)}</div>
  </div>
  <div class="numgrid">
    <div class="numcard">
      <div class="nc-label">Mulank</div>
      <div class="nc-num">{M["number"]}</div>
      <div class="nc-planet">{M["planet"]}</div>
      <div class="nc-role">How you go about things</div>
      <div class="nc-work">{mulank_working_html(E)}</div>
    </div>
    <div class="numcard">
      <div class="nc-label">Bhagyank</div>
      <div class="nc-num">{B["number"]}</div>
      <div class="nc-planet">{B["planet"]}</div>
      <div class="nc-role">Where you are headed</div>
      <div class="nc-work">{bhagyank_working_html(E)}</div>
    </div>
    <div class="numcard full">
      <div class="nc-label">Namank <span class="nc-sub">(Name Number)</span></div>
      <div class="nc-num">{N["number"]}</div>
      <div class="nc-planet">{N["planet"]}</div>
      <div class="nc-role">How the world perceives you</div>
      <div class="nc-work">{namank_working_html(E)}</div>
    </div>
  </div>
  {fine()}
</div>{FOOT}'''


# ------------------------------------------------------------------ page 2: personality (sections B + C)
def page_personality(E):
    m_num = E["mulank"]["number"]
    b_num = E["bhagyank"]["number"]
    arch = bank.archetype(m_num)
    strength = bank.strength_text(b_num)
    return f'''<section class="page"><div class="col">
  <div class="eyebrow">Your personality</div>
  <h2 class="head">{esc(arch["name"])}</h2><div class="rule"></div>
  <p class="arch-tag">{esc(arch["tagline"])}</p>
  <p class="arch-body">{esc(arch["preview"])}</p>
  <div class="strength-box">
    <div class="sb-head">A hidden strength (Bhagyank {b_num})</div>
    <p class="sb-text">{esc(strength)}</p>
  </div>
  {fine()}
</div>{FOOT}'''


# ------------------------------------------------------------------ page 3: Lo Shu grid (section D)
def _lo_shu_cell(digit, count, m_num, b_num, nk_num):
    tags = []
    if digit == m_num:
        tags.append("M")
    if digit == b_num:
        tags.append("B")
    if digit == nk_num:
        tags.append("N")
    tag_html = f'<i class="ls-tag">{"+".join(tags)}</i>' if tags else ""

    if count == 0:
        cls = "ls-cell empty"
        count_html = ""
    elif count == 1:
        cls = "ls-cell"
        count_html = ""
    else:
        cls = "ls-cell multi"
        count_html = f'<span class="ls-count">×{count}</span>'

    return f'<div class="{cls}"><b>{digit}</b>{count_html}{tag_html}</div>'


def page_lo_shu(E):
    ls = E["lo_shu"]
    m_num = E["mulank"]["number"]
    b_num = E["bhagyank"]["number"]
    nk_num = E["namank"]["number"]
    layout = numerology.LO_SHU_LAYOUT

    cells = ""
    for r in range(3):
        for c in range(3):
            d = layout[r][c]
            cells += _lo_shu_cell(d, ls["counts"][d], m_num, b_num, nk_num)

    present = ", ".join(str(d) for d in ls["present"])
    missing = ", ".join(str(d) for d in ls["missing"]) or "None"
    repeated = ", ".join(f'{d}×{c}' for d, c in sorted(ls["repeated"].items()))
    n_active = len(ls["active_planes"])

    return f'''<section class="page"><div class="col">
  <div class="eyebrow">Your Lo Shu Grid</div>
  <h2 class="head">The Numbers in Your Date</h2><div class="rule"></div>
  <p class="lede-c" style="margin-top:8px">Your date of birth mapped onto the ancient Lo Shu magic square. Each digit&rsquo;s presence, absence or repetition reveals a different facet.</p>
  <div class="ls-grid">{cells}</div>
  <div class="ls-summary">
    <div class="ls-row"><span class="ls-label">Present</span><span class="ls-val">{present}</span></div>
    <div class="ls-row"><span class="ls-label">Missing</span><span class="ls-val">{missing}</span></div>
    {"<div class='ls-row'><span class='ls-label'>Repeated</span><span class='ls-val'>" + repeated + "</span></div>" if repeated else ""}
    <div class="ls-row"><span class="ls-label">Active planes</span><span class="ls-val">{n_active} of 6</span></div>
  </div>
  <div class="callout" style="margin-top:12px">
    <div class="ch">What do the gaps mean?</div>
    <p>Missing numbers point to growth areas. Repeated numbers amplify specific traits. Your complete report maps all six planes and interprets every gap and cluster.</p>
  </div>
  {fine()}
</div>{FOOT}'''


# ------------------------------------------------------------------ page 4: career + lifecycle (sections E + F)
def page_forward_look(E):
    m_num = E["mulank"]["number"]
    career = bank.career_insight(m_num)
    cycle = E["personal_year_cycle"][:3]

    year_cards = ""
    for i, py in enumerate(cycle):
        yr = py["year"]
        num = py["number"]
        theme = bank.year_theme(num)
        cls = "yr-card current" if i == 0 else "yr-card"
        badge = '<span class="yr-now">Now</span>' if i == 0 else ""
        year_cards += (
            f'<div class="{cls}">'
            f'<div class="yr-year">{yr}{badge}</div>'
            f'<div class="yr-num">{num}</div>'
            f'<div class="yr-theme">{esc(theme["theme"])}</div>'
            f'</div>')

    overall = E["interplay"]["overall"]
    ip_label = bank.interplay_label(overall)

    return f'''<section class="page"><div class="col">
  <div class="eyebrow">Career &amp; life cycle</div>
  <h2 class="head">Looking Ahead</h2><div class="rule"></div>
  <div class="career-box">
    <div class="cb-head">Career personality (Mulank {m_num})</div>
    <p class="cb-text">{esc(career)}</p>
  </div>
  <div class="exlabel" style="width:100%;text-align:left;margin-top:18px">Your 3-year snapshot</div>
  <div class="yr-row">{year_cards}</div>
  <div class="callout" style="margin-top:12px">
    <div class="ch">Your three numbers together: {esc(ip_label["label"])}</div>
    <p>{esc(ip_label["text"])}</p>
  </div>
  <p style="font-size:12px;color:var(--muted);margin-top:8px;text-align:center">Your complete report covers the full 9-year cycle, 12 monthly themes and a detailed interplay analysis.</p>
  {fine()}
</div>{FOOT}'''


# ------------------------------------------------------------------ page 5: locked chapters (section G)
def page_locked_chapters():
    teasers = bank.CHAPTER_TEASERS
    cards = ""
    for i, ch in enumerate(teasers):
        cards += (
            f'<div class="chap-card">'
            f'<div class="chap-head">{lock(16)}<b>{esc(ch["title"])}</b></div>'
            f'<p class="chap-teaser">{esc(ch["teaser"])}</p>'
            f'{_veil(500 + i, 4, 10.5)}'
            f'</div>')
    return f'''<section class="page roomy"><div class="col">
  <div class="eyebrow">Inside your complete report</div>
  <h2 class="head">10 Chapters, Written for You</h2><div class="rule"></div>
  <p class="lede-c" style="margin-top:8px">Each chapter is generated specifically for your numbers — not a generic template.</p>
  <div class="chap-list">{cards}</div>
  {fine()}
</div>{FOOT}'''


# ------------------------------------------------------------------ page 6: CTA (section H)
def _render_cta_visual():
    return '''<div class="stackvis" aria-hidden="true">
    <div class="mc mc3"></div><div class="mc mc2"></div>
    <div class="mc mc1"><div class="mcc"></div><div class="mcl"><u style="width:62%"></u><u style="width:44%"></u></div><div class="mcring"></div><div class="mcl m2"><u style="width:88%"></u><u style="width:74%"></u><u style="width:80%"></u><u style="width:52%"></u></div></div>
    <div class="mclock">''' + lock(16) + '''</div>
  </div>'''


def page_cta(cta_url=None):
    list_p = mulank_pricing.MULANK_LIST_PRICE_PAISE
    price = mulank_pricing.MULANK_PRICE_PAISE
    save, was = "", ""
    if mulank_pricing.show_list_price():
        save = f'<div class="psave">You save {inr(list_p - price)}</div>'
        was = f'<s class="was"><span class="sr">Regular price </span>{inr(list_p)}</s>'
    return f'''<section class="page"><div class="col">
  <div class="eyebrow">Your complete report</div>
  <h2 class="head">{CTA_HEAD}</h2><div class="rule"></div>
  <p class="lede-c" style="margin-top:12px;font-size:15.5px;line-height:1.5">{CTA_COPY}</p>
  {_render_cta_visual()}
  <div class="pricebox"><div class="pl">Complete Numerology Blueprint</div>
    <div class="pp2">{was}<span class="now"><span class="sr">Now </span>{inr(price)}</span></div>{save}</div>
  {cta_button(CTA1, cta_url, "margin-top:12px")}
  {fine(DISC_LONG)}
</div>{FOOT}'''


# ------------------------------------------------------------------ document CSS + wrapper
EXTRA_CSS = """
/* ---- Blueprint preview components ---- */
.pv-foot{position:absolute;bottom:30px;left:0;right:0;text-align:center;font-family:var(--sans);font-size:9.5px;font-weight:700;letter-spacing:.16em;text-transform:uppercase;color:var(--gold-t,#8A6420);z-index:3;pointer-events:none}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.pv-cta.wide{width:100%;text-align:center;line-height:1.25;padding:14px 18px;text-decoration:none;cursor:pointer}
@media print{.pv-cta{display:inline-flex!important}}

/* -- number cards (page 1) -- */
.numgrid{width:100%;margin-top:12px;display:grid;grid-template-columns:1fr 1fr;gap:9px}
.numcard{background:var(--box-fill);border:1px solid var(--box-line);border-radius:12px;padding:11px 12px;text-align:center}
.numcard.full{grid-column:1/3}
.nc-label{font-size:10.5px;letter-spacing:.12em;text-transform:uppercase;color:var(--muted);font-weight:600}
.nc-label .nc-sub{letter-spacing:0;text-transform:none;font-weight:400}
.nc-num{font-family:var(--serif);font-size:42px;font-weight:600;color:var(--gold2);line-height:1.1;margin-top:2px}
.numcard.full .nc-num{font-size:36px}
.nc-planet{font-size:12.5px;font-weight:700;color:var(--ink);margin-top:2px}
.nc-role{font-family:var(--serif);font-size:13px;color:var(--muted);margin-top:4px;line-height:1.3}
.nc-work{font-size:11px;color:var(--faint,var(--muted));margin-top:5px;line-height:1.4}

/* -- personality (page 2) -- */
.arch-tag{font-family:var(--serif);font-size:16px;font-style:italic;color:var(--gold);margin-top:10px;line-height:1.35}
.arch-body{font-family:var(--serif);font-size:15px;color:var(--body);margin-top:12px;line-height:1.6;text-align:left}
.strength-box{width:100%;margin-top:18px;background:linear-gradient(155deg,#FBF4E7,#F6E9CB);border:1px solid var(--gold);border-radius:13px;padding:14px 16px;text-align:left}
.sb-head{font-size:11px;letter-spacing:.12em;text-transform:uppercase;color:var(--gold-t,#8A6420);font-weight:700;margin-bottom:6px}
.sb-text{font-family:var(--serif);font-size:14.5px;color:var(--ink);line-height:1.55}

/* -- Lo Shu grid (page 3) -- */
.ls-grid{width:100%;max-width:280px;margin:16px auto 0;display:grid;grid-template-columns:repeat(3,1fr);gap:6px}
.ls-cell{background:linear-gradient(155deg,#FBF4E7,#F6E9CB);border:1.5px solid var(--gold);border-radius:11px;padding:10px 6px 8px;text-align:center;position:relative;min-height:72px;display:flex;flex-direction:column;align-items:center;justify-content:center}
.ls-cell.empty{background:var(--box-fill);border-color:var(--box-line);opacity:.55}
.ls-cell.multi{box-shadow:0 0 0 2px rgba(185,134,46,.22)}
.ls-cell b{font-family:var(--serif);font-size:26px;font-weight:600;color:var(--ink);line-height:1}
.ls-cell.empty b{color:var(--muted);font-weight:400}
.ls-count{font-size:11px;font-weight:700;color:var(--gold);margin-top:2px}
.ls-tag{font-style:normal;font-size:9px;letter-spacing:.06em;font-weight:700;color:var(--terra);margin-top:3px}
.ls-summary{width:100%;margin-top:14px;display:flex;flex-direction:column;gap:5px}
.ls-row{display:flex;justify-content:space-between;padding:4px 0;border-bottom:1px solid var(--line)}
.ls-label{font-size:12px;font-weight:600;color:var(--muted)}
.ls-val{font-size:12px;color:var(--ink);font-weight:500}

/* -- career + lifecycle (page 4) -- */
.career-box{width:100%;margin-top:12px;background:var(--box-fill);border:1px solid var(--box-line);border-radius:13px;padding:14px 16px;text-align:left}
.cb-head{font-size:11px;letter-spacing:.12em;text-transform:uppercase;color:var(--muted);font-weight:600;margin-bottom:6px}
.cb-text{font-family:var(--serif);font-size:14.5px;color:var(--ink);line-height:1.55}
.yr-row{width:100%;margin-top:10px;display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
.yr-card{background:var(--box-fill);border:1px solid var(--box-line);border-radius:12px;padding:11px 8px;text-align:center}
.yr-card.current{background:linear-gradient(155deg,#FBF4E7,#F6E9CB);border-color:var(--gold)}
.yr-year{font-size:12px;font-weight:700;color:var(--muted);display:flex;align-items:center;justify-content:center;gap:5px}
.yr-now{font-size:9px;letter-spacing:.08em;text-transform:uppercase;background:var(--gold);color:#fff;padding:1px 5px;border-radius:3px}
.yr-num{font-family:var(--serif);font-size:34px;font-weight:600;color:var(--gold2);line-height:1.1;margin-top:4px}
.yr-theme{font-size:11.5px;color:var(--ink);font-weight:500;margin-top:4px;line-height:1.25}
.exlabel{font-size:11px;letter-spacing:.12em;text-transform:uppercase;color:var(--muted);font-weight:600}

/* -- locked chapters (page 5) -- */
.chap-list{width:100%;margin-top:10px;display:flex;flex-direction:column;gap:7px}
.chap-card{background:var(--box-fill);border:1px solid var(--box-line);border-radius:11px;padding:10px 13px 9px;text-align:left}
.chap-head{display:flex;gap:8px;align-items:center}
.chap-head b{font-family:var(--serif);font-size:14px;color:var(--ink);font-weight:600;flex:1;line-height:1.25}
.chap-teaser{font-size:12px;color:var(--muted);line-height:1.4;margin-top:4px}
/* PDF only: a print page is a fixed 830px with overflow hidden, and ten chapter cards were taller than that, so the heading
   and the last chapter were cut off. The blurred placeholder lines are dropped in print and the cards sit closer. */
@media print{
  .page.roomy{padding:26px 30px 44px}
  .page.roomy .col{zoom:.82}
  .page.roomy .blurval,.page.roomy .blurval+i{display:none!important}
  .page.roomy .chap-list{gap:6px}
  .page.roomy .chap-card{padding:7px 12px}
  .page.roomy .chap-teaser{margin-top:2px;line-height:1.35}
}

/* -- CTA (page 6) -- */
.stackvis{position:relative;width:100%;height:178px;margin-top:14px}
.stackvis .mc{position:absolute;left:50%;top:6px;width:122px;height:164px;margin-left:-61px;border-radius:9px;background:var(--cream);border:1px solid #E1D3B3;box-shadow:0 6px 16px rgba(48,34,14,.14)}
.stackvis .mc3{transform:translateX(-62px) rotate(-8deg);background:#F4EBD7}
.stackvis .mc2{transform:translateX(62px) rotate(8deg);background:#F4EBD7}
.stackvis .mc1{z-index:2;padding:14px 12px;display:flex;flex-direction:column;align-items:center;gap:9px;background:linear-gradient(160deg,#FBF4E7,#F3E6C8);border-color:var(--gold2)}
.stackvis .mcc{width:34px;height:2px;background:var(--gold);opacity:.7;border-radius:2px}
.mcl{width:100%;display:flex;flex-direction:column;align-items:center;gap:5px}.mcl.m2{align-items:flex-start;margin-top:4px}
.mcl u{display:block;height:5px;border-radius:3px;background:rgba(185,134,46,.38);text-decoration:none}
.stackvis .mcring{width:38px;height:38px;border-radius:50%;border:2px solid var(--gold2);box-shadow:0 0 0 4px rgba(201,163,78,.16)}
.stackvis .mclock{position:absolute;z-index:3;left:50%;top:150px;margin-left:-14px;width:28px;height:28px;border-radius:50%;background:var(--card);border:1px solid var(--gold2);display:flex;align-items:center;justify-content:center;box-shadow:0 3px 8px rgba(48,34,14,.18)}
.pricebox{width:100%;margin-top:14px;background:var(--box-fill);border:1px solid #EBDFC4;border-radius:14px;padding:12px 16px;text-align:center}
.pricebox .pl{font-size:11px;letter-spacing:.14em;text-transform:uppercase;color:var(--gold-t,#8A6420);font-weight:700}
.pricebox .pp2{display:flex;align-items:baseline;justify-content:center;gap:14px;margin-top:2px}
.pricebox .was{font-family:var(--serif);font-size:22px;color:var(--muted);text-decoration:line-through;text-decoration-thickness:1.5px}
.pricebox .now{font-family:var(--serif);font-size:40px;font-weight:600;color:var(--ink);line-height:1.15;letter-spacing:.01em}
.pricebox .psave{font-size:12px;font-weight:700;color:var(--green);margin-top:2px}
"""


def _document(pages: list) -> str:
    return ('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
            '<meta name="robots" content="noindex,nofollow">\n'
            '<meta name="referrer" content="no-referrer">\n'
            '<title>Your Numerology Blueprint — Free Preview</title>\n'
            + FONT_LINKS
            + "<style>\n" + THEME_CSS + EXTRA_CSS + "</style>\n</head>\n<body>\n"
            + THEME_DEFS + "\n"
            + "\n\n".join(pages) + "\n</body>\n</html>\n")


# ------------------------------------------------------------------ public API
def build_preview(day, month, year, name, *, today=None, cta_url=None,
                  waitlist_consent_text="", registry=None, preorder=None,
                  refund_href=None) -> dict:
    """Compute numbers, build the six-page blueprint preview.

    All number pairs are eligible (the paid report is LLM-generated).
    The registry/preorder/waitlist params are accepted for route
    compatibility but do not gate the new blueprint product.

    Raises numerology.NumerologyInputError for a bad DOB and ValueError
    for a bad name or cta_url. Gender is deliberately not a parameter.

    Returns {"html", "eligible", "pair_key", "content_version", "pages"}.
    """
    nm = clean_name(name)
    E = numerology.compute_numerology_blueprint(day, month, year, nm, today=today)
    pages = [
        page_core_numbers(E, nm),
        page_personality(E),
        page_lo_shu(E),
        page_forward_look(E),
        page_locked_chapters(),
        page_cta(cta_url),
    ]
    return {
        "html": _document(pages),
        "eligible": True,
        "preorder": False,
        "pair_key": E["pair_key"],
        "content_version": "blueprint_v1",
        "pages": len(pages),
    }


def render_pdf(html: str):
    """PDF bytes through the shared headless-Chrome helper, or None if Chrome is unavailable."""
    import pdfgen
    return pdfgen.generate(html)
