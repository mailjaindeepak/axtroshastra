"""Build the SAMPLE reports shown on the Marriage, Business Growth (EN + HI) and Career Intelligence (HI) pages.

    python tools/make_report_samples.py pdf       # needs the app's deps + headless Chrome (run under WSL/Linux)
    python tools/make_report_samples.py images    # needs PyMuPDF (pip install pymupdf); turns each PDF page into a JPG
    Add sample names after the step to build only those, e.g. "pdf career-intel-sample-hi".

Writes static/<name>.pdf and static/<name>-NN.jpg. The page list is written out by hand in pages/*.html, so if a page count
changes, add or remove <img> lines there (tests/test_report_samples.py checks this).

Each sample is the REAL production render of a fixed chart. One thing differs from a paid report: WORDING below is applied
to the visible text, because the samples are ad-facing and must follow CLAUDE.md 5b (no health vocabulary, Karka not Cancer)."""
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC = os.path.join(ROOT, "static")
IMG_WIDTH = 650

WORDING = {
    "en": [
        ("nothing to remedy", "nothing to fix"), ("Remedies", "Upay"), ("REMEDIES", "UPAY"), ("remedies", "upay"), ("remedy", "upay"),
        ("delay-pressure", "delay"), ("with zero pressure", "with no obligation"),
        ("outside pressure that is easing", "outside headwinds that are easing"), ("outside pressure", "outside headwinds"),
        ("how you take pressure", "how you respond when stakes rise"), ("how they carry pressure", "how they carry responsibility"),
        ("that pressure", "that phase"), ("The pressure lifts", "The load lifts"),
        ("money worry", "money doubts"), ("a steadier worry about money", "more second-guessing about money"), ("Adds worry", "Adds doubt"),
        ("a little calm", "a little direction"), ("Cancer", "Karka"),
        # typos that come from the report code itself (paid reports have them too; drop these once fixed there)
        ("in love..", "in love."), ("As the Venus: period", "As the Venus period"), ("Venus:'s window", "Venus's window"),
        ("Venus: drives", "Venus drives"),
        # Life Blueprint
        ("decisions made under pressure", "decisions made in a hurry"), ("timing pressure", "push on timing"), ("heavier pressure that rewards", "heavier work that rewards"),
        ("under pressure", "when stakes rise"), ("to stop worrying and decide", "to decide"), ("feels calmer", "feels easier"),
        ("Any medical, fertility or pregnancy diagnosis", "Anything about fertility or pregnancy"),
    ],
    "hi": [("चिंता", "उलझन"), ("तनाव", "खिंचाव"), ("सेहत", "दिनचर्या"), ("स्वास्थ्य", "देखभाल"),
           ("Venus: दौर", "शुक्र का दौर"), ("Venus: का दौर", "शुक्र का दौर"), ("शुक्र: इस दौर", "शुक्र इस दौर")],
}
# "medical" is allowed once: the standard "not legal, medical or financial advice" disclaimer.
BANNED = re.compile(r"\b(cancer|remed\w*|health\w*|wellness|stress\w*|anxi\w*|worr\w*|pressure|doctor\w*|hospital|surger\w*|disease\w*|illness\w*|"
                    r"diagnos\w*|symptom\w*|therap\w*|heal(?:ing|s|ed)?|mental\w*|depress\w*|calm\w*|medical(?! or financial advice))\b"
                    r"|कैंसर|चिंता|तनाव|सेहत|स्वास्थ्य|बीमार|इलाज|मानसिक", re.I)


def reword(html: str, lang: str) -> str:
    """Apply WORDING to visible text only (never to tags, CSS or scripts), then refuse the result if a banned word is left."""
    out, seen, skip = [], [], None
    for part in re.split(r"(<[^>]+>)", html):
        tag = re.match(r"<(/?)(style|script)\b", part, re.I)
        if tag:
            skip = None if tag.group(1) else tag.group(2)
        elif not part.startswith("<") and not skip:
            for old, new in WORDING[lang]:
                part = part.replace(old, new)
            seen.append(part)
        out.append(part)
    left = BANNED.findall(re.sub(r"\s+", " ", " ".join(seen)))
    if left:
        raise SystemExit(f"health vocabulary still in the {lang} sample, nothing written: {left}")
    return "".join(out)


def payloads() -> dict:
    from datetime import datetime

    from career_intelligence_report import compute_career_intelligence
    from engine import compute_report
    from products import compute_blueprint, compute_vyapar

    def prep(report, lang, dob, tob, place):
        report["meta"].update(lang=lang, _birth={"dob": dob, "tob": tob, "tz": 5.5}, place=place)
        return report

    def marriage(lang, name, dob, tob, lat, lon, female, tq, place):
        return "marriage", prep(compute_report(name=name, dob=dob, tob=tob, tz_offset_hours=5.5, lat=lat, lon_geo=lon, female=female,
                                               time_quality=tq, place=place), lang, dob, tob, place)

    def vyapar(lang, name):
        return "vyapar", prep(compute_vyapar(name, "1987-10-06", "09:25", 5.5, 26.9124, 75.7873), lang, "1987-10-06", "09:25", "Jaipur, Rajasthan")
    return {
        "mv2s-en": marriage("en", "Ashiyana", "2000-10-01", "23:50", 22.8046, 86.2029, True, "T0", "Jamshedpur, Jharkhand"),
        "mv2s-hi": marriage("hi", "अमृतियांशु", "2004-07-07", "01:00", 27.1767, 78.0081, False, "T2", "Agra, Uttar Pradesh"),
        "vyapar-sample": vyapar("en", "Rohit Verma"),
        "vyapar-sample-hi": vyapar("hi", "राज"),
        "career-intel-sample-hi": ("career_intelligence", prep(compute_career_intelligence(     # same chart as the English sample
            "राजेश मेनन", "1972-03-14", "10:30", 5.5, 12.9716, 77.5946, place="बेंगलुरु", as_of=datetime(2026, 12, 24)),
            "hi", "1972-03-14", "10:30", "बेंगलुरु")),
        # a made-up person, not a customer; the page says so
        "life-blueprint-sample": ("blueprint", prep(compute_blueprint("Meera Iyer", "1991-08-19", "07:40", 5.5, 18.5204, 73.8567),
                                                    "en", "1991-08-19", "07:40", "Pune, Maharashtra")),
        "life-blueprint-sample-hi": ("blueprint", prep(compute_blueprint("मीरा अय्यर", "1991-08-19", "07:40", 5.5, 18.5204, 73.8567),
                                                       "hi", "1991-08-19", "07:40", "पुणे, महाराष्ट्र")),
    }


NAMES = ("mv2s-en", "mv2s-hi", "vyapar-sample", "vyapar-sample-hi", "career-intel-sample-hi")
# Samples that show only some pages: the images are kept for these page numbers and the full PDF is not published.
PICKS = {"life-blueprint-sample": (1, 4, 5, 6, 7, 11, 25, 27, 29, 41),
         "life-blueprint-sample-hi": (1, 4, 5, 6, 8, 10, 25, 27, 34, 39)}


def build_pdfs(names) -> None:
    os.environ["NARRATIVE_ENABLED"] = "0"                     # built-in text only: repeatable, no LLM call
    sys.path[:0] = [ROOT, os.path.join(ROOT, "db")]
    import api
    import pdfgen
    done = {}
    for name, (product, payload) in payloads().items():
        if name not in names:
            continue
        pdf = pdfgen.generate(reword(api._render_for(product, payload), payload["meta"]["lang"]))
        if not pdf:
            raise SystemExit(f"{name}: Chrome was not found or failed (set CHROME_BIN); nothing written")
        done[name] = pdf
    for name, pdf in done.items():                            # all or nothing
        with open(os.path.join(STATIC, name + ".pdf"), "wb") as f:
            f.write(pdf)
        print("wrote", name + ".pdf", len(pdf), "bytes")


def build_images(names) -> None:
    import fitz
    for name in names:
        for old in glob.glob(os.path.join(STATIC, name + "-[0-9][0-9].jpg")):
            os.remove(old)
        with fitz.open(os.path.join(STATIC, name + ".pdf")) as doc:
            for i, page in enumerate(doc, 1):
                if i not in PICKS.get(name, range(1, len(doc) + 1)):
                    continue
                zoom = IMG_WIDTH / page.rect.width
                page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False).save(os.path.join(STATIC, f"{name}-{i:02d}.jpg"), jpg_quality=85)
            print(name, len(doc), "pages in the report")
        if name in PICKS:
            os.remove(os.path.join(STATIC, name + ".pdf"))


if __name__ == "__main__":
    step = sys.argv[1] if len(sys.argv) > 1 else ""
    if step not in ("pdf", "images") or set(sys.argv[2:]) - set(NAMES) - set(PICKS):
        raise SystemExit(__doc__)
    {"pdf": build_pdfs, "images": build_images}[step](sys.argv[2:] or [*NAMES, *PICKS])
