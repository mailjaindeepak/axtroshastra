"""Generate pages/us-numerology.html from pages/numerology.html (US decisions: docs/usd-pages-plan.md).

Run from the repo root after any change to pages/numerology.html: python tools/build_us_numerology_page.py .
Then run tests/test_us_numerology.py.
Every replacement must match exactly the expected number of times, or the script stops.
"""
import re
import sys

repo = sys.argv[1]
src = open(f"{repo}/pages/numerology.html", encoding="utf-8-sig").read()
s = src


def rep(a, b, n=1):
    global s
    c = s.count(a)
    if c != n:
        sys.exit(f"expected {n} x {a[:90]!r}, found {c}")
    s = s.replace(a, b)


def rep_re(pat, b, n=1, flags=re.S):
    global s
    new, c = re.subn(pat, b, s, flags=flags)
    if c != n:
        sys.exit(f"expected {n} x /{pat[:80]}/, found {c}")
    s = new


# ---- head: canonical stays /en/numerology (owner), no hreflang (English only, not a language twin), og:url is this page
rep('<link rel="alternate" hreflang="en" href="https://www.axtroshastra.com/en/numerology">\n', '')
rep('<link rel="alternate" hreflang="x-default" href="https://www.axtroshastra.com/en/numerology">\n', '')
rep('<meta property="og:url" content="https://www.axtroshastra.com/en/numerology">',
    '<meta property="og:url" content="https://www.axtroshastra.com/us/numerology">')
rep('<title>Complete Numerology Blueprint: Mulank, Bhagyank, Namank &amp; Lo Shu Grid | Axtroshastra</title>',
    '<title>Complete Numerology Blueprint: Life Path, Birth &amp; Name Numbers, Lo Shu Grid | Axtroshastra</title>')
rep('Get your Mulank, Bhagyank, Namank and Lo Shu Grid in a free numerology preview.',
    'Get your Birth Number (Mulank), Life Path Number (Bhagyank), Name Number (Namank) and Lo Shu Grid in a free numerology preview.')

# ---- hero: explain the Indian names once, in plain US terms
rep('<p class="sub">Your Bhagyank, Mulank, Namank and Lo Shu Grid.</p>',
    '<p class="sub">Your Life Path (Bhagyank), Birth (Mulank) and Name (Namank) numbers, and your Lo Shu Grid.</p>')
rep('placeholder="e.g. Priya Sharma"', 'placeholder="e.g. Sarah Miller"')

# ---- contact: email required, WhatsApp optional and any country (same fields as /us/life-blueprint)
rep_re(r'      <div class="field" id="g-phone">.*?<div class="field-hint" id="h-phone"></div>\n      </div>\n',
       '''      <div class="field" id="g-email">
        <label for="f-email">Email</label>
        <input id="f-email" name="email" type="email" autocomplete="email" maxlength="254" placeholder="you@example.com" required>
        <div class="field-sub">We email your report link and PDF here.</div>
        <div class="field-hint" id="h-email"></div>
      </div>

      <div class="field" id="g-phone">
        <label for="f-phone">WhatsApp number <span style="font-weight:500;opacity:.7">(optional)</span></label>
        <div class="wa-wrap"><span>+</span><input id="f-cc" type="tel" inputmode="numeric" autocomplete="tel-country-code" maxlength="4" value="" placeholder="1" aria-label="Country code" style="width:3.4em;flex:0 0 auto"><input id="f-phone" name="phone" type="tel" inputmode="numeric" autocomplete="tel-national" maxlength="16" placeholder="415 555 0123"></div>
        <div class="field-hint" id="h-phone"></div>
      </div>
''')
rep('and understand that numerology is a belief system, not a science. I also agree to receive WhatsApp messages about this report, including reminders if I leave it unfinished.',
    'and understand that numerology is a belief system, not a science. I agree to receive emails about this report and, if I add a WhatsApp number, WhatsApp messages about it, including reminders if I leave it unfinished.')

# ---- proof: no review quotes and no rating tile on the US page (they are from Indian buyers; FTC endorsement rules)
rep('<h2>Loved across India</h2>', '<h2>Trusted by readers</h2>')
rep_re(r'\s*<div class="stat-tile"><div class="n">4\.7<span class="star">★</span></div><div class="c">average rating</div></div>', '')
rep_re(r'\s*<div class="revs" id="revsTrack">.*?</div>\s*<p class="revs-hint">[^<]*</p>', '')

# ---- script: its own saved-report key (never restore an India report here), validation, request, events, share
rep("var RID=null, OFFER=null, SK='mk_rid',", "var RID=null, OFFER=null, SK='mk_rid_us',")
rep("phoneEl.addEventListener('input',function(){ phoneEl.value=phoneEl.value.replace(/[^\\d\\s\\-]/g,''); });",
    "phoneEl.addEventListener('input',function(){ phoneEl.value=phoneEl.value.replace(/[^\\d\\s\\-()]/g,''); });\n"
    "  $('f-cc').addEventListener('input',function(){ this.value=this.value.replace(/\\D/g,'').slice(0,3); });\n"
    "  /* optional WhatsApp: '' -> null, a plausible international number -> '+<cc><number>', anything else -> 'invalid' (as /us/life-blueprint) */\n"
    "  function intlPhone(cc,num){ var n=String(num||'').replace(/\\D/g,''); if(!n) return null; var c=String(cc||'').replace(/\\D/g,'');\n"
    "    if(!c||c.length>3||c.charAt(0)==='0'||String(num).indexOf('+')!==-1) return 'invalid'; if(n.charAt(0)==='0') n=n.slice(1);\n"
    "    if(n.length<6||c.length+n.length<10||c.length+n.length>15) return 'invalid';\n"
    "    if(c==='1'&&!/^[2-9]\\d{9}$/.test(n)) return 'invalid'; if(c==='91'&&!/^[6-9]\\d{9}$/.test(n)) return 'invalid'; return '+'+c+' '+n; }  /* keep the space: the server stores the country code as typed */")
rep("['name','dob','phone'].forEach(function(k){mark(k,'');});", "['name','dob','email','phone'].forEach(function(k){mark(k,'');});")
rep("""    var ph=phoneEl.value.replace(/[\\s\\-]/g,'');
    if(!ph) fail('phone','Please enter your WhatsApp number.',phoneEl);
    else if(!/^[6-9]\\d{9}$/.test(ph)) fail('phone','Please enter a valid 10-digit Indian mobile number.',phoneEl);""",
    """    var em=$('f-email').value.trim();
    if(!em) fail('email','Please enter your email address. We send your report there.',$('f-email'));
    else if(em.length>254||!/^[^\\s@]+@[^\\s@]+\\.[^\\s@]{2,}$/.test(em)) fail('email','Please check your email address.',$('f-email'));
    var ph=intlPhone($('f-cc').value,phoneEl.value);
    if(ph==='invalid') fail('phone','Please check your WhatsApp number and country code (1 for the US), or leave it empty.',phoneEl);""")
rep("return ok?{name:name,dob:dob.iso,phone:ph}:null;", "return ok?{name:name,dob:dob.iso,email:em,phone:ph}:null;")
rep("gtag('event','begin_checkout',{currency:'INR',value:999});", "gtag('event','begin_checkout',{currency:'USD',value:49});")
rep("fbq('track','Purchase',{value:999,currency:'INR'},{eventID:id}); if(window.gtag) gtag('event','purchase',{transaction_id:id,currency:'INR',value:999});",
    "fbq('track','Purchase',{value:49,currency:'USD'},{eventID:id}); if(window.gtag) gtag('event','purchase',{transaction_id:id,currency:'USD',value:49});")
rep("prefill:(PHONE?{contact:PHONE}:{})", "prefill:Object.assign({},EMAIL?{email:EMAIL}:{},PHONE?{contact:PHONE.replace(/\\s/g,'')}:{})")
rep("lastFocus=null, PHONE=null;", "lastFocus=null, PHONE=null, EMAIL=null;")
rep("name:v.name,dob:v.dob,country_code:'+91',phone:v.phone,",
    "name:v.name,dob:v.dob,email:v.email,phone:v.phone,variant:'/us/numerology',")
rep("RID=d.report_id; PHONE='+91'+v.phone;", "RID=d.report_id; PHONE=v.phone; EMAIL=v.email;")
rep("var u=location.origin+'/en/numerology',", "var u=location.origin+'/us/numerology',")
rep("consent_v:'2026-12-wa-mulank'", "consent_v:'2026-12-us-mulank'")

# ---- nothing Indian-only left on the page
for bad in ("+91'", "Indian numbers only", "Indian mobile", "currency:'INR'", "₹"):
    if bad in s:
        sys.exit(f"left over: {bad!r}")

open(f"{repo}/pages/us-numerology.html", "w", encoding="utf-8", newline="\n").write("﻿" + s)
print("wrote pages/us-numerology.html", len(s))
