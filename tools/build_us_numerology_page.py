"""Generate pages/us-numerology.html from pages/numerology.html (US decisions: docs/usd-pages-plan.md).

Run from the repo root after any change to pages/numerology.html: python tools/build_us_numerology_page.py .
Then run tests/test_us_numerology.py.
Every replacement must match exactly the expected number of times, or the script stops.

US wording (owner brief, 22 Dec 2026): Birthday / Life Path / Name Number instead of Mulank / Bhagyank / Namank
(checked against numerology.py: see numerology_us.TERMS), a Month-Day-Year birth date, name + birth date + email only
(no WhatsApp), "Get My Free Preview", a short consent, the Lo Shu Grid explained further down, and a US sample report.
"""
import re
import sys

repo = sys.argv[1]
sys.path.insert(0, repo)
import numerology_us  # noqa: E402  (the price comes from markets.USD_PRICES, never typed here)

PRICE = numerology_us.usd(numerology_us.price())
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
    new, c = re.subn(pat, lambda _m: b, s, flags=flags)
    if c != n:
        sys.exit(f"expected {n} x /{pat[:80]}/, found {c}")
    s = new


# Three real pages of the US sample report (tools/make_us_sample_thumbs.py)
SHOTS = (("core-numbers", "Core Numbers page of the sample report, with Birthday, Life Path and Name Numbers"),
         ("strengths", "Strengths and Blind Spots page of the sample report"),
         ("timeline", "Personal Timeline page of the sample report, with a theme for each year"))
SAMPLE_BUTTON = (
    '    <a class="us-peek" id="heroSampleBtn" href="#sampleReport" role="button">\n      <span class="us-fan" aria-hidden="true">'
    + "".join(f'<img src="/static/numerology-us-page-{f}.jpg" alt="" width="480" height="640">' for f, _ in SHOTS)
    + '</span>\n      <span class="sample-jump">View a sample report\n      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
      'stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg></span>\n    </a>\n')
SHOT_ROW = ('<div class="us-shots">' + "".join(
    f'<a href="#sampleReport" data-sample role="button"><img src="/static/numerology-us-page-{f}.jpg" alt="{alt}" width="480" height="640" loading="lazy"></a>'
    for f, alt in SHOTS) + '</div>')

SAMPLE_MODAL = '<!-- the sample report is the only overlay: a panel over the dimmed page, full screen on phones (as the career page\'s sample modal) -->\n<div class="mk-modal" id="mkModal" role="dialog" aria-modal="true" aria-labelledby="mkModalT" hidden>\n <div class="mk-sheet" id="mkSheet">\n  <div class="mk-head"><div class="mk-hl"><div class="mk-brand"><svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 2 L14.5 9.5 L22 12 L14.5 14.5 L12 22 L9.5 14.5 L2 12 L9.5 9.5 Z" fill="#E4B04A"/></svg><span>Axtroshastra</span></div><div class="mk-ht" id="mkModalT">Sample report</div></div><button type="button" class="mk-x" id="mkClose" aria-label="Close">&times;</button></div>\n  <div class="mk-body" id="mkBody">\n    <div id="mkSample">\n      <div class="ready">\n        <h2>A sample report</h2>\n        <p>This sample is for a made-up person and birth date, so you can see how a complete report looks and reads. It is illustrative and is not a real reading.</p>\n        <a class="linkbtn" href="/static/numerology-sample-us.pdf" download>Download the sample PDF</a>\n      </div>\n      <div class="mk-host" id="mkSampleFrame" role="region" aria-label="A sample numerology report"></div>\n      <div class="pv-links"><button type="button" class="btn" id="mkSampleCta" style="max-width:360px">Get My Free Preview</button></div>\n    </div>\n  </div>\n </div>\n</div>\n\n'


# ---- head: canonical stays /en/numerology (owner), no hreflang (English only, not a language twin), og:url is this page
rep('<link rel="alternate" hreflang="en" href="https://www.axtroshastra.com/en/numerology">\n', '')
rep('<link rel="alternate" hreflang="x-default" href="https://www.axtroshastra.com/en/numerology">\n', '')
rep('<meta property="og:url" content="https://www.axtroshastra.com/en/numerology">',
    '<meta property="og:url" content="https://www.axtroshastra.com/us/numerology">')
rep('<title>Complete Numerology Blueprint: Mulank, Bhagyank, Namank &amp; Lo Shu Grid | Axtroshastra</title>',
    '<title>Discover Your Life Path and Birthday Number: Free Numerology Preview | Axtroshastra</title>')
rep('Get your Mulank, Bhagyank, Namank and Lo Shu Grid in a free numerology preview.',
    'Get your Life Path Number, Birthday Number, Name Number and Personal Year in a free numerology preview.')

# ---- hero: the US ad's promise, no unexplained Indian terms
rep('<div class="eyebrow">Complete Numerology Blueprint</div>', '<div class="eyebrow">Free numerology preview</div>')
rep('<h1>Your complete <em>numerology blueprint</em></h1>', '<h1>Discover your <em>Life Path and Birthday Number</em></h1>')
rep('<p class="sub">Your Bhagyank, Mulank, Namank and Lo Shu Grid.</p>\n',
    '<p class="sub">Explore your core numbers and Personal Year cycle in a personalized numerology preview, '
    'based on your name and birth date.</p>\n' + SAMPLE_BUTTON)

# ---- the US sample report (the India page has none since 22 Dec 2026; its script handles a page without one)
rep('<div class="sticky" id="stickyBar" hidden>', SAMPLE_MODAL + '<div class="sticky" id="stickyBar" hidden>')

# ---- name, with why we need it
rep('placeholder="e.g. Priya Sharma" autocomplete="name" maxlength="80" required>',
    'placeholder="e.g. Sarah Miller" autocomplete="name" maxlength="80" required aria-describedby="s-name h-name">\n'
    '        <div class="field-sub" id="s-name">Used to calculate your Name Number.</div>')

# ---- birth date in US order: Month, Day, Year, each with a visible label. The value sent is still YYYY-MM-DD,
#      built from the three numbers (no Date-string parsing, so no timezone shift and no day/month mix-up).
rep_re(r'      <div class="field" id="g-dob">.*?<div class="field-hint" id="h-dob"></div>\n      </div>\n',
       '''      <div class="field" id="g-dob">
        <span class="dob-lbl" id="l-dob">Birth date</span>
        <div class="dob-row" role="group" aria-labelledby="l-dob" aria-describedby="h-dob">
          <div class="dob-part dob-m"><label for="f-mm">Month</label><select id="f-mm" autocomplete="bday-month" required><option value="" disabled selected hidden>Month</option></select></div>
          <div class="dob-part"><label for="f-dd">Day</label><input id="f-dd" type="text" inputmode="numeric" maxlength="2" placeholder="DD" autocomplete="bday-day" required></div>
          <div class="dob-part dob-y"><label for="f-yy">Year</label><input id="f-yy" type="text" inputmode="numeric" maxlength="4" placeholder="YYYY" autocomplete="bday-year" required></div>
        </div>
        <div class="field-hint" id="h-dob"></div>
      </div>
''')

# ---- contact: email only. No WhatsApp field and no phone number is sent (the server accepts phone=None for US).
rep_re(r'      <div class="field" id="g-phone">.*?<div class="field-hint" id="h-phone"></div>\n      </div>\n',
       '''      <div class="field" id="g-email">
        <label for="f-email">Email</label>
        <input id="f-email" name="email" type="email" autocomplete="email" maxlength="254" placeholder="you@example.com" required aria-describedby="s-email h-email">
        <div class="field-sub" id="s-email">Your preview opens right here. We'll email your full report link if you buy.</div>
        <div class="field-hint" id="h-email"></div>
      </div>
''')

# ---- consent: one required box for terms and privacy; delivery email and the numerology statement as plain lines.
#      No marketing box (owner, 22 Dec 2026: nothing would honour it; reminders already skip US buyers).
rep_re(r'<div class="ax-consent" id="g-consent">.*?Please accept the Terms of Service to continue\.</p></div>',
       '''<div class="ax-consent" id="g-consent"><label><input type="checkbox" id="f-consent" name="consent_terms" aria-describedby="h-consent">
        <span>I agree to the <a href="/terms" target="_blank" rel="noopener">Terms of Service</a> and <a href="/privacy" target="_blank" rel="noopener">Privacy Policy</a>.</span></label>
        <p class="us-fine">We email you only about your report and order. No newsletters.</p>
        <p class="us-fine">Numerology is a belief system offered for reflection, not scientific prediction.</p>
        <p id="h-consent" class="ax-consent-err">Please accept the Terms of Service and Privacy Policy to continue.</p></div>''')

# ---- free-preview buttons (not the payment or download buttons, which keep their own wording)
rep('Get my Numerology Report', 'Get My Free Preview', n=4)
rep('<li><span class="dot"></span>Built by <b>IIT–IIM alumni</b></li>\n      <li><span class="dot"></span>Report in <b>2 minutes</b></li>',
    '<li><span class="dot"></span>Free preview in <b>under a minute</b></li>\n      <li><span class="dot"></span>Full report <b>' + PRICE + ' one-time</b></li>')

# ---- page styles for the new parts
rep('.dob-row input{text-align:center}',
    '.dob-row input{text-align:center}\n'
    '.dob-lbl{display:block;font-size:14px;font-weight:600;margin-bottom:6px}\n'
    '.dob-part{flex:1 1 0;min-width:0;display:flex;flex-direction:column}.dob-part.dob-m{flex-grow:1.7}.dob-part.dob-y{flex-grow:1.2}\n'
    '.dob-part label{font-size:12px;font-weight:600;color:var(--muted);margin-bottom:4px}\n'
    '.dob-part input,.dob-part select{width:100%;height:48px;box-sizing:border-box}\n'
    '.us-list{margin:10px 0 0 18px}.us-list li{margin:5px 0}\n'
    '.us-quote{margin:12px 0 0;padding:6px 0 6px 14px;border-left:3px solid var(--haldi);font-style:italic}\n'
    '.us-peek{display:flex;align-items:center;gap:16px;margin-top:18px;text-decoration:none}.us-peek .sample-jump{margin-top:0}\n'
    '.us-fan{display:flex;flex:none}.us-fan img{width:66px;height:88px;border:1px solid #CDBE9F;border-radius:6px;box-shadow:0 4px 14px rgba(0,0,0,.4)}.us-fan img+img{margin-left:-24px}\n'
    '.us-shots{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:14px 0 4px}.us-shots a{display:block}\n'
    '.us-shots img{display:block;width:100%;height:auto;border:1px solid var(--line);border-radius:8px}\n'
    '@media(max-width:559px){.us-shots{display:flex;overflow-x:auto;scroll-snap-type:x mandatory}.us-shots a{flex:0 0 62%;scroll-snap-align:start}}\n'
    '@media(min-width:720px){.us-fan img{width:96px;height:128px}.us-fan img+img{margin-left:-20px}}\n'
    '.us-price b{font-size:20px;color:var(--ink)}\n'
    '.us-note{font-size:13px;color:var(--muted);margin-top:12px}\n'
    '.ax-consent .us-fine{margin:6px 0 0 24px;color:var(--muted);font-size:12.5px}')

# ---- what you get, a real excerpt, and the Lo Shu Grid in plain English: before any credentials
VALUE = '''<section class="why" id="whatYouGet">
  <div class="wrap">
    <div class="sec-head">
      <p class="eyebrow dark">What you get</p>
      <h2>Your numbers, explained in plain English</h2>
    </div>

    <div class="block">
      <h3>Your free preview</h3>
      <p>Free, right on this page, in under a minute. You can also download it as a PDF.</p>
      <ul class="us-list">
        <li>Your Birthday Number, Life Path Number and Name Number, with the working shown</li>
        <li>The personality type linked with your Birthday and Life Path Numbers</li>
        <li>How your name adds up, letter by letter</li>
        <li>Your Lo Shu Grid, with the numbers you have and the ones you are missing</li>
        <li>What your current Personal Year is about</li>
      </ul>
    </div>

    <div class="block">
      <h3>The complete report (optional)</h3>
      <p class="us-price"><b>''' + PRICE + '''</b> one-time payment. No subscription.</p>
      <p>A 21-page report you can unlock after your preview. These are real pages from our sample:</p>
      ''' + SHOT_ROW + '''
      <ul class="us-list">
        <li>A personality portrait and your Name Number decoded</li>
        <li>Your Lo Shu Grid read plane by plane</li>
        <li>Strengths, blind spots and growth areas</li>
        <li>Career, money and working style; relationships</li>
        <li>A 9-year Personal Year timeline with a month-by-month guide</li>
      </ul>
    </div>

    <div class="block gold">
      <h3>How it reads</h3>
      <p>Two lines from our sample report, for a made-up person with Birthday Number 5, Life Path Number 1 and Name Number 7:</p>
      <p class="us-quote">Routine is your kryptonite and change is your comfort zone. Quick-witted, adaptable and endlessly curious, you thrive when life keeps moving and new doors keep opening.</p>
      <p class="us-quote">Your Lo Shu Grid reveals which energies are naturally strong, which are absent and where conscious effort will help you grow.</p>
      <a class="sample-jump" href="#sampleReport" data-sample role="button" style="color:var(--ink)">Read the full sample report</a>
    </div>

    <div class="block" id="loShu">
      <h3>What is the Lo Shu Grid?</h3>
      <p>It is an ancient 3&times;3 square of the numbers 1 to 9, arranged so every row, column and diagonal adds up to 15.
      We place each digit of your birth date in its square. That shows which numbers you have, which repeat and which are
      missing. Each row and column is read as a theme, such as thought, will or action.</p>
    </div>
  </div>
</section>

<section class="proof">'''
rep('<section class="proof">', VALUE)

# ---- proof: no review quotes and no rating tile on the US page (they are from Indian buyers; FTC endorsement rules).
#      The count is the site-wide one used on the other pages, a floor under /api/count (47,960 on 24 Dec 2026), and says what it counts.
rep('<h2>Loved across India</h2>', '<h2>See it before you pay</h2>')
rep('<div class="stat-tile"><div class="n">1,000+</div><div class="c">reports generated</div></div>',
    '<div class="stat-tile"><div class="n">25,000+</div><div class="c">astrology and numerology readings generated on Axtroshastra, free previews included</div></div>\n'
    '      <div class="stat-tile"><div class="n">21 pages</div><div class="c">of a full sample report, open to read</div></div>')
rep_re(r'\s*<div class="stat-tile"><div class="n">4\.7<span class="star">★</span></div><div class="c">average rating</div></div>', '')
rep_re(r'\s*<div class="revs" id="revsTrack">.*?</div>\s*<p class="revs-hint">[^<]*</p>', '')

# ---- why: the method first, then the company (credentials are secondary)
rep('<p class="eyebrow dark">Why it\'s different</p>\n      <h2>Why this report is different</h2>',
    '<p class="eyebrow dark">How it works</p>\n      <h2>Calculated, not guessed</h2>')
rep('<h3>No astrologer\'s opinion. Just calculation.</h3>\n      <p>Traditional readers go by experience, and every one gives a different answer. Your Mulank, Bhagyank and Namank come from straightforward arithmetic on your date of birth and name. The full working is shown, and so is your Lo Shu Grid. Same inputs, same numbers, every time.</p>',
    '<h3>The same inputs give the same numbers</h3>\n      <p>Your Birthday Number, Life Path Number and Name Number come from simple arithmetic on your birth date and name, and the working is shown in your report. Enter the same details again and you get the same numbers.</p>')
rep_re(r'\s*<div class="block gold">\s*<h3>We don\'t guarantee\. We offer a reading\.</h3>.*?</div>', '')
rep('<span class="badge">&#9881;&#65039; IIT&ndash;IIM ALUMNI BUILT</span>\n      <h3>Built by IIT&ndash;IIM engineers.</h3>\n      <p>We turned the arithmetic behind each number, the Lo Shu Grid, and the Personal Year cycle into software, so the answer comes from your date of birth, not from someone\'s mood that day. 15 chapters, 21 pages, every calculation shown.</p>',
    '<span class="badge">ABOUT US</span>\n      <h3>Axtroshastra</h3>\n      <p>A small team of IIT&ndash;IIM alumni based in Delhi, India. We turned the arithmetic behind each number, the Lo Shu Grid and the Personal Year cycle into software, so every report is worked out the same way.</p>')

# ---- FAQ: what the form and the product actually do (WhatsApp was wrongly listed as required)
rep_re(r'<h2>Frequently asked questions</h2>.*?</div>\n</section>',
       '''<h2>Frequently asked questions</h2>
    <details><summary>What do I need to enter?</summary><p>Your full name, your birth date and your email address. Nothing else, and no credit card.</p></details>
    <details><summary>Why do you need my name?</summary><p>Your Name Number is calculated from the letters of your full name (using the Chaldean system). Your Birthday Number and Life Path Number come from your birth date.</p></details>
    <details><summary>How are the numbers worked out?</summary><p>Your Birthday Number is the day you were born, added down to a single digit (the 14th gives 1 + 4 = 5). Your Life Path Number adds every digit of your full birth date, then adds the total down to a single digit. We reduce every number to a single digit, so a Life Path of 11 or 22 shows here as 2 or 4, which may differ from sites that keep "master numbers".</p></details>
    <details><summary>What is free, and what is paid?</summary><p>The preview is free and opens on this page as soon as you submit. The complete 21-page report is optional: ''' + PRICE + ''', paid once, after you have read your preview. There is no subscription and nothing renews.</p></details>
    <details><summary>How do I get the complete report?</summary><p>Right after payment it opens on this page, and you can download the PDF straight away. We also email you a private link, so you can download it again later without paying twice.</p></details>
    <details><summary>How is my information used?</summary><p>We use your name and birth date to calculate your numbers and prepare your preview and report, and your email to send your report link and messages about your order. Payments are handled by Razorpay. We use analytics and advertising tools, such as Google and Meta, to measure how the site is used. We do not sell or rent your personal information. To ask us to delete your data, email support@axtroshastra.com. See our <a href="/privacy">Privacy Policy</a>.</p></details>
    <details><summary>Is numerology a science?</summary><p>No. Numerology is a belief system, offered for reflection, not scientific prediction. The readings follow contemporary numerology writing.</p></details>
  </div>
</section>''')
rep('<h2>Your numbers, your grid,<br><em>your complete blueprint.</em></h2>',
    '<h2>Your Life Path and Birthday Number,<br><em>in a free preview.</em></h2>')

# ---- US sample report (its own files; the India sample is untouched)
rep("draw(host,'/static/numerology-sample.json');", "draw(host,'/static/numerology-sample-us.json');")

# ---- script: its own saved-report key (never restore an India report here), validation, request, events, share
rep("var RID=null, OFFER=null, SK='mk_rid',", "var RID=null, OFFER=null, SK='mk_rid_us',")
rep("var ddEl=$('f-dd'), mmEl=$('f-mm'), yyEl=$('f-yy'), phoneEl=$('f-phone');", "var ddEl=$('f-dd'), mmEl=$('f-mm'), yyEl=$('f-yy');")
rep("  phoneEl.addEventListener('input',function(){ phoneEl.value=phoneEl.value.replace(/[^\\d\\s\\-]/g,''); });\n", "")
rep("['name','dob','phone'].forEach(function(k){mark(k,'');});", "['name','dob','email'].forEach(function(k){mark(k,'');});")
rep("if(!ddEl.value||!mo||yyEl.value.length!==4) return {e:'Please enter your date of birth: day, month and a 4-digit year.'};",
    "if(!mo) return {e:'Please choose your birth month.',el:mmEl};\n"
    "    if(!ddEl.value||d<1||d>31) return {e:'Please enter the day you were born (1 to 31).',el:ddEl};\n"
    "    if(yyEl.value.length!==4) return {e:'Please enter your birth year as 4 digits, for example 1990.',el:yyEl};")
rep("if(y<1900) return {e:'Please enter a year from 1900 onwards.'};", "if(y<1900) return {e:'Please enter a year from 1900 onwards.',el:yyEl};")
rep("return {e:'That date does not exist. Please check the day, month and year.'};",
    "return {e:'That date does not exist. Please check the month, day and year.',el:ddEl};")
rep("if(dt>now) return {e:'Your date of birth cannot be in the future.'};", "if(dt>now) return {e:'Your birth date cannot be in the future.',el:yyEl};")
rep("var dob=parseDob(); if(dob.e) fail('dob',dob.e,ddEl);", "var dob=parseDob(); if(dob.e) fail('dob',dob.e,dob.el||mmEl);")
rep("""    var ph=phoneEl.value.replace(/[\\s\\-]/g,'');
    if(!ph) fail('phone','Please enter your WhatsApp number.',phoneEl);
    else if(!/^[6-9]\\d{9}$/.test(ph)) fail('phone','Please enter a valid 10-digit Indian mobile number.',phoneEl);""",
    """    var em=$('f-email').value.trim();
    if(!em) fail('email','Please enter your email address.',$('f-email'));
    else if(em.length>254||!/^[^\\s@]+@[^\\s@]+\\.[^\\s@]{2,}$/.test(em)) fail('email','Please check your email address, for example name@example.com.',$('f-email'));""")
rep("if(first) first.focus();\n    return ok?{name:name,dob:dob.iso,phone:ph}:null;",
    "if(first) first.focus();\n"
    "    if(!ok) axEv('form_validation_error',{field:(first&&first.id||'').replace('f-','')});   /* the field id only, never a value */\n"
    "    return ok?{name:name,dob:dob.iso,email:em}:null;")
rep("Working out your Mulank, Bhagyank and Namank\\u2026", "Working out your Birthday, Life Path and Name Numbers\\u2026")
# whatever the India price is today (it changes), the US events carry the US price
rep_re(r"gtag\('event','begin_checkout',\{currency:'INR',value:\d+\}\);", "gtag('event','begin_checkout',{currency:'USD',value:9.99});")
rep_re(r"fbq\('track','Purchase',\{value:\d+,currency:'INR'\},\{eventID:id\}\); if\(window\.gtag\) gtag\('event','purchase',\{transaction_id:id,currency:'INR',value:\d+\}\);",
       "fbq('track','Purchase',{value:9.99,currency:'USD'},{eventID:id}); if(window.gtag) gtag('event','purchase',{transaction_id:id,currency:'USD',value:9.99});")
rep("prefill:(PHONE?{contact:PHONE}:{})", "prefill:(EMAIL?{email:EMAIL}:{})")
rep("lastFocus=null, PHONE=null;", "lastFocus=null, EMAIL=null;\n"
    "  /* funnel events without personal data: names, emails, phones and birth dates are never sent */\n"
    "  function axEv(n,p){ try{ if(window.gtag) gtag('event',n,p||{}); }catch(e){} }")
rep("name:v.name,dob:v.dob,country_code:'+91',phone:v.phone,", "name:v.name,dob:v.dob,email:v.email,phone:null,variant:'/us/numerology',")
rep("RID=d.report_id; PHONE='+91'+v.phone; track('lead');", "RID=d.report_id; EMAIL=v.email; axEv('preview_submit_success'); track('lead');")
rep("var u=location.origin+'/en/numerology',", "var u=location.origin+'/us/numerology',")
rep("draw(frame,'/en/numerology/preview/'+encodeURIComponent(rid)+'?fragment=1',function(){ if(!quiet) scrollToResult(); });",
    "draw(frame,'/en/numerology/preview/'+encodeURIComponent(rid)+'?fragment=1',function(){ if(!quiet){ axEv('preview_rendered'); scrollToResult(); } });")
rep("$('heroSampleBtn').addEventListener('click',function(e){ e.preventDefault(); openSample(); });",
    "$('heroSampleBtn').addEventListener('click',function(e){ e.preventDefault(); openSample(); });\n"
    "  [].forEach.call(document.querySelectorAll('[data-sample]'),function(a){ a.addEventListener('click',function(e){ e.preventDefault(); openSample(); }); });")
rep("consent_v:'2026-12-wa-mulank'", "consent_v:'2026-12-us-mulank-2'")
# submit failures (status class only) and the preview drawn on screen
rep("      if(r.status===422&&det&&det.field){", "      axEv('preview_submit_error',{reason:r.status===422?'invalid':r.status===429?'rate_limited':'server'});\n"
    "      if(r.status===422&&det&&det.field){")
rep("      showErr('We could not reach the server. Please check your connection and try again.');",
    "      axEv('preview_submit_error',{reason:'network'});\n"
    "      showErr('We could not reach the server. Please check your connection and try again.');")

# ---- American spelling in the page text
rep('>Share Axtroshastra on WhatsApp</button>', '>Share Axtroshastra with a friend</button>')
# ---- after payment: ask for an honest review. Nothing is published without the buyer's written OK.
rep('        <div class="keep">', '        <p class="us-note">What did you think? <a href="mailto:support@axtroshastra.com?subject=My%20numerology%20report%20review">Send us an honest review</a>. '
    'We publish it only if you say we may.</p>\n        <div class="keep">')
for a, b in (("personalised", "personalized"), ("Personalised", "Personalized"), ("date of birth", "birth date"),
             ("recognised", "recognized"), ("colour", "color"), ("favour", "favor"), ("centred", "centered")):
    s = s.replace(a, b)

# ---- nothing Indian-only left on the page
for bad in ("+91'", "Indian numbers only", "Indian mobile", "currency:'INR'", "₹", "phoneEl", "f-phone", "WhatsApp number",
            "Mulank", "Bhagyank", "Namank", "Get my Numerology Report", "numerology-sample.json", "numerology-sample.pdf"):
    if bad in s:
        sys.exit(f"left over: {bad!r}")

open(f"{repo}/pages/us-numerology.html", "w", encoding="utf-8", newline="\n").write("﻿" + s)
print("wrote pages/us-numerology.html", len(s))
