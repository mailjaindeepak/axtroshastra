"""Landing-page offer blocks, chosen on the server so the page never promises something that cannot be delivered.

state "off"       nothing can be sold or pre-ordered: no price anywhere, an honest "not available yet" notice
state "sale"      at least one combination can be sold now: price and a free-vs-complete comparison (the report is
                  still only offered after the free preview, and only for combinations that are ready)
state "preorder"  the owner opened pre-orders: the same, worded as a pre-order with the delivery promise and refund link

The Rs 1999 regular price (MRP) appears (struck through, with the saving) only after the owner confirms it
(MULANK_LIST_PRICE_CONFIRMED in mulank_pricing). No countdowns, no stock counters, no invented urgency.
"""
import html as _html

import mulank_pricing

esc = lambda s: _html.escape(str(s), quote=True)


def _inr(paise: int) -> str:
    return "₹%s" % format(int(paise) // 100, ",")


NOT_YET_NOTICE = ('<div class="mk-notice" id="mkNotice"><b>Good to know:</b> your free preview is ready now. The complete '
                  'numerology report is not available yet, so there is nothing to buy on this page.</div>')

FREE_POINTS = ("Your three core numbers: Mulank, Bhagyank and Namank",
               "Your Lo Shu Grid, with missing and repeated numbers highlighted",
               "A snapshot of your current Personal Year cycle",
               "Career insight and personality archetype",
               "A look at what the full 15-chapter report covers")
PAID_POINTS = ("Deep personality portrait and name analysis (Namank decoded)",
               "Full Lo Shu Grid interpretation with plane-by-plane analysis",
               "Strengths, blind spots and personal growth areas",
               "Career, wealth and working style",
               "Relationships and how you connect with others",
               "9-year Personal Year timeline with month-by-month guide",
               "Compound number meanings and quick-reference table",
               "Personal growth blueprint and closing note")


def price_block() -> str:
    price, listp = mulank_pricing.MULANK_PRICE_PAISE, mulank_pricing.MULANK_LIST_PRICE_PAISE
    was = save = ""
    if mulank_pricing.show_list_price():            # the owner has confirmed Rs 1999 as the genuine regular price
        was = f'<s class="mk-was"><span class="mk-sr">Regular price </span>{_inr(listp)}</s>'
        save = f'<span class="mk-save">Save {_inr(listp - price)}</span>'
    return (f'<div class="mk-price"><div class="mk-row">{was}<span class="mk-now"><span class="mk-sr">Now </span>{_inr(price)}</span>{save}</div>'
            '<div class="mk-sub">One-time payment, no subscription</div></div>')


def hero_offer(state: str, pre: dict) -> str:
    """The short line under the hero text that tells visitors a paid report exists separately."""
    if state == "off":
        return NOT_YET_NOTICE
    price = _inr(mulank_pricing.MULANK_PRICE_PAISE)
    if state == "preorder":
        return ('<div class="mk-notice" id="mkNotice"><b>Good to know:</b> your free preview is ready now. The complete report is not '
                f'ready yet for every combination of numbers, so after your preview you may be offered a pre-order for {price}, '
                f'delivered {esc(pre["promise"])}.</div>')
    return ('<div class="mk-notice" id="mkNotice"><b>Free preview now.</b> Your personalised 21-page, 15-chapter report can be unlocked '
            'after your preview.</div>')


def btn_note(state: str) -> str:
    if state == "off":
        return "Free to view. Nothing is charged on this page."
    return "Free to view. Nothing is charged to see your preview."


def compare_section(state: str, pre: dict) -> str:
    """Free preview next to the complete report. Empty while nothing can be bought."""
    if state in ("off", "sale"):         # the price appears only after the free preview opens, never on this page
        return ""
    free = "".join(f"<li>{esc(p)}</li>" for p in FREE_POINTS)
    paid = "".join(f"<li>{esc(p)}</li>" for p in PAID_POINTS)
    if state == "preorder":
        foot = (f'<p class="cmp-foot"><b>This is a pre-order, not an instant download.</b> It is delivered {esc(pre["promise"])} to your private link. '
                f'Refunds and cancellation: see our <a href="{esc(pre["refund_url"])}">refund policy</a>.</p>')
        tag = "Pre-order"
    else:
        foot = ('<p class="cmp-foot">Private link and a PDF you can download. Offered for the combinations of numbers we have prepared; '
                'we tell you straight after your free preview.</p>')
        tag = "Complete report"
    return f'''<section class="offer" id="offer"><div class="wrap">
    <div class="eyebrow">Two ways to read your numbers</div>
    <h2>Start free. Go deeper when you are ready.</h2>
    <div class="cmp">
      <div class="cmp-card">
        <div class="cmp-tag free">Free</div>
        <h3>Your free preview</h3>
        <ul>{free}</ul>
        <p class="cmp-foot">No payment. Takes under a minute.</p>
        <a class="cmp-btn ghost" href="#hero">Get my Numerology Report</a>
      </div>
      <div class="cmp-card paid">
        <div class="cmp-tag paid">{tag}</div>
        <h3>Your complete numerology report</h3>
        {price_block()}
        <ul>{paid}</ul>
        {foot}
        <a class="cmp-btn" href="#hero">Get my Numerology Report</a>
      </div>
    </div>
    <p class="cmp-note">Numerology is a belief system, not a science. Readings follow contemporary writing, for reflection only.</p>
  </div></section>'''
