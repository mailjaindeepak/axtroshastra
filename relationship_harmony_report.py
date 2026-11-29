"""Relationship Harmony Vastu Report: the paid 16-card report (one card per page, 430x830, printed to 323x623 pt).

Spec: docs/relationship-harmony-vastu-spec.md. Visual design: the owner-approved mock
docs/mockups/relationship-harmony-vastu-report-mock.html; the shared theme (_VYAPAR_CSS and _VYAPAR_DEFS in report_view.py)
is reused as is, with a small supplement for the few mock-only classes (same tokens, no new design system).

Every page is built from the buyer's OWN saved answers (payload meta: name, partner_name, dob, partner_dob, bed_direction,
bed_flexibility). All content comes from relationship_harmony_vastu.report_content(meta); nothing about a sample couple
is baked in here (CLAUDE.md section 22). Every working-default rule table is PENDING owner approval (see the spec).
"""
import math
from datetime import datetime
from html import escape

import relationship_harmony_vastu as rh
from report_view import _VYAPAR_CSS, _VYAPAR_DEFS

TOTAL = 16
DIRN = {"N": 0, "NE": 45, "E": 90, "SE": 135, "S": 180, "SW": 225, "W": 270, "NW": 315}

# supplement for the mock-only classes (tokens come from the shared theme); print rules as in the mock
_RH_CSS = """
.remember{width:100%;margin-top:18px;border-top:1px solid var(--gold);padding-top:11px;text-align:center;font-family:var(--serif);font-style:italic;font-size:15px;line-height:1.4;color:var(--ink)}
.remember b{display:block;font-family:var(--sans);font-style:normal;font-size:9.5px;letter-spacing:.2em;text-transform:uppercase;color:var(--gold);margin-bottom:3px}
.rh-title{font-family:var(--serif);font-weight:600;font-size:clamp(34px,9vw,44px);line-height:1.02;color:var(--ink);margin-top:20px;letter-spacing:-.015em}
.rh-sub{font-family:var(--serif);font-style:italic;font-size:17px;color:var(--gold);font-weight:600;margin-top:14px;line-height:1.35}
.rh-line{width:60px;height:1px;background:var(--gold);opacity:.5;margin:20px 0 14px}
.rh-names{font-family:var(--serif);font-weight:600;font-size:21px;color:var(--ink);letter-spacing:.01em;overflow-wrap:anywhere;max-width:100%}
.rh-born{font-size:14px;color:var(--body);margin-top:4px}
h2.head,.remember{overflow-wrap:anywhere;max-width:100%}
.rh-lede{overflow-wrap:anywhere;font-family:var(--serif);font-size:15.5px;color:var(--muted);margin-top:10px;line-height:1.5;width:100%;text-align:left}
.rh-subtit{font-size:11.5px;color:var(--muted);text-align:center;width:100%;margin-top:4px;font-style:italic}
.rh-fine{font-size:11px;color:var(--faint);line-height:1.6;text-align:center;margin-top:12px}
.rh-blocks{width:100%;margin-top:14px;display:flex;flex-direction:column;gap:11px;text-align:left}
.rh-blk{border-radius:12px;padding:13px 15px;border:1px solid var(--box-line)}
.rh-blk .bh{font-family:var(--sans);font-weight:700;font-size:10.5px;letter-spacing:.14em;text-transform:uppercase;margin-bottom:4px}
.rh-blk .bb{font-family:var(--serif);font-size:14.5px;color:var(--ink)}
.rh-blk.stop{background:var(--terra-bg)} .rh-blk.stop .bh{color:var(--terra)}
.rh-blk.start{background:var(--green-bg)} .rh-blk.start .bh{color:var(--green)}
.rh-blk.cont{background:var(--gold-callout)} .rh-blk.cont .bh{color:var(--gold)}
.rh-steps{width:100%;margin-top:14px;text-align:left}
.rh-step{display:flex;align-items:flex-start;gap:11px;padding:10px 0;border-bottom:1px solid var(--line)}
.rh-step:last-child{border-bottom:0}
.rh-step .n{flex:0 0 auto;width:24px;height:24px;border-radius:50%;background:var(--gold-callout);border:1px solid var(--gold);color:var(--gold2);font-family:var(--serif);font-weight:600;font-size:12px;display:flex;align-items:center;justify-content:center}
.rh-step .t{font-size:13.5px;color:var(--body)} .rh-step .t b{color:var(--ink);font-weight:600}
.rh-tw{width:100%;margin-top:14px;border-collapse:collapse;font-size:12.5px}
.rh-tw th{font-size:10px;letter-spacing:.1em;text-transform:uppercase;color:var(--gold);text-align:left;padding:0 9px 8px;border-bottom:1px solid var(--line)}
.rh-tw td{padding:8px 9px;border-bottom:1px solid var(--line);text-align:left;color:var(--body);vertical-align:top}
.rh-tw td:first-child{color:var(--ink);font-weight:500} .rh-tw tr:last-child td{border-bottom:0}
.rh-trow{width:100%;display:flex;gap:12px;align-items:flex-start;padding:10px 0;border-bottom:1px solid var(--line);text-align:left}
.rh-trow:last-of-type{border-bottom:0}
.rh-trow .ti2{flex:0 0 auto;width:38px;height:38px;border-radius:11px;background:linear-gradient(150deg,#FBF4E7,#F3E6C8);border:1px solid #E7D6AB;display:flex;align-items:center;justify-content:center}
.rh-trow b{display:block;font-family:var(--serif);font-size:15.5px;color:var(--ink);font-weight:600;line-height:1.25}
.rh-trow span{display:block;font-size:12.5px;color:var(--body);line-height:1.45;margin-top:2px}
.rh-trow i{margin-left:auto;flex:0 0 auto;font-style:normal;font-size:9px;letter-spacing:.08em;text-transform:uppercase;font-weight:700;color:var(--green);border:1px solid var(--green);border-radius:20px;padding:2px 8px;white-space:nowrap}
.rh-sw{display:flex;gap:10px;justify-content:center;margin-top:14px;flex-wrap:wrap}
.rh-sw div{text-align:center;max-width:78px}
.rh-sw i{display:block;width:52px;height:52px;margin:0 auto;border-radius:50%;border:2px solid #fff;box-shadow:0 0 0 1px #E4D5BE}
.rh-sw span{display:block;font-size:10px;color:var(--muted);margin-top:5px;line-height:1.25}
.herocard .hd{display:block}.herocard .hg{display:inline-block;margin-top:6px}
@page{size:430px 830px;margin:0}
@media print{
  @page{size:430px 830px;margin:0}
  html,body{background:#fff!important;padding:0!important;margin:0!important}
  .spec-note,#ax-stickybar{display:none!important}
  .page{width:430px!important;max-width:none!important;min-height:830px;height:830px;margin:0!important;border-radius:0!important;box-shadow:none!important;border:0!important;overflow:hidden;break-inside:avoid;break-after:page;page-break-inside:avoid;page-break-after:always}
  .page:last-of-type{break-after:auto;page-break-after:avoid}
  *{-webkit-print-color-adjust:exact!important;print-color-adjust:exact!important}
}
"""

_STICKY = """<style>
#ax-stickybar{position:fixed;left:0;right:0;bottom:0;z-index:9997;background:linear-gradient(180deg,rgba(250,245,237,0),var(--cream) 22%);padding:14px 16px calc(14px + env(safe-area-inset-bottom))}
#ax-stickybar .inner{max-width:430px;margin:0 auto;display:flex;gap:10px}
#ax-stickybar a{flex:1;display:flex;align-items:center;justify-content:center;gap:8px;min-height:52px;text-align:center;text-decoration:none;border-radius:12px;padding:12px 10px;font:700 15px/1.15 var(--sans);-webkit-tap-highlight-color:transparent}
#ax-stickybar svg{width:19px;height:19px;flex:none}
#ax-stickybar .pdf{background:var(--ink);color:#F5EEE0;box-shadow:0 6px 16px rgba(42,35,56,.28)}
#ax-stickybar .pdf svg{color:var(--gold2)}
@media print{#ax-stickybar{display:none!important}}</style>
<div id='ax-stickybar'><div class='inner'>
<a class='pdf' id='ax-pdf' href='#' onclick='window.print();return false;'><svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2.2' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'><path d='M12 3v12'/><path d='M6 11l6 6 6-6'/><path d='M4 21h16'/></svg>Download PDF</a>
</div></div>"""

# tonight-row icons (paths from the mock)
_TICON = {
    "store": '<rect x="4" y="9" width="16" height="10" rx="2"/><path d="M4 13h16M12 9v10"/>',
    "mirror": '<ellipse cx="12" cy="11" rx="6" ry="8"/><path d="M12 19v3M9 22h6"/>',
    "phone": '<rect x="7" y="3" width="10" height="18" rx="2"/><path d="M11 18h2"/>',
    "lamp": '<path d="M8 4h8l2 8H6zM12 12v6M8 20h8"/>',
    "bed": '<path d="M3 18V7M3 14h18v4M21 14v-3a3 3 0 0 0-3-3h-6v6"/>',
}


# ---------------------------------------------------------------- helpers
def _first(name):
    return (str(name or "").split() or ["there"])[0]


def _born(iso):
    try:
        d = datetime.strptime(str(iso)[:10], "%Y-%m-%d")
        return f"{d.day} {d.strftime('%B %Y')}"
    except ValueError:
        return ""


def _e(s):
    return escape(str(s))


def _remember(text):
    return f'<div class="remember"><b>Remember</b>{_e(text)}</div>'


def _head(eyebrow, *lines):
    return (f'<div class="eyebrow">{_e(eyebrow)}</div><h2 class="head">{"<br>".join(_e(x) for x in lines)}</h2>'
            '<div class="rule"></div>')


def _pt(icon, title, text, kind=""):
    return (f'<div class="pt {kind}"><svg class="ic pi"><use href="#i-{icon}"/></svg>'
            f'<div class="tx"><b>{_e(title)}</b>{_e(text)}</div></div>')


def _page(n, body, cls=""):
    c = f"page {cls}".strip()
    return f'<!-- {n:02d} -->\n<section class="{c}"><div class="col">{body}</div><div class="pno">{n:02d}</div></section>'


def _steps(items):
    return ('<div class="rh-steps">' + "".join(
        f'<div class="rh-step"><div class="n">{i}</div><div class="t"><b>{_e(it["title"])}</b> {_e(it["text"])}</div></div>'
        for i, it in enumerate(items, 1)) + "</div>")


def _bed(blanket="#8FBF9A", pillow="#F5EBD7", w=230, h=132, mirror=False, label="A bedroom at night", extra=""):
    mir = ('<rect x="104" y="22" width="30" height="46" rx="4" fill="#CFE3EE" stroke="#26282F"/>'
           '<path d="M104 22 q15 16 30 0 v26 q-15 9 -30 0z" fill="#B9862E" opacity=".6"/>') if mirror else ""
    return (f'<svg viewBox="0 0 260 150" width="{w}" height="{h}" style="margin:14px auto 0;border-radius:14px" role="img" aria-label="{_e(label)}">'
            '<rect width="260" height="150" rx="14" fill="#2C3150"/><rect y="112" width="260" height="38" fill="#1F2340"/>'
            '<rect x="170" y="20" width="62" height="56" rx="6" fill="#3A4170" stroke="#B9862E" stroke-width="1.5"/>'
            '<circle cx="196" cy="44" r="11" fill="#F1DC9E"/><circle cx="201" cy="40" r="10" fill="#2C3150"/>'
            '<circle cx="218" cy="34" r="1.3" fill="#F1DC9E"/><circle cx="214" cy="62" r="1.1" fill="#F1DC9E"/>'
            '<circle cx="46" cy="86" r="22" fill="#F7D98B" opacity=".35"/><circle cx="214" cy="86" r="22" fill="#F7D98B" opacity=".35"/>'
            f'{mir}<rect x="62" y="52" width="136" height="14" rx="6" fill="#5A4636"/>'
            f'<rect x="62" y="66" width="136" height="44" rx="5" fill="{blanket}"/><rect x="62" y="66" width="136" height="9" fill="#fff" opacity=".18"/>'
            f'<rect x="72" y="58" width="38" height="14" rx="7" fill="{pillow}"/><rect x="116" y="58" width="38" height="14" rx="7" fill="{pillow}"/>'
            '<rect x="58" y="108" width="6" height="14" fill="#5A4636"/><rect x="196" y="108" width="6" height="14" fill="#5A4636"/>'
            '<rect x="30" y="92" width="32" height="30" rx="3" fill="#7A5C44"/><rect x="198" y="92" width="32" height="30" rx="3" fill="#7A5C44"/>'
            '<rect x="42" y="74" width="8" height="18" rx="3" fill="#F7D98B"/><rect x="210" y="74" width="8" height="18" rx="3" fill="#F7D98B"/>'
            f'{extra}</svg>')


def _bed_plan(direction):
    """Top view of the room: the bed turned so its head end points where the buyer said, with the direction marked."""
    a = DIRN[direction]
    r = math.radians(a)
    lx, ly = 130 + 77 * math.sin(r), 95 - 77 * math.cos(r) + 4
    return (f'<svg viewBox="0 0 260 190" width="262" height="192" style="margin:12px auto 0" role="img" '
            f'aria-label="Top view of the bedroom, head pointing {_e(rh.DIR_NAME[direction])}">'
            '<rect x="10" y="10" width="240" height="170" rx="8" fill="#FDFBF5" stroke="#B9862E" stroke-width="2"/>'
            '<defs><marker id="rhar" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">'
            '<path d="M0 0L10 5L0 10z" fill="#B9862E"/></marker></defs>'
            f'<g transform="rotate({a} 130 95)"><rect x="104" y="58" width="52" height="74" rx="5" fill="#CFE5D6" stroke="#B9862E" stroke-width="1.5"/>'
            '<rect x="108" y="62" width="20" height="14" rx="5" fill="#fff" stroke="#B9862E"/><rect x="132" y="62" width="20" height="14" rx="5" fill="#fff" stroke="#B9862E"/>'
            '<path d="M130 52 V34" stroke="#B9862E" stroke-width="2.4" marker-end="url(#rhar)"/></g>'
            '<text x="130" y="100" font-family="Inter,sans-serif" font-size="9" fill="#26282F" text-anchor="middle" opacity=".0">bed</text>'
            f'<text x="{lx:.1f}" y="{ly:.1f}" font-family="Inter,sans-serif" font-size="12" font-weight="700" fill="#B9862E" text-anchor="middle">{_e(direction)}</text>'
            '<g transform="translate(228,150)"><circle r="13" fill="#fff" stroke="#B9862E"/><path d="M0 -10 L4 3 L0 0 L-4 3z" fill="#B9862E"/>'
            '<text y="-16" font-family="Inter,sans-serif" font-size="8" font-weight="700" text-anchor="middle" fill="#26282F">N</text></g></svg>')


def _home_plan():
    cells = {"NW": (10, 10), "N": (73, 10), "NE": (137, 10), "W": (10, 73), "E": (137, 73),
             "SW": (10, 137), "S": (73, 137), "SE": (137, 137)}
    out = ['<rect x="10" y="10" width="190" height="190" rx="8" fill="#FDFBF5" stroke="#B9862E" stroke-width="2"/>']
    for k, (x, y) in cells.items():
        hot = k == rh.HOME_CORNER
        fill = "#F3D9A0" if hot else "none"
        col = "#B9862E" if hot else "#26282F"
        out.append(f'<rect x="{x}" y="{y}" width="63" height="63" fill="{fill}" stroke="#E9E1D0"/>'
                   f'<text x="{x + 32}" y="{y + 36}" text-anchor="middle" font-family="Inter,sans-serif" font-size="11" font-weight="700" fill="{col}">{k}</text>')
    out.append('<rect x="73" y="73" width="63" height="63" fill="none" stroke="#E9E1D0"/>'
               '<text x="105" y="108" text-anchor="middle" font-family="Inter,sans-serif" font-size="9" fill="#9A8F76">centre</text>')
    return ('<svg viewBox="0 0 210 210" width="196" height="196" style="margin:12px auto 0" role="img" '
            'aria-label="Home plan with the south-west corner marked">' + "".join(out) + "</svg>")


def _swatches(cols):
    return '<div class="rh-sw">' + "".join(
        f'<div><i style="background:{c["hex"]}"></i><span>{_e(c["label"] if "label" in c else c["name"])}</span></div>' for c in cols) + "</div>"


def _colour_page(n, who, first, p, remember):
    c = p["colours"]
    rows = "".join(f'<tr><td>{_e(x["name"])}</td><td>{_e(x["use"])}</td></tr>' for x in c)
    who_s = "your" if who == "you" else f"{first}'s"
    lede = (f"Born on the {p['born_day']}, so {who_s} Mulank is {p['mulank']}, ruled by {p['planet']}. "
            "A traditional association, from the birth number.")
    body = (_head("Your birth number" if who == "you" else "Your partner's birth number", f"{first}: Mulank {p['mulank']}")
            + f'<p class="rh-lede">{_e(lede)}</p>'
            + _bed(blanket=c[0]["hex"], pillow=c[1]["hex"] if not c[1]["accent"] else c[2]["hex"], w=200, h=114)
            + _swatches(c)
            + f'<table class="rh-tw"><tr><th>Colour linked</th><th>Where to use it</th></tr>{rows}</table>'
            + _remember(f"{first}, {remember}"))
    return _page(n, body)


# ---------------------------------------------------------------- the report
def render_relationship_harmony(payload: dict) -> str:
    meta = payload.get("meta") or {}
    C = rh.report_content(meta)
    a, b = _first(meta.get("name")), _first(meta.get("partner_name"))
    ea, eb = _e(a), _e(b)
    V = C["verdict"]
    pages = []

    # 01 cover
    pages.append(_page(1, f'''<div class="cov-brand">AXTROSHASTRA</div>
<div class="rh-title">Relationship<br>Harmony<br>Vastu</div>
<div class="rh-sub">Your bedroom, read for the two of you</div>
{_bed(w=230, h=132, label="A bed under a crescent moon")}
<div class="rh-line"></div>
<div class="rh-names">{ea} &amp; {eb}</div>
<div class="rh-born">Born {_e(_born(meta.get("dob")))} &middot; {_e(_born(meta.get("partner_dob")))}</div>
<div class="cov-trust">Traditional Vastu &middot; Birth-number colours</div>''', "sand"))

    # 02 note
    pages.append(_page(2, f'''<div class="noteframe">
<div class="ne">Before you begin</div><div class="nh">Hello, you two</div>
<p>Most of us never think about which way our bed faces. This report does, kindly and without fuss.</p>
<p>You will find what Vastu traditionally says about your bedroom, what you can change tonight without spending anything, and the colours linked with your birth numbers.</p>
<p>It is traditional guidance, offered for reflection. It does not predict or promise.</p>
<div class="sig">Axtroshastra</div></div>''', "note"))

    # 03 bed verdict (or how to check)
    if V["key"] == "unknown":
        rows = "".join(f'<tr><td>{_e(r["direction"])}</td><td>{_e(r["reading"])}</td></tr>' for r in V["table"])
        icons = ("i-moon", "i-compass", "i-check")
        pts = "".join(_pt(ic.replace("i-", ""), s["title"], s["text"]) for ic, s in zip(icons, V["how_to_check"]))
        body = (_head("Your bed direction", V["headline"]) + f'<div class="pts">{pts}</div>'
                + f'<table class="rh-tw"><tr><th>Head points</th><th>Traditional reading</th></tr>{rows}</table>'
                + f'<p class="rh-lede">{_e(V["text"])}</p>' + _remember(V["remember"]))
    else:
        fx = V["one_fix"]
        body = (_head("Your bed direction", f"Your head points {V['direction_name']}.", "Here is the honest picture.")
                + _bed_plan(V["direction"]) + f'<div class="rh-subtit">Your head points {_e(V["direction_name"])}</div>'
                + f'<div class="herocard" style="margin-top:12px;padding:14px"><div class="hd">Vastu says</div>'
                  f'<div class="hg">{_e(V["label"])}</div><p>{_e(V["text"])}</p></div>'
                + f'<div class="callout" style="margin-top:10px"><div class="ch">{_e(fx["title"])}</div><p>{_e(fx["text"])}</p></div>'
                + _remember(V["remember"]))
    pages.append(_page(3, body))

    # 04 why it matters
    W = C["why"]
    pages.append(_page(4, _head("The reason", "Why the way you sleep matters") + _bed(blanket="#BFD9E8", w=200, h=114)
                       + '<div class="pts">' + "".join(_pt(p["icon"], p["title"], p["text"]) for p in W["points"]) + "</div>"
                       + _remember(W["remember"])))

    # 05 at a glance
    G = C["glance"]
    pages.append(_page(5, _head("At a glance", "Three small kinds of change.", "None of them big.")
                       + f'<div class="rh-blocks"><div class="rh-blk stop"><div class="bh">Move</div><div class="bb">{_e(G["move"])}</div></div>'
                         f'<div class="rh-blk cont"><div class="bh">Cover</div><div class="bb">{_e(G["cover"])}</div></div>'
                         f'<div class="rh-blk start"><div class="bh">Remove</div><div class="bb">{_e(G["remove"])}</div></div></div>'
                       + _remember(G["remember"]), "ex"))

    # 06 move
    M = C["move"]
    pages.append(_page(6, _head("Move", "Three things to move") + _steps(M["items"]) + _remember(M["remember"])))

    # 07 cover or remove
    R = C["cover_remove"]
    ba = ('<div style="display:flex;gap:10px;justify-content:center;margin-top:14px">'
          '<div style="text-align:center"><div style="font-size:9.5px;font-weight:700;letter-spacing:.12em;color:#B4572B;margin-bottom:4px">BEFORE</div>'
          f'{_bed(blanket="#8FBF9A", w=122, h=70, mirror=True).replace("margin:14px auto 0", "margin:0")}</div>'
          '<div style="text-align:center"><div style="font-size:9.5px;font-weight:700;letter-spacing:.12em;color:#3E7D5A;margin-bottom:4px">AFTER</div>'
          f'{_bed(blanket="#8FBF9A", w=122, h=70).replace("margin:14px auto 0", "margin:0")}</div></div>')
    pages.append(_page(7, _head("Cover or remove", "What to cover.", "What to take out.") + ba + _steps(R["items"]) + _remember(R["remember"])))

    # 08 five changes for tonight
    T = C["tonight"]
    rows = "".join(
        f'<div class="rh-trow"><div class="ti2"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#B9862E" stroke-width="1.7" '
        f'stroke-linecap="round" stroke-linejoin="round">{_TICON[it["icon"]]}</svg></div><div><b>{_e(it["title"])}</b><span>{_e(it["text"])}</span></div>'
        f'<i>{_e(it["time"])}</i></div>' for it in T["items"])
    pages.append(_page(8, _head("Free, tonight", "Five changes.", "Tonight. Free.") + rows + _remember(T["remember"])
                       + '<p class="rh-fine">Traditional Vastu Shastra and numerology belief, offered for reflection. Not scientific prediction.</p>'))

    # 09 if the bed cannot move
    P = C["in_place"]
    pages.append(_page(9, _head("If the bed cannot move", "Can't move the bed?", "You don't have to.")
                       + f'<p class="rh-lede">{_e(P["lead"])}</p>' + _bed(blanket="#F6C9A8", w=200, h=114)
                       + '<div class="pts">' + "".join(_pt("check", i["title"], i["text"], "good") for i in P["items"]) + "</div>"
                       + _remember(P["remember"])))

    # 10, 11 colours for each person
    pages.append(_colour_page(10, "you", a, C["colours"]["you"], C["colours"]["remember"]))
    pages.append(_colour_page(11, "partner", b, C["colours"]["partner"], C["colours"]["remember"]))

    # 12 shared colours
    S = C["shared"]
    sw = [dict(x) for x in S["swatches"]]
    if S["accent"]:
        sw.append({"name": S["accent"]["name"], "hex": S["accent"]["hex"], "label": f"{S['accent']['name']}, accent only"})
    pages.append(_page(12, _head("Together", "Colours that suit", "you both")
                       + _bed(blanket=S["swatches"][0]["hex"], pillow=S["swatches"][2]["hex"], w=200, h=114) + _swatches(sw)
                       + f'<div class="rh-blocks"><div class="rh-blk start"><div class="bh">Your shared palette</div><div class="bb">{_e(S["base_text"])}</div></div>'
                         f'<div class="rh-blk cont"><div class="bh">Use sparingly</div><div class="bb">{_e(S["sparing_text"])}</div></div></div>'
                       + _remember(S["remember"]), "ex"))

    # 13 quiet details
    Q = C["quiet"]
    pages.append(_page(13, _head("The quiet details", "Small things that", "add up")
                       + '<div class="pts">' + "".join(_pt(i["icon"], i["title"], i["text"]) for i in Q["items"]) + "</div>"
                       + _remember(Q["remember"])))

    # 14 home corner
    H = C["home_corner"]
    pages.append(_page(14, _head("Beyond the bedroom", "The corner of your home", "linked with harmony") + _home_plan()
                       + '<div class="rh-subtit">Home plan, north at the top</div>'
                       + f'<div class="herocard" style="margin-top:12px;padding:14px"><div class="hd">{_e(H["label"])}</div>'
                         f'<div class="hg">{_e(H["name"])}</div><p>{_e(H["text"])}</p></div>' + _remember(H["remember"])))

    # 15 use the corner
    U = C["use_corner"]
    pages.append(_page(15, _head("Use the corner", "Make the most of it") + _bed(blanket="#E1D1B9", pillow="#fff", w=200, h=114)
                       + _steps(U["items"]) + _remember(U["remember"])))

    # 16 thank you
    pages.append(_page(16, f'''<div class="cov-brand">AXTROSHASTRA</div>
<div class="rh-title" style="font-size:30px;overflow-wrap:anywhere;max-width:100%">Thank you, {ea} and {eb}</div>
<p class="rh-lede" style="text-align:center">Start with one change tonight. Come back to this report whenever you rearrange the room.</p>
<div class="cov-trust">Traditional Vastu &middot; Offered for reflection</div>''', "sand end"))

    assert len(pages) == TOTAL, len(pages)
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{ea} and {eb} | Relationship Harmony Vastu Report | Axtroshastra</title>'
            f'<style>\n{_VYAPAR_CSS}\n{_RH_CSS}\n</style></head><body>\n'
            f'{_VYAPAR_DEFS}\n' + "\n\n".join(pages) + f"\n{_STICKY}\n</body></html>")
