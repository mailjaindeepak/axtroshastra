"""career_intelligence_hi_report.py: the paid Career Intelligence report in Hindi.

render_career_intelligence_hi(payload) renders the English report and turns it into Hindi:
  1. _chart_blocks: blocks whose word order or drawing must change. Several of these carry fixed text
     from the sample customer in the English report ("Saturn-ruled", "phase ends ~2029", "45-55");
     here they come from the buyer's own payload (CLAUDE.md section 22).
  2. every remaining text run is looked up in career_intelligence_hi_data (TEXT, then TEMPLATES).
A text run without a Hindi entry is kept and logged; the tests fail on it.
"""
import logging
import re
from html import escape, unescape

import career_intelligence_report as ci
from career_growth_hi import MONTHS_HI, PLANET_NAME_HI
from career_intelligence_hi import ARCHETYPE_BLURB_HI, ARCHETYPE_HI, PHASE_HI
from ci_narr_part3 import _bucket
from ci_narr_part7 import _CONT_BY_TOP
from career_intelligence_hi_data import ARIA, CONTINUE, NEED, SLOTS, TEMPLATES, TEXT

logger = logging.getLogger("axtro.career_intelligence_hi")

FONTS = ('<link href="https://fonts.googleapis.com/css2?family=Mukta:wght@400;500;600;700;800'
         '&family=Noto+Sans+Devanagari:wght@400;500;600;700&display=swap" rel="stylesheet">')
# Devanagari needs its own fonts, no letter-spacing (it splits joined letters) and taller lines (matras).
CSS = """<style>
:root{--serif:'Mukta','Noto Sans Devanagari',system-ui,sans-serif;--sans:'Mukta','Noto Sans Devanagari',system-ui,sans-serif}
.page *,.divider-band{letter-spacing:0!important;text-transform:none!important}
.page text{font-family:'Mukta','Noto Sans Devanagari',sans-serif}
.page .cov-brand{letter-spacing:.3em!important;text-transform:uppercase!important}
.cov-title{font-size:clamp(32px,8.4vw,40px);line-height:1.35}
h2.head{line-height:1.35;font-weight:600}h2.action{line-height:1.42;font-weight:600;font-size:20px}
.cov-sub,.subtit,.tlypeak{font-style:normal}
.lead{line-height:1.62}.herocard .hg,.notebox .nh,.verdict .vt{line-height:1.4}.gauge .gv{line-height:1.25}
.eyebrow,.exlabel,.ne{font-size:13px!important}.callout .ch,.verdict .vl,.take b,.blk .bh,.tli .dt,.herocard .hd{font-size:12.5px}
.scard .sl{font-size:12px}.win .wg,.tlyphase{font-size:11px}.cov-pow,.cov-sys .pw,.cov-trust{font-size:11.5px}
.leg .lr b::after{content:none}.win .wt{padding-right:92px}.bx .bl,.rr .rl{gap:10px}.bx .bl span,.rr .rl span{flex:0 0 auto}
</style>"""

_MONTHS_EN = {m: MONTHS_HI[m] for m in ci._MONTHS}
_MONTH_RE = re.compile(r"\b(" + "|".join(sorted(MONTHS_HI, key=len, reverse=True)) + r")\b")
_NUMERIC = {"NUM": r"\d+", "YEAR": r"\d{4}", "BAND": r"\d\d–\d\d",
            "RANGE": r"[A-Z][a-z]{2}(?: \d{4})? – [A-Z][a-z]{2} \d{4}"}
_LOOKUP = {slot: {k.lower(): v for k, v in table.items()} for slot, table in SLOTS.items()}


def _months(text):
    return _MONTH_RE.sub(lambda m: MONTHS_HI[m.group(1)], text)


def _compile(english, hindi):
    slots, parts = {}, []
    for i, piece in enumerate(re.split(r"\{(\w+:\w+)\}", english)):
        if i % 2 == 0:
            parts.append(re.escape(piece))
            continue
        name, slot = piece.split(":")
        slots[name] = slot
        words = _NUMERIC.get(slot) or "|".join(re.escape(k) for k in sorted(SLOTS[slot], key=len, reverse=True))
        parts.append(f"(?P<{name}>{words})")
    return re.compile("".join(parts), re.I), slots, hindi


_COMPILED = [_compile(en, hi) for en, hi in TEMPLATES]


def translate(text):
    """Hindi for one visible text run of the English report, or None when there is no entry."""
    if text in TEXT:
        return TEXT[text]
    for rx, slots, hindi in _COMPILED:
        m = rx.fullmatch(text)
        if m:
            return hindi.format(**{n: _months(v) if slots[n] in _NUMERIC else _LOOKUP[slots[n]][v.lower()]
                                   for n, v in m.groupdict().items()})
    return None


# ------------------------------------------------------------------ blocks built from the payload
# archetype -> cell of the 2x2 (x: structure/autonomy, y: shape/execute), same layout as the English card
_QUADRANT = {"The Visionary": "TL", "The Specialist": "BL", "The Consolidator": "BL",
             "The Entrepreneurial Mind": "BR", "The Strategic Builder": "TR",
             "The Independent Leader": "TR", "The Reinventor": "TR"}
_CELL = {"TL": (45, 30, 100, 85), "TR": (155, 30, 210, 85), "BL": (45, 140, 100, 195), "BR": (155, 140, 210, 195)}
_CELL_NAME = {"TL": "The Visionary", "TR": "The Strategic Builder", "BL": "The Specialist", "BR": "The Entrepreneurial Mind"}
_CELL_TEXT = {
    "TL": ("करने से ज़्यादा दिशा तय करने पर ज़ोर।", "आप आगे की तस्वीर बनाना और दूसरों से पहले मौका देखना पसंद करते हैं।"),
    "TR": ("ज़्यादा आज़ादी, और काम पूरा करने से ज़्यादा दिशा तय करने पर ज़ोर।", "आप फ़ैसला और नतीजा, दोनों अपने हाथ में रखना पसंद करते हैं।"),
    "BL": ("तय ढाँचा, और दिशा तय करने से ज़्यादा काम पूरा करने पर ज़ोर।", "आप साफ़ दायरे में गहराई से काम करना और उसे पूरा करना पसंद करते हैं।"),
    "BR": ("ज़्यादा आज़ादी, और ख़ुद करके दिखाने पर ज़ोर।", "आप अपनी शर्तों पर काम खड़ा करना और उसे पूरा करना पसंद करते हैं।"),
}
_MD_YEARS = {"Ketu": 7, "Venus": 20, "Sun": 6, "Moon": 10, "Mars": 7, "Rahu": 18, "Jupiter": 16, "Saturn": 19, "Mercury": 17}
# mahadasha lord -> (what the period is about, how to use it)
_MD_TEXT = {
    "Sun": ("पहचान, अधिकार और काम का सबको दिखना।", "ज़िम्मेदारी आगे बढ़कर लें और अपने काम को सामने आने दें।"),
    "Moon": ("बाहर की दौड़ से ज़्यादा अंदर की सोच और नई जगह बनाना।", "जल्दी न करें। सोचें कि आगे किस जगह रहना है और उसी की तैयारी करें।"),
    "Mars": ("ऊर्जा, पहल और आगे बढ़ने का जोश।", "पहल करें, पर कदम ऐसे चुनें जिन्हें पूरा कर सकें।"),
    "Mercury": ("हुनर निखारना, बातचीत और नई जगह बनाना।", "सीखें, लिखें, बोलें, और अपनी बात साफ़ रखें।"),
    "Jupiter": ("ज्योतिष में सबसे ज़्यादा विस्तार और तरक्की देने वाला दौर।", "बड़ा सोचें, और वही मौके लें जो आपको सचमुच बढ़ाएँ।"),
    "Venus": ("सुकून, मज़बूती और अच्छे रिश्ते।", "रिश्ते और भरोसा बनाएँ, और जो मिला है उसे मज़बूत करें।"),
    "Saturn": ("ढाँचा बदलना और पहले से रखी नींव पर आगे बनाना।", "अचानक छलांग के बजाय काम को निखारें और सही जगह लगाएँ।"),
    "Rahu": ("अलग रास्ते, बड़ी छलांग और नया रूप।", "नए रास्ते आज़माएँ, पर हर बड़े कदम से पहले आधार देख लें।"),
    "Ketu": ("पुराना छोड़ना और ध्यान नई जगह लगाना।", "जो अब काम का नहीं उसे छोड़ें, और एक ज़रूरी चीज़ पर ध्यान दें।"),
}
_DECISION = {   # (deliberate, evidence) -> (when others push for speed, the read)
    (True, True): ("आप सबूत का इंतज़ार करते हैं, और अक्सर इसका फ़ायदा मिलता है।", "आप सोच-समझकर और सबूत देखकर चलते हैं। बड़े फ़ैसलों में यह ताकत है, छोटे फ़ैसलों में समय का ध्यान रखें।"),
    (False, True): ("आप भी तेज़ हैं, पर पहले सबूत देख लेते हैं।", "आप तेज़ हैं और सबूत देखकर चलते हैं। रफ़्तार आपकी ताकत है, बस बड़े फ़ैसलों में एक बार और जाँच लें।"),
    (True, False): ("आप अपनी रफ़्तार से चलते हैं और आज़माई हुई समझ पर टिकते हैं।", "आप सोच-समझकर और अपनी समझ से चलते हैं। स्थिरता आपकी ताकत है, बस नए सबूत को भी जगह दें।"),
    (False, False): ("आप साथ दौड़ पड़ते हैं। बड़े फ़ैसलों में एक पल रुकें।", "आप तेज़ हैं और मन की सुनते हैं। छोटे मौकों में यह ताकत है, बड़े फ़ैसलों में सबूत भी देखें।"),
}
_DECISION_HEAD = {(True, True): "सोच-समझकर और सबूत देखकर: विश्लेषक।", (False, True): "तेज़, पर सबूत देखकर: तेज़ विश्लेषक।",
                  (True, False): "आज़माई हुई समझ पर टिके: सोच-समझकर बनाने वाले।", (False, False): "तेज़ और अपनी समझ पर भरोसा: मन की सुनने वाले।"}
_LEAN_TEXT = {
    "Naukri-leaning": "कुंडली का झुकाव तय ढाँचे वाली नौकरी की ओर है। इसका मतलब आज़ादी छोड़ना नहीं है। ऐसी भूमिका खोजें जहाँ फ़ैसले भी आपके हों।",
    "Apnakaam-leaning": "कुंडली का झुकाव आज़ादी और अपने काम की ओर है। इसका मतलब कल ही नौकरी छोड़ना नहीं है। ऐसा काम खोजें या खड़ा करें जहाँ फ़ैसले आपके हों।",
    "Balanced": "नौकरी और अपना काम, दोनों ओर झुकाव लगभग बराबर है। ऐसी भूमिका या ऐसा काम खोजें जहाँ ढाँचा भी हो और फ़ैसले भी आपके हों।",
}
# three-year curve: (path, circle centres) with the high point on the peak year
_ROADMAP = {1: ("M45,60 C105,60 110,120 165,120 C220,120 225,135 285,135", (60, 120, 135)),
            2: ("M45,155 C110,155 110,60 165,60 C220,60 210,130 285,120", (155, 60, 120)),
            3: ("M45,155 C105,155 110,120 165,120 C220,120 225,60 285,60", (155, 120, 60))}


def _t(x, y, text, size, fill, weight=600, anchor="middle"):
    return f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" fill="{fill}" font-weight="{weight}">{text}</text>'


def _archetype_svg(name):
    q = _QUADRANT[name]
    x, y, cx, cy = _CELL[q]
    others = "".join(_t(_CELL[k][2], _CELL[k][3], ARCHETYPE_HI[n], 10.5, "#8A8199", 400) for k, n in _CELL_NAME.items() if k != q)
    return (f'<rect x="{x}" y="{y}" width="110" height="110" fill="rgba(201,163,78,.13)"/>', others
            + _t(cx, cy, ARCHETYPE_HI[name], 13, "#B9862E") + f'<circle cx="{cx}" cy="{cy + 16}" r="3.2" fill="#B9862E"/>')


def _phase_years(payload):
    """(years since the running mahadasha began, years left), from its end year and its classical length."""
    now, end = int(payload["meta"]["generated"][:4]), int(payload["phase"]["ends"])
    start = max(end - _MD_YEARS.get(payload["phase"]["md_lord"], 16), int(payload["person"]["dob"][:4]))
    return max(0, now - start), max(0, end - now)


def _phase_svg(payload):
    gone, left = _phase_years(payload)
    x = round(20 + 280 * gone / max(1, gone + left))
    label = max(52, min(268, x))
    return ('<svg viewBox="0 0 320 130" width="100%" style="max-width:340px;margin-top:16px" role="img" aria-label="मौजूदा दौर की समयरेखा">'
            '<defs><linearGradient id="pg"><stop offset="0" stop-color="#C9A34E"/><stop offset="1" stop-color="#B9862E"/></linearGradient></defs>'
            '<rect x="20" y="55" width="280" height="16" rx="8" fill="#E4D8C0"/>'
            f'<rect x="20" y="55" width="{max(16, x - 20)}" height="16" rx="8" fill="url(#pg)"/>'
            f'<circle cx="{x}" cy="63" r="9" fill="#B9862E" stroke="#FFFFFF" stroke-width="2"/>'
            + _t(label, 40, "आप यहाँ हैं", 11, "#B9862E", 700) + _t(20, 92, "दौर शुरू हुआ", 10.5, "#6E6680", 400, "start")
            + _t(300, 92, f'{payload["phase"]["ends"]} के आसपास पूरा', 10.5, "#6E6680", 400, "end")
            + _t(160, 118, PHASE_HI[payload["phase"]["name"]], 13, "#2A2338") + "</svg>")


def _roadmap_svg(peak):
    path, ys = _ROADMAP[peak]
    names, xs = ("जगह बनाना", "विस्तार", "बदलाव"), (45, 165, 285)
    marks = "".join(f'<circle cx="{x}" cy="{y}" r="{7 if i + 1 == peak else 6}" fill="{"#B9862E" if i + 1 == peak else "#FFFFFF"}" '
                    'stroke="#C9A34E" stroke-width="2"/>' for i, (x, y) in enumerate(zip(xs, ys)))
    tx = (54, 165, 268)
    labels = "".join(_t(tx[i], ys[i] - 14, names[i], 12.5, "#B9862E" if i + 1 == peak else "#2A2338") for i in range(3))
    years = "".join(_t(tx[i], 198, f"साल {i + 1}", 11, "#6E6680", 700) for i in range(3))
    return ('<svg viewBox="0 0 320 210" width="100%" style="max-width:340px;margin-top:12px" role="img" aria-label="तीन साल का नक्शा">'
            '<line x1="30" y1="175" x2="300" y2="175" stroke="#DCCFB2" stroke-width="1.5"/>'
            f'<path d="{path}" fill="none" stroke="#B9862E" stroke-width="2.5"/>{marks}{labels}{years}'
            + _t(tx[peak - 1], ys[peak - 1] - 32, "सबसे अच्छा समय", 10.5, "#6E6680", 400) + "</svg>")


_ARC = ((45, 35, 150, "बनाना"), (160, 160, 80, "मज़बूत करना"), (272, 300, 60, "नया रूप"))    # label x, point x, point y, name


def _arc_svg(payload):
    stage = _bucket(payload["phase"]["md_lord"])
    hx, hy = {"consolidate": _ARC[1][1:3], "growth": (228, 92), "reinvent": _ARC[2][1:3]}[stage]     # (228, 92) is on the curve
    dots = "".join(f'<circle cx="{x}" cy="{y}" r="6" fill="#FFFFFF" stroke="#C9A34E" stroke-width="2"/>'
                   for _, x, y, _n in _ARC) + f'<circle cx="{hx}" cy="{hy}" r="8" fill="#B9862E"/>'
    return ('<svg viewBox="0 0 320 210" width="100%" style="max-width:340px;margin-top:12px" role="img" aria-label="करियर के सफ़र का ग्राफ़">'
            '<line x1="20" y1="175" x2="300" y2="175" stroke="#DCCFB2" stroke-width="1.5"/>'
            '<path d="M35,150 C90,150 95,80 160,80 C225,80 230,120 300,60" fill="none" stroke="#B9862E" stroke-width="2.5"/>'
            + dots + "".join(_t(lx, 198, name, 12, "#6E6680") for lx, _x, _y, name in _ARC)
            + _t(min(hx, 272), hy - 18, "आप यहाँ हैं", 11.5, "#B9862E", 700) + "</svg>")


def _peak_bands(bands):
    """("40–45 और 50–60", [0, 2, 3]): the age ranges of the highest bands, and their positions. Scores often tie."""
    best = max(b["score"] for b in bands)
    tops = [i for i, b in enumerate(bands) if b["score"] == best]
    runs = []
    for i in tops:
        if runs and runs[-1][1] == i - 1:
            runs[-1][1] = i
        else:
            runs.append([i, i])
    return " और ".join(f'{bands[a]["band"][:2]}–{bands[b]["band"][-2:]}' for a, b in runs), tops


_STAGE_HI = (("गहराई", "हुनर और साख को मज़बूत करने का समय।", "आपका सबसे मज़बूत दौर जल्दी आता है। हुनर और साख यहीं सबसे तेज़ बढ़ते हैं।"),
             ("बढ़त", "बड़ी भूमिका या नया रूप पहुँच में आता है।", "आपकी सबसे ज़्यादा बढ़त का दौर। इसे बड़ी भूमिका या पूरी तरह नए रूप में लगाएँ।"),
             ("अधिकार", "अपने नाम का वरिष्ठ असर: सलाहकार या स्वतंत्र नेतृत्व।", "आपकी सबसे ज़्यादा बढ़त का दौर, जब आपका अधिकार पूरी ताकत पर होता है।"),
             ("विरासत", "दूसरों को तैयार करना और अपने बनाए काम को सँभालना।", "आपकी रफ़्तार अंत तक बढ़ती है। दूसरों को दिशा देने वाला अधिकार बाद में सबसे ज़्यादा वज़न रखता है।"))


def _decades_html(bands):
    """Page 42. The English page describes only the first of tied bands; this one treats equal bands equally."""
    band, tops = _peak_bands(bands)
    flat = len(tops) == len(bands)
    cards = ""
    for i, (label, usual, peak) in enumerate(_STAGE_HI):
        top = i in tops and not flat
        text = usual if not top else peak if len(tops) == 1 else "सबसे ज़्यादा रफ़्तार का दौर। " + usual
        cards += (f'\n  <div class="win"><span class="wg{" grn" if top else ""}">{bands[i]["band"]}</span>'
                  f'<div class="wt">{label}</div><div class="wd">{text}</div></div>')
    speed = "रफ़्तार चारों दौर में एक-सी है।" if flat else f"रफ़्तार सबसे ज़्यादा {band} की उम्र में है।"
    if flat:
        basis = "कुंडली में कोई एक दौर बाकी से आगे नहीं है। इसलिए किसी खास उम्र से ज़्यादा लगातार मेहनत मायने रखती है।"
    elif tops[-1] <= 1:
        basis = f"आपकी कुंडली में करियर को उठाने वाले शुभ दौर जल्दी आते हैं। {band} की उम्र में इजाज़त का इंतज़ार करने के बजाय इरादे से आगे बढ़ना बेहतर है।"
    elif tops[0] >= 2:
        basis = f"शनि का असर उम्र के साथ मिलने वाले अधिकार का साथ देता है। आपके लिए {band} की उम्र सबसे ज़्यादा फल देने वाला दौर हो सकती है।"
    else:
        basis = f"आपकी कुंडली का साथ किसी एक दौर तक सीमित नहीं है। {band} की उम्र में यह सबसे मज़बूत है।"
    return (f'<p class="lead" style="margin-top:12px">आपका करियर एक झटके में नहीं, धीरे-धीरे बनता है, और हर पड़ाव अगले की नींव रखता है। {speed}</p>'
            f'{cards}\n  <div class="callout"><div class="ch">ज्योतिषीय आधार</div><p>{basis}</p></div>')


def _life_svg(bands):
    names, xs = ("गहराई", "बढ़त", "अधिकार", "विरासत"), (71, 129, 187, 245)
    top = [165 - round(30 + b["score"] * 0.95) for b in bands]       # bar tops, as in ci._lifebars_html
    return ('<svg viewBox="0 0 300 200" width="100%" style="max-width:320px;margin-top:10px" role="img" aria-label="उम्र के हिसाब से रफ़्तार">'
            '<line x1="35" y1="165" x2="285" y2="165" stroke="#DCCFB2"/>' + ci._lifebars_html(bands)
            + "".join(_t(x, 182, b["band"], 10.5, "#6E6680") for x, b in zip(xs, bands))
            + "".join(_t(x, y - 7, n, 11.5, "#2A2338") for x, y, n in zip(xs, top, names)) + "</svg>")


def _chart_blocks(p):
    """(regex on the English report, Hindi HTML) pairs. Every pattern must match exactly once."""
    person, arch = p["person"], p["archetype"]["name"]
    arch_hi, runner_hi = ARCHETYPE_HI[arch], ARCHETYPE_HI[p["archetype"]["runner_up"]]
    ddims = {k: ci._disp(v) for k, v in p["dimensions"].items()}
    top = sorted(ddims, key=ddims.get, reverse=True)[:2]
    need = [NEED[ci.NEED_BY_DIM[k]] for k in top]
    name = escape(person["name"])
    first = escape(person["name"].split()[0]) if person["name"].strip() else "आप"
    y, m, d = person["dob"].split("-")
    born = f"{int(d)} {_MONTHS_EN[ci._MONTHS[int(m) - 1]]} {y}" + (f' · {escape(person["place"])}' if person.get("place") else "")
    gy, gm, gd = p["meta"]["generated"].split("-")
    prepared = f"{int(gd)} {_MONTHS_EN[ci._MONTHS[int(gm) - 1]]} {gy}"
    quad = _QUADRANT[arch]
    tint, cells = _archetype_svg(arch)
    md = p["phase"]["md_lord"]
    md_hi, phase_hi = PLANET_NAME_HI[md], PHASE_HI[p["phase"]["name"]]
    about, use = _MD_TEXT[md]
    gone, left = _phase_years(p)
    behind, ahead, read = (
        ("इस दौर की शुरुआत अभी हुई है।", "दिशा तय करने के लिए काफ़ी समय है।", "यह दौर अभी शुरू हुआ है। शुरुआत में चुनी दिशा आगे तक असर करेगी।") if gone <= 2 < left else
        ("इस दौर की नींव रखी जा चुकी है।", "अगले दौर से पहले काम आगे बढ़ाने का समय बाकी है।", "इस दौर में अभी इतना समय है कि आप सोच-समझकर अपनी जगह बना सकें।") if left > 2 else
        ("इस दौर का ज़्यादातर हिस्सा बीत चुका है।", "अगला दौर पास है। तैयारी का समय यही है।", "यह दौर पूरा होने वाला है। अधूरे काम निपटाएँ और अगले दौर की तैयारी करें।"))
    ds = p["decision_style"]
    ds_speed, ds_read = _DECISION[(ds["deliberate"], ds["evidence"])]
    peak = p["three_year"]["peak_year"]
    bands = p["life_stage"]
    band, tops = _peak_bands(bands)
    today, dob = p["meta"]["generated"][:10], person["dob"]
    age = int(today[:4]) - int(dob[:4]) - (today[5:] < dob[5:])
    past = age >= int(bands[tops[-1]]["band"][-2:])
    if len(tops) == len(bands):
        life = (f"{band} की उम्र में आपकी रफ़्तार एक-सी रहती है।", "चारों पट्टियाँ बराबर हैं, कोई एक दौर सबसे आगे नहीं।",
                "हर दौर पिछले दौर की मेहनत पर टिकता है।", "किसी एक उम्र का इंतज़ार न करें। लगातार मेहनत ही आपका रास्ता है।")
    else:
        life = (f"सबसे ज़्यादा रफ़्तार {band} की उम्र में दिखती है।",
                f"{band} की पट्टी सबसे ऊँची है।" if len(tops) == 1 else f"{band} की पट्टियाँ सबसे ऊँची हैं।",
                ("यह दौर जल्दी आया, और उस समय जोड़ा हुनर आगे भी काम आता है।" if past else
                 "सबसे ऊँचा दौर जल्दी आता है, इसलिए नींव पहले से मज़बूत रखें।") if tops[0] == 0
                else f'{bands[0]["band"]} की उम्र तक जोड़ी गहराई से ही वह शिखर बनता है।',
                f"{band} की उम्र कुंडली का सबसे मज़बूत दौर है। " + (
                    "उस दौर में जो हुनर और भरोसा बनाया, अब उसका पूरा इस्तेमाल करें।" if past
                    else "अपनी बड़ी योजनाएँ उसे ध्यान में रखकर बनाएँ।"))
    edge = CONTINUE[_CONT_BY_TOP[top[0]][0]]
    planets = p["chart"]["planets"]
    lt = lambda label, text: f'<span class="lt"><b>{label}</b> {text}</span>'     # noqa: E731
    combined = {"Naukri-leaning": "आपका झुकाव कुछ ज़्यादा <b>वरिष्ठ नौकरी और सलाहकार काम से</b> धन बनाने की ओर है। अपना काम साथ में दूसरा मज़बूत रास्ता है।",
                "Apnakaam-leaning": "आपका झुकाव <b>अपना काम खड़ा करके</b> धन बनाने की ओर है। तय ढाँचे वाली वरिष्ठ भूमिका भरोसेमंद आधार है।",
                "Balanced": "दोनों लगभग बराबर हैं। <b>वरिष्ठ नौकरी या अपना काम</b>, दोनों से धन बन सकता है। दोनों को साथ रखना सबसे अच्छा है।",
                }[p["entrepreneurial"]["label"]]
    kundli = ci._kundli_html(p)
    for pl, ab in ci._PL_ABBR.items():
        if pl in planets:
            kundli = re.sub(rf'(<span class="pl">[^<]*?)\b{ab}\b', lambda m, h=_GRAHA[pl]: m.group(1) + h, kundli)
    kundli = re.sub(r"<b>[^<]*</b>", lambda _: f"<b>{first}</b>", kundli, count=1)
    kundli = re.sub(r'(<div class="kc">)([A-Z][a-z]{2})', lambda m: m.group(1) + TEXT[m.group(2)], kundli)
    kundli = kundli.replace("D-1 · Lahiri", TEXT["D-1 · Lahiri"])

    return [
        (r'<div class="cov-title">.*?</div>', '<div class="cov-title">करियर<br>इंटेलिजेंस<br>रिपोर्ट</div>'),
        (r'<div class="cov-sub">.*?</div>', '<div class="cov-sub">आपके करियर के अगले अध्याय की<br>आपकी अपनी योजना</div>'),
        (r'<div class="cov-name2">.*?</div><div class="cov-born">.*?</div>',
         f'<div class="cov-name2">{name}</div><div class="cov-born">{born}</div>'),
        (r'Report prepared \d+ \w+ \d{4}', f"रिपोर्ट तैयार हुई: {prepared}"),
        (r'<h2 class="head">Thank you, .*?</h2>', f'<h2 class="head">धन्यवाद, {first}</h2>'),
        (r'<div class="kundli">.*?(?=\n  <p class="lead" style="margin-top:14px)', kundli),
        # archetype matrix
        (r'<h2 class="action">An? [^<]*high autonomy, building over leading\.</h2>', f'<h2 class="action">आपका व्यक्तित्व: {arch_hi}</h2>'),
        (r'<rect x="155" y="30" width="110" height="110" fill="rgba\(201,163,78,\.13\)"/>', tint),
        (r'<g font-family="Inter,sans-serif" font-size="10" fill="#A79A7E" text-anchor="middle">\s*<text x="100" y="92">.*?<circle cx="210" cy="113" r="3\.2" fill="#B9862E"/>', cells),
        (r'<span class="lt"><b>Your quadrant\.</b>.*?</span>', lt("आपका हिस्सा।", _CELL_TEXT[quad][0])),
        (r'<span class="lt"><b>Nearest stretch\.</b>.*?</span>', lt("सबसे नज़दीकी अगला रूप।", f"{runner_hi}। यह छलांग नहीं, स्वाभाविक अगला कदम है।")),
        (r'<div class="take"><b>Where you sit</b>.*?</div>', f'<div class="take"><b>आपकी जगह</b>{_CELL_TEXT[quad][1]} आपके सबसे पास का दूसरा रूप: {runner_hi}।</div>'),
        # decision style
        (r'<h2 class="action">[^<]*<span style="white-space:nowrap">.*?</h2>', f'<h2 class="action">{_DECISION_HEAD[(ds["deliberate"], ds["evidence"])]}</h2>'),
        (r'<span class="lt"><b>When others push for speed</b>.*?</span>', lt("जब दूसरे जल्दी मचाएँ:", ds_speed)),
        (r'You sit firmly in deliberate-evidence\. Strength on big calls; watch the cost on small ones\.', ds_read),
        # the big question
        (r'<h2 class="head" style="font-size:clamp\(26px,7vw,34px\);margin-top:16px">.*?</h2>',
         '<h2 class="head" style="font-size:clamp(24px,6.6vw,30px);margin-top:16px">शायद अब आपको और <span style="color:var(--gold2)">ज़्यादा</span> काम करने की ज़रूरत न हो।</h2>'),
        (r'It may require you to work <b style="color:var\(--ink\)">differently</b>\.', 'ज़रूरत हो सकती है <b style="color:var(--ink)">अलग तरीके से</b> काम करने की।'),
        # current mahadasha
        (r'A period for converting experience into leverage — .*?this year\.', f"इस दौर का मतलब: {about} {use}"),
        (r'A Saturn-ruled major period — restructuring and building on foundations already laid, not sudden expansion\.',
         f'अभी आपकी {md_hi} की महादशा चल रही है, जो {p["phase"]["ends"]} के आसपास पूरी होगी।'),
        (r'You are mid-way through a consolidation period\.', f"आपका मौजूदा दौर: {phase_hi}।"),
        (r'<svg viewBox="0 0 320 210"[^>]*aria-label="Career journey arc">.*?</svg>', _arc_svg(p)),
        (r'<svg viewBox="0 0 320 130".*?</svg>', _phase_svg(p)),
        (r'<span class="lt"><b>Behind you</b>.*?</span>', lt("जो पीछे है:", behind)),
        (r'<span class="lt"><b>Ahead of you</b>.*?</span>', lt("जो आगे है:", ahead)),
        (r'A Saturn-ruled major period rewards restructuring over sudden leaps — .*?not to sprint\.', f"{md_hi} की महादशा का इशारा: {use}"),
        (r'Enough of the phase remains to reposition deliberately before the next expansion opens\.', read),
        (r'<svg viewBox="0 0 320 210"[^>]*aria-label="Three year roadmap">.*?</svg>', _roadmap_svg(peak)),
        # job or own work
        (r'A genuine but measured pull toward autonomy\..*?where the decisions are yours\."', _LEAN_TEXT[p["entrepreneurial"]["label"]]),
        (r'(?<=<div class="ch">The read for you</div>)<p>.*?</p>', f"<p>{combined}</p>"),
        # life stages
        (r'<p class="lead" style="margin-top:12px">The pattern is a long, rising curve.*?</p></div>', _decades_html(bands)),
        (r'Your leverage likely peaks between 45 and 55\.', life[0]),
        (r'<svg viewBox="0 0 300 200"[^>]*aria-label="Life stage momentum bars">.*?</svg>', _life_svg(bands)),
        (r'The 45–55 bars stand tallest — your highest-leverage decade\.', life[1]),
        (r'Depth banked at 40–45 is what makes that peak pay\.', life[2]),
        (r'The next ten years are your highest-leverage window — spend them deliberately\.', life[3]),
        # summary
        (r'<b>You are an? [^<]*</b> — strongest with complexity, ownership and time\.', f"<b>आपका व्यक्तित्व: {arch_hi}।</b> {ARCHETYPE_BLURB_HI[arch]}"),
        (r'Your next chapter rewards <b>positioning over effort</b>\.', "अगले अध्याय में <b>ज़्यादा मेहनत से ज़्यादा सही जगह</b> का फल मिलेगा।"),
        (r'<b>Year 2 ahead</b> may most reward a larger move\.', f"बड़े कदम का सबसे अच्छा फल <b>साल {peak}</b> में मिल सकता है।"),
        (r'Your sweet spot is <b>high-autonomy, high-ownership</b> work\.', f"आपकी सही जगह वह है जहाँ ये मिलें: <b>{need[0]} और {need[1]}</b>।"),
        (r'Your patience is an <b>edge</b> — protect it from over-absorbing\.', f"आपकी <b>बढ़त</b>: {edge}। इसे बनाए रखें।"),
    ]


_GRAHA = {"Sun": "सू", "Moon": "चं", "Mars": "मं", "Mercury": "बु", "Jupiter": "गु", "Venus": "शु", "Saturn": "श",
          "Rahu": "रा", "Ketu": "के"}


_SEGMENT = re.compile(r">([^<>]+)<")
_SKIP = re.compile(r"<(script|style)\b[^>]*>.*?</\1>|<!--.*?-->", re.S | re.I)


def render_career_intelligence_hi(payload: dict) -> str:
    html = ci.render_career_intelligence(payload)
    html = re.sub(r"<title>.*?</title>", "<title>करियर इंटेलिजेंस रिपोर्ट</title>", html, count=1)
    done = []

    def hold(text):
        done.append(text)
        return f"\x00{len(done) - 1}\x00"

    html = _SKIP.sub(lambda m: hold(m.group(0)), html)
    for pattern, hindi in _chart_blocks(payload):
        html, n = re.subn(pattern, lambda _m, h=hindi: hold(h), html, flags=re.S)
        if n != 1:
            logger.error("[career_intelligence_hi] block matched %s times: %s", n, pattern[:70])

    blurb, bands = payload["archetype"]["blurb"], payload["life_stage"]
    first_peak = max(bands, key=lambda b: b["score"])["band"]        # the income line on page 2 names only the first of tied bands
    peak, tops = _peak_bands(bands)

    def swap(m):
        raw = m.group(1)
        text = re.sub(r"\s+", " ", unescape(raw)).strip()
        if not re.search("[A-Za-z]", text) or "\x00" in text:
            return m.group(0)
        hindi = ARCHETYPE_BLURB_HI[payload["archetype"]["name"]] if text == blurb else translate(text)
        if hindi is None:
            if text != "Axtroshastra":
                logger.error("[career_intelligence_hi] no Hindi for: %s", text[:120])
            return m.group(0)
        if len(tops) == len(bands):
            hindi = hindi.replace(f"सबसे ऊँचा दौर {first_peak} की उम्र के आसपास।", f"{peak} की उम्र में रफ़्तार एक-सी रहती है।")
        hindi = hindi.replace(first_peak, peak)
        lead = " " if raw[:1].isspace() and hindi[:1] != ":" else ""
        return f">{lead}{escape(hindi, quote=False)}{' ' if raw[-1:].isspace() else ''}<"

    html = _SEGMENT.sub(swap, html)
    html = re.sub(r'aria-label="([^"]*)"', lambda m: f'aria-label="{ARIA.get(unescape(m.group(1)), m.group(1))}"', html)
    html = re.sub(r"\x00(\d+)\x00", lambda m: done[int(m.group(1))], html)
    html = html.replace('<html lang="en">', '<html lang="hi">', 1)
    html = re.sub(r'<link href="https://fonts\.googleapis\.com[^>]*>', FONTS, html, count=1)
    return html.replace("</head>", CSS + "\n</head>", 1)
