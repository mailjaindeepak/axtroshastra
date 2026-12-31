"""Generate the US Career Intelligence pages from the India ones (US decisions: docs/usd-pages-plan.md).

    pages/career-intelligence.html     -> pages/us-career-intelligence.html      /us/career-intelligence     (free preview, then pay)
    pages/career-intelligence-v3.html  -> pages/us-career-intelligence-v2.html   /us/career-intelligence-v2  (form, then pay; no preview)
    static/tv-ci.json                  -> static/tv-ci-us.json                   the preview copy of the first page

Run from the repo root after any change to those files or to the USD price: python tools/build_us_career_pages.py .
Then run tests/test_us_career_intelligence.py. Every replacement must match exactly the expected number of times, or
the script stops, so an India edit can never leave a rupee price or an Indian phone rule on a US page.
"""
import json
import re
import sys

repo = sys.argv[1]
sys.path.insert(0, repo)
import markets  # noqa: E402  (the price comes from markets.USD_PRICES, never typed here)

PRODUCT = "career_intelligence"
PRICE = markets.format_amount(markets.USD_PRICES[PRODUCT], "USD")
LIST = markets.format_amount(markets.USD_LIST_PRICES[PRODUCT], "USD")
VALUE = PRICE[1:]                                   # the bare number the ad events want
SITE = "https://www.axtroshastra.com"


class Page:
    def __init__(self, name):
        self.name = name
        self.s = open(f"{repo}/pages/{name}", encoding="utf-8-sig").read()

    def rep(self, a, b, n=1):
        c = self.s.count(a)
        if c != n:
            sys.exit(f"{self.name}: expected {n} x {a[:90]!r}, found {c}")
        self.s = self.s.replace(a, b)

    def rep_re(self, pat, b, n=1):
        self.s, c = re.subn(pat, lambda _m: b, self.s, flags=re.S)
        if c != n:
            sys.exit(f"{self.name}: expected {n} x /{pat[:90]}/, found {c}")

    def write(self, name):
        for bad in ("₹", "INR", "hreflang", "axlang\"", "+91'", "UPI", "/hi/", "AX-EXPLORE"):
            if bad in self.s:
                sys.exit(f"{name}: {bad!r} is still on the page")
        open(f"{repo}/pages/{name}", "w", encoding="utf-8", newline="\n").write(self.s)
        print("wrote pages/" + name, len(self.s))


# ---------------------------------------------------------------- pieces both pages share
DD = '          <input id="f-dd" type="text" inputmode="numeric" maxlength="2" placeholder="DD" required aria-label="Date" autocomplete="off">\n'
MM = '          <select id="f-mm" required aria-label="Month"><option value="" disabled selected hidden>Month</option></select>\n'

# Email required, WhatsApp optional with its own country code (same fields and ids as pages/us-life-blueprint.html).
CC_BOX = ('<div class="wa-wrap"><span>+</span><input id="f-cc" type="tel" inputmode="numeric" autocomplete="tel-country-code" maxlength="4" '
          'placeholder="1" aria-label="Country code" style="width:3.4em;flex:0 0 auto;padding:13px 6px 13px 2px;border-right:1px solid var(--line);border-radius:0">'
          '<input id="f-whatsapp" type="tel" inputmode="numeric" autocomplete="tel-national" maxlength="16" placeholder="415 555 0123"></div>')


def contact_fields(hints):
    def hint(i):
        return f'\n        <div class="field-hint" id="{i}" role="alert"></div>' if hints else ""
    return ('<div class="field">\n        <label for="f-email">Email</label>\n'
            '        <input id="f-email" type="email" autocomplete="email" maxlength="254" placeholder="you@example.com" required>\n'
            '        <div class="field-sub">We will email your report link and PDF here.</div>' + hint("f-email-hint") + '\n      </div>\n'
            '      <div class="field">\n        <label for="f-whatsapp">WhatsApp number <span style="font-weight:500;opacity:.7">(optional)</span></label>\n        '
            + CC_BOX + hint("f-wa-hint") + '\n      </div>\n')


CONTACT_JS = r"""function axNormEmail(v){
  var e = String(v || '').trim();
  return /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(e) && e.length <= 254 ? e : null;
}
/* Optional WhatsApp: '' -> null, a plausible number -> '+<cc> <number>' (the server keeps the country code as typed,
   markets.intl_phone_parts), anything else -> 'invalid'. No default country: an empty code is an error, never a guess. */
function axIntlPhone(cc, num){
  var n = String(num || '').replace(/\D/g, '');
  if(!n) return null;
  var c = String(cc || '').replace(/\D/g, '');
  if(!c || c.length > 3 || c.charAt(0) === '0') return 'invalid';
  if(String(num).indexOf('+') !== -1) return 'invalid';          // a country code typed into the number box
  if(n.charAt(0) === '0') n = n.slice(1);                       // trunk prefix (UK, AU, ...)
  if(n.length < 6 || c.length + n.length < 10 || c.length + n.length > 15) return 'invalid';
  if(c === '1' && !/^[2-9]\d{9}$/.test(n)) return 'invalid';     // US/Canada
  if(c === '91' && !/^[6-9]\d{9}$/.test(n)) return 'invalid';    // India mobile
  return '+' + c + ' ' + n;
}
"""


def shared(p):
    p.rep('<meta name="viewport" content="width=device-width, initial-scale=1.0">',
          '<meta name="viewport" content="width=device-width, initial-scale=1.0">\n<meta name="ax-market" content="us">')
    p.rep_re(r'<link rel="alternate" hreflang="[^\n]*\n', "", 3)
    p.rep(DD + MM, MM + DD)                         # Month, Day, Year
    p.rep('aria-label="Date" autocomplete="off"', 'aria-label="Day" autocomplete="off"')
    p.rep(".dob-row select{padding:13px 8px}", ".dob-row select{padding:13px 8px}\n.dob-row #f-mm{flex:1 1 0;min-width:0}")
    p.rep('placeholder="City (e.g., Bengaluru)"', 'placeholder="City (US or India)"')
    p.rep("/api/city-suggest?q=", "/api/city-suggest?market=us&q=")
    p.rep("City not found — pick your nearest bigger city/district.", "Place not found. Choose the nearest town or city.")
    p.rep("sessionStorage.setItem('axtro_contact',", "sessionStorage.setItem('axtro_contact_us',")   # never mixed with an India page's contact


# ---------------------------------------------------------------- 1. the page with the free preview
p = Page("career-intelligence.html")
shared(p)
p.rep(f'content="{SITE}/en/career-intelligence"', f'content="{SITE}/us/career-intelligence"')       # og:url; canonical stays /en/ (owner)
p.rep("A personalised analysis of your career strengths", "A personalized analysis of your career strengths", 2)
p.rep_re(r'<div id="axlang" data-axlang="en">.*?</div><style>.*?</style>\n', "")
p.rep("Personalised | In Depth | A Vedic career reading.", "Personalized | In Depth | A Vedic career reading.")
p.rep_re(r'<div class="field">\n        <label for="f-whatsapp">.*?on this number</div>\n      </div>\n', contact_fields(hints=False))
p.rep('<p class="btn-note">Free Preview | Delivered on screen</p>',
      f'<p class="btn-note">Free preview | Full report {PRICE} | No card needed now</p>')
p.rep('Report delivered on <b>Screen</b>', 'Report on <b>screen + PDF by email</b>')
p.rep("Your Birth Chart (Kundli)", "Your Vedic Birth Chart (Kundli)")
p.rep("Current Mahadasha</div>", "Current major period (Mahadasha)</div>")
p.rep("<!--AX-EXPLORE-PREVIEW:career-intelligence-->\n", "")                                        # every report it links to is sold in rupees
p.rep("<!--AX-EXPLORE:career-intelligence-->\n\n", "")
p.rep("your report is personalised to your birth details", "your report is personalized to your birth details")
p.rep("₹999</s> ₹499</button>", f"{LIST}</s> {PRICE}</button>")

# No customer quotes or star rating on a US page (owner, 18 Dec 2026): only the live report count.
p.rep("Loved by professionals", "Trusted by readers")
p.rep("<h2>You're in good company</h2>", "<h2>15,000+ reports generated</h2>")
p.rep('      <div class="stat-tile"><div class="n">4.7<span class="star">★</span></div><div class="c">average rating</div></div>\n', "")
p.rep_re(r'    <div class="revs" id="revsTrack">.*?<p class="revs-hint">[^\n]*\n', "")

p.rep("""    <div class="block">
      <h3>No astrologer's opinion. Just calculation.</h3>""", """    <div class="block">
      <h3>Not a sun-sign horoscope. Your full chart.</h3>
      <p>A sun-sign horoscope is the same for millions of people. This report uses Vedic (sidereal) astrology and is built from your own date, time and place of birth: your rising sign, your planets and your planetary periods (dashas).</p>
    </div>

    <div class="block">
      <h3>No astrologer's opinion. Just calculation.</h3>""")
p.rep("when the odds favour a move", "when the odds favor a move")
p.rep("<h3>Built by IIT–IIM engineers.</h3>\n      <p>That's why", "<h3>Built by IIT–IIM engineers.</h3>\n      <p>The IITs and IIMs are among India's top engineering and business schools. That's why")

# The India text says other sites assume noon. So do we when no time is given, so the US page says what we really do.
p.rep('    <p class="stat-cap">30–40% of people don\'t know their exact birth time</p>\n', "")
p.rep("<h2>Don't know your exact birth time? <em>This is exactly our specialty.</em></h2>",
      "<h2>Don't know your exact birth time? <em>You can still get a report.</em></h2>")
p.rep_re(r"<p>A ±15-minute difference can change.*?</p>",
         "<p>A 15-minute difference can change what your chart indicates, so use your birth certificate if you can. With a rough time we use the "
         "middle of that part of the day, and with no time at all we use 12 noon. Read the timing in that report as approximate.</p>")
p.rep("Yes. With an approximate time we can still find the windows (with a slightly wider range).",
      "Yes. Pick a rough part of the day, or \"No idea at all\". The rising sign and the timing in your report are then approximate.")
p.rep("""    <details>
      <summary>When will I get the report?</summary>""", f"""    <details>
      <summary>Why is my sign different from my usual horoscope?</summary>
      <div class="a">Western astrology uses the tropical zodiac, tied to the seasons. Vedic astrology uses the sidereal zodiac, tied to the star positions, about 24 degrees apart today. So your Vedic sign is often one sign earlier than the one you know. This report uses the Vedic one.</div>
    </details>
    <details>
      <summary>What does it cost?</summary>
      <div class="a">{PRICE} (USD), one-time, paid securely by card. No subscription.</div>
    </details>
    <details>
      <summary>When will I get the report?</summary>""")
p.rep("You also get a PDF download and a WhatsApp copy.", "You can download the PDF, and we email you the report link and PDF.")
p.rep("No spam calls — we don't sell your number to any astrologer.", "No spam, and we never sell your details.")
p.rep("Your kundli is being computed right now — not templates.", "Your birth chart is being calculated right now.")
p.rep("Building your kundli…", "Building your birth chart…")
p.rep("Building your Vimshottari dasha timeline…", "Building your planetary-period (dasha) timeline…")

# dates the American way
p.rep("var s = d + ' ' + (months[m]||'') + ' ' + y;", "var s = (months[m]||'') + ' ' + d + ', ' + y;")
p.rep("'Report prepared ' + d.getDate() + ' ' + months[d.getMonth()] + ' ' + d.getFullYear()",
      "'Report prepared ' + months[d.getMonth()] + ' ' + d.getDate() + ', ' + d.getFullYear()")
p.rep("dobParts[2]+'-'+dobParts[1]+'-'+dobParts[0]", "dobParts[1]+'/'+dobParts[2]+'/'+dobParts[0]")
p.rep("/static/tv-ci.json", "/static/tv-ci-us.json")
p.rep("toLocaleString('en-IN')", "toLocaleString('en-US')", 2)
p.rep("""      '<div class="ps-proof">' +
        '<div class="ps-proof-h">'+mc.proof.heading+'</div>' +
        '<div class="ps-proof-list">'+reviewsHtml+'</div>' +
""", """      '<div class="ps-proof">' +
""")
p.rep_re(r"  var reviewsHtml = mc\.proof\.reviews\.map.*?\.join\(''\);\n", "")

# submit: email required, WhatsApp optional, and a missing birth time is asked for, never guessed (CLAUDE.md §1)
p.rep_re(r"  var waPhone = axNormPhone\([^\n]*\n[^\n]*valid 10-digit WhatsApp[^\n]*\n",
         """  var q = timeQuality();
  if(q.tq === 'T0' && !q.tob){ alert('Please fill in the hour, minute and AM/PM, or tick "Not sure of your exact Birth Time?".'); document.getElementById('f-hh').focus(); return; }
  if(q.tq === 'T2' && !q.band){ alert('Please choose a rough birth time, or "No idea at all".'); document.getElementById('f-approx').focus(); return; }
  var axEmail = axNormEmail(document.getElementById('f-email').value);
  if(!axEmail){ alert('Please enter a valid email address.'); document.getElementById('f-email').focus(); return; }
  var waPhone = axIntlPhone(document.getElementById('f-cc').value, document.getElementById('f-whatsapp').value);
  if(waPhone === 'invalid'){ alert('Please check your WhatsApp number and country code (1 for the US), or leave it empty.'); document.getElementById('f-whatsapp').focus(); return; }
""")
p.rep("  var q = timeQuality();\n\n  var steps", "\n  var steps")
p.rep("        phone: waPhone,\n", "        phone: waPhone,\n        email: axEmail,\n")
p.rep("AX_CONTACT = {phone: waPhone, email: null};", "AX_CONTACT = {phone: waPhone, email: axEmail};")
p.rep("sessionStorage.getItem('axtro_contact')", "sessionStorage.getItem('axtro_contact_us')")
p.rep("if(AX_CONTACT && !AX_CONTACT.phone)", "if(AX_CONTACT && !AX_CONTACT.email)")
p.rep("asked\n   only once the buyer is ready to unlock — same pattern as pages/milan.html. */", "typed in the main form. */")
p.rep("WhatsApp (required) + email (optional)", "email (required) + WhatsApp (optional)")
p.rep_re(r"function axNormPhone\(v\)\{.*?\n\}\n", CONTACT_JS)
p.rep("{contact: AX_CONTACT.phone, email:", "{contact: (AX_CONTACT.phone || '').replace(/\\s/g, ''), email:")
p.rep("  try{ localStorage.setItem('axtro_rid', REPORT_ID); }catch(e){}\n",
      "  if(order.error || !order.razorpay_order_id){ alert('Payment setup issue — please try again in a moment.'); return; }\n"
      "  try{ localStorage.setItem('axtro_rid', REPORT_ID); }catch(e){}\n")
p.rep("{currency:'INR',value:499}", f"{{currency:'USD',value:{VALUE}}}")
p.rep("{value:499,currency:'INR'}", f"{{value:{VALUE},currency:'USD'}}")
p.rep("currency:'INR',value:499}", f"currency:'USD',value:{VALUE}}}")
p.rep("<s>₹999</s> ₹499</span>", f"<s>{LIST}</s> {PRICE}</span>")
p.rep_re(r"<script>\n/\* Keep the typed birth details across the English <-> Hindi switch.*?</script>\n", "")   # no Hindi twin
p.write("us-career-intelligence.html")

# the preview's copy
tv = json.load(open(f"{repo}/static/tv-ci.json", encoding="utf-8"))
assert tv["trust"][1]["n"].startswith("4.7") and len(tv["trust"]) == 3
tv["trust"][1] = {"n": "55+", "l": "Pages"}
tv["locked"]["questions"][0]["d"] = "Planetary periods (dashas) for promotion, role change or new direction."
tv["locked"]["questions"][1]["d"] = "The ruler of your career house, Saturn's movement and the stability–growth trade-off in your chart."
tv["locked"]["questions"][2]["d"] = "Upcoming planetary periods and Jupiter transits that open career doors."
tv["locked"]["questions"][4]["d"] = "Entrepreneurial score, independence index and what your chart favors."
struck = f'<s style="opacity:.7;font-weight:600">{LIST}</s> {PRICE}'
tv["cta"].update(text=f"Unlock My Complete Career Reading — {struck}", sub="Personalized using your exact birth details", sticky=f"Unlock · {struck}")
tv["proof"].update(heading="", reviews=[])
raw = json.dumps(tv, ensure_ascii=False, indent=2) + "\n"
if "₹" in raw:
    sys.exit("tv-ci-us.json: a rupee sign is left")
open(f"{repo}/static/tv-ci-us.json", "w", encoding="utf-8", newline="\n").write(raw)
print("wrote static/tv-ci-us.json")


# ---------------------------------------------------------------- 2. the direct-order page (India v3)
p = Page("career-intelligence-v3.html")
shared(p)
p.rep("<!-- Test variant of /en/career-intelligence (docs/career-intelligence-v3-page-spec.md): never ranked, never in the sitemap. -->",
      "<!-- US twin of /en/career-intelligence-v3, generated by tools/build_us_career_pages.py: never ranked, never in the sitemap. -->")
p.rep(f"{SITE}/en/career-intelligence-v3", f"{SITE}/us/career-intelligence-v2", 2)                  # canonical (its own, like the India v3) + og:url
p.rep_re(r'<div id="axlang" data-axlang="en">.*?</div>\n', "")
p.rep("i-indian-rupee", "i-dollar", 3)
p.rep('<path d="m14 20-8-8h4c5.333 0 5.333-8 0-8" /> <path d="M6 4h12" /> <path d="M6 8h12" />',
      '<circle cx="12" cy="12" r="10" /> <path d="M16 8h-6a2 2 0 1 0 0 4h4a2 2 0 1 1 0 4H8" /> <path d="M12 18V6" />')
p.rep('<span class="mrp">MRP <s>₹999</s></span>', f'<span class="mrp"><s>{LIST}</s></span>', 2)
p.rep("<b>₹499</b>", f"<b>{PRICE}</b>")
p.rep("Get my report for ₹499", f"Get my report for {PRICE}")
p.rep('<p class="price">₹499 ', f'<p class="price">{PRICE} ')
p.rep("The Career Intelligence Report reads your birth chart and answers", "The Career Intelligence Report reads your Vedic birth chart and answers")
p.rep("an interview, a review or a CV.", "an interview, a review or a resume.")
p.rep("Whether your chart favours staying", "Whether your chart favors staying")
p.rep("using the Lahiri ayanamsa, the standard most Indian kundlis follow.",
      "using the sidereal zodiac with the Lahiri ayanamsa, the standard most Vedic charts follow.")
p.rep("Classical Vedic rules on dashas, transits and the career houses", "Classical Vedic rules on planetary periods (dashas), transits and the career houses")
p.rep("Compare it with any Lahiri kundli you already have, or show it to an astrologer you trust.",
      "Compare it with any Vedic chart (kundli) that uses the Lahiri ayanamsa, or show it to a Vedic astrologer you trust.")
p.rep("The sample person's kundli, in the North Indian style.", "The sample person's birth chart (kundli), in the North Indian style.")
p.rep("Built by IIT and IIM alumni, managed by ACubeD Global.",
      "Built in India by alumni of the IITs and IIMs, among the country's top engineering and business schools. Managed by ACubeD Global.")
p.rep('WhatsApp <a href="https://wa.me/919599827297">+91 95998 27297</a> or email <a href="mailto:support@axtroshastra.com">support@axtroshastra.com</a>, before or after you buy.',
      'Email <a href="mailto:support@axtroshastra.com">support@axtroshastra.com</a> or WhatsApp <a href="https://wa.me/919599827297">+91 95998 27297</a>, before or after you buy.')
p.rep("Razorpay handles it. We never see or store your card number, CVV or UPI PIN.",
      "You pay in US dollars. Razorpay, our payment provider, handles it. We never see or store your card number or CVV.")
p.rep("Download the PDF, and we send a copy to your WhatsApp.", "Download the PDF, and we email you a copy.")
p.rep('data-ev="pay_499_retry">Continue to payment, ₹499', f'data-ev="pay_usd_retry">Continue to payment, {PRICE}')
p.rep('data-ev="pay_499">Pay ₹499 and get my report', f'data-ev="pay_usd">Pay {PRICE} and get my report')
p.rep_re(r'<div class="field">\n        <label for="f-whatsapp">.*?id="f-wa-hint" role="alert"></div>\n      </div>\n', contact_fields(hints=True))
p.rep("No. There are no sales calls and we don't pass your number to astrologers. You may get WhatsApp messages about this report, including a reminder if you leave the order unfinished.",
      "No. There are no sales calls and we don't pass your details to astrologers. You may get emails about this report, or WhatsApp messages if you add a number, including a reminder if you leave the order unfinished.")
p.rep("which is why it costs ₹499 and gives", f"which is why it costs {PRICE} and gives")
p.rep_re(r"<details><summary>Which language is it in\?</summary>.*?</details>",
         "<details><summary>Why is my sign different from my usual horoscope?</summary><p>Western astrology uses the tropical zodiac, tied to the seasons. "
         "Vedic astrology uses the sidereal zodiac, tied to the star positions, about 24 degrees apart today. So your Vedic sign is often one sign earlier "
         "than the one you know. This report uses the Vedic one.</p></details>")
p.rep("<s>₹999</s> ₹499</a>", f"<s>{LIST}</s> {PRICE}</a>")

p.rep("var PRICE = 499;", f"var PRICE = {VALUE};")
p.rep("'Continue to payment, ₹' + PRICE", "'Continue to payment, $' + PRICE.toFixed(2)")
p.rep_re(r"function axNormPhone\(v\)\{.*?\n\}\n", CONTACT_JS)
p.rep("'f-approx-hint','f-wa-hint'", "'f-approx-hint','f-email-hint','f-wa-hint'")
p.rep_re(r"  var phone = axNormPhone\([^\n]*\n[^\n]*valid 10-digit WhatsApp[^\n]*\n",
         """  var email = axNormEmail($('f-email').value);
  if(!email) return showHint(['f-email-hint', 'f-email', 'Please enter a valid email address.']);
  var phone = axIntlPhone($('f-cc').value, $('f-whatsapp').value);
  if(phone === 'invalid') return showHint(['f-wa-hint', 'f-whatsapp', 'Please check the number and country code (1 for the US), or leave it empty.']);
""")
p.rep("phone:phone, product:'career_intelligence'", "phone:phone, email:email, product:'career_intelligence'")
p.rep("AX_CONTACT = {phone:body.phone, email:null};", "AX_CONTACT = {phone:body.phone, email:body.email};")
p.rep("phone:AX_CONTACT ? AX_CONTACT.phone : null, email:null,", "phone:AX_CONTACT ? AX_CONTACT.phone : null, email:AX_CONTACT ? AX_CONTACT.email : null,")
p.rep("{contact:AX_CONTACT.phone}", "{contact:(AX_CONTACT.phone || '').replace(/\\s/g, ''), email:AX_CONTACT.email}")
p.rep("{method:'career_intelligence_v3'}", "{method:'career_intelligence_us_v2'}")
p.rep("currency:'INR'", "currency:'USD'", 3)
p.rep("WhatsApp us on +91 95998 27297.", "email support@axtroshastra.com.")
p.rep_re(r"\n/\* Keep the typed birth details across the English <-> Hindi switch.*?\}\)\(\);\n</script>", "</script>")   # no Hindi twin
p.write("us-career-intelligence-v2.html")
