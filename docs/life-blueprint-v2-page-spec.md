# /en/life-blueprint-v2: landing page spec (28 Dec 2026)

Ad page for the Life Blueprint report, Rs 499 (MRP Rs 999), English and Hindi, since 30 Dec 2026 (was Rs 999, MRP Rs 1,999). Form, then straight to Razorpay, no preview.
The owner asked for the layout of `/en/career-intelligence-v3`, which sells well. Its CSS and section order are reused here.

**The Hindi page (`/hi/life-blueprint-v2`) has the same layout since 29 Dec 2026.** Same sections, wheel, kundli
(`static/lb-v2-kundli-hi.svg`), reviews (translated, and labelled so) and script. It differs only where the Hindi report differs:
40+ pages (sample: 42), ten areas with lagna, Moon sign, nakshatra and dasha together on page 4,
no mention of the question to ask yourself (the Hindi report does print one in chapters 1 to 9),
sample pages 5 and 6, and the report's own labels अच्छा / स्थिर / ध्यान ज़रूरी.
Form, payment and language-switch code must stay the same in both files (`test_both_pages_run_the_same_script`).

## Sections, in order
1. **Hero**: a question as headline, price, buy button and promise on the first screen, then the life wheel with two real report pages behind it.
2. **Ten areas**: a large colour wheel first (green Favourable, orange Steady, red Watch), then one question per area.
   The hero shows the same wheel as a small preview, icons only, so the report pages beside it stay visible. The colours are a real result: 18 Sep 1984, 23:45, Pune, calculated on 29 Dec 2026
   (6 green, 3 orange, 1 red). About 1 chart in 5 has five or more green areas; the average is 3. The report uses the same three words since 29 Dec 2026 (PR 184: merge it together with this page).
3. **What you get in the 45+ pages**: six parts.
4. **Who it is useful for, and why**: six situations, then who should not buy it.
5. **Check the chart**: method, sample North Indian kundli (`static/lb-v2-kundli.svg`, drawn by `_buildKundli` with its
   house positions reversed, because North Indian houses run anti-clockwise and that function runs them clockwise;
   the report prints the South Indian layout and the caption says so), who we are, payment, privacy, three real Life Blueprint reviews (from the owner, 29 Dec 2026;
   one sentence of the third is cut because it uses a word from the CLAUDE.md 5b list).
6. **Order**: price, what happens next, form. 7. **FAQ**, then footer.

The bottom bar shows as soon as the hero is gone and hides at the order section. The site menu is shown.

## Facts the copy relies on (checked on five rendered reports)
- 45 or 46 pages, depending on the chart. Pages 1 to 5 are always the same pages; the ten chapters move by a page or two.
  So give page numbers only for pages 4 and 5, and use chapter numbers (1 to 10) for the rest.
- The reason (house and planet) is in chapters 1 to 7 and 9 of the English report, 1 to 9 of the Hindi one.
- Dated periods and do/watch points are in chapters 1 to 9; chapter 10 is the current dasha and the ones ahead.
- Sample pages are real renders for a made-up person (Meera Iyer), labelled as a sample.
- No report counts or ratings without records to show for them. "49,000+ reports in last 90 days" was left out for that reason.
