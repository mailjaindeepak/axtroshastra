"""Pictures of three real pages of the US sample report, shown on /us/numerology next to the form and in "What you get".

    python tools/make_us_sample_thumbs.py          (needs PyMuPDF and Pillow; dev machine only, not a server dependency)

Cut from static/numerology-sample-us.pdf, so they always match the sample a visitor can open. Run it again after
tools/make_numerology_sample.py --us, and commit the three JPGs."""
import os

import fitz
from PIL import Image

STATIC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")
# (file name, page number, heading that must be on the page, top of the 3:4 crop in points)
PAGES = [("core-numbers", 2, "Core Numbers", 105), ("strengths", 8, "Strengths & Blind Spots", 105),
         ("timeline", 14, "Personal Timeline", 58)]
W, H = 480, 640


def main():
    doc = fitz.open(os.path.join(STATIC, "numerology-sample-us.pdf"))
    for name, no, heading, top in PAGES:
        page = doc[no - 1]
        if heading not in " ".join(page.get_text().split()):
            raise SystemExit(f"page {no} is not '{heading}': the sample changed, update PAGES")
        w = page.rect.width
        pix = page.get_pixmap(dpi=300, clip=fitz.Rect(0, top, w, top + w * H / W))
        out = os.path.join(STATIC, f"numerology-us-page-{name}.jpg")
        Image.frombytes("RGB", (pix.width, pix.height), pix.samples).resize((W, H), Image.LANCZOS).save(
            out, quality=80, optimize=True, progressive=True)
        print("wrote", os.path.basename(out), os.path.getsize(out), "bytes")


if __name__ == "__main__":
    main()
