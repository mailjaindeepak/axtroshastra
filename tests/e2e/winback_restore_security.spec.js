// ?rid= restore safety, on ALL 11 funnel pages (API fully mocked via page.route):
//  1. a phone/email left in this tab by an EARLIER visitor (sessionStorage axtro_contact) is never sent
//     on a restored Pay (it would re-own the report and redirect delivery),
//  2. a link for one product opened on another product's page does not restore,
//  3. the matching product still restores.
const { test, expect } = require('./fixtures');

const RID = 'abcd1234efgh5678';
const PL = { Sun: { sign: 'Aries', sign_en: 'Aries', dignity: 'neutral', retro: false } };
const T = {
  blueprint: { moon_sign_en: 'Aries', lagna_en: 'Leo', current_dasha: 'Sun Mahadasha — Moon Antardasha', dasha_till: 'Jan 2027', cur_ad_lord: 'Moon', planets: { ...PL, Moon: { sign: 'Leo', dignity: 'own', retro: false } }, wheel: { career: 'thriving' }, nakshatra: 'x', pada: 1, name: 'X', place: 'P', dob: '1990-01-01' },
  milan: { p1_name: 'A', p2_name: 'B', p1_moon_en: 'Aries', p2_moon_en: 'Leo', p1_nak: 'Ashwini', p2_nak: 'Magha', match_pct: 70, verdict: 'ok' },
  career_intelligence: { name: 'A', dob: '1990-01-01', tob: '10:00', place: 'Delhi', archetype: 'X', archetype_blurb: 'y', chart: { lagna_en: 'Aries', ref_sign: 0, planets: { Sun: { sign_en: 'Aries', sign: 0, dignity: 'own', retro: false } } }, about_you: {}, dimensions: {}, current_md: 'Sun', md_ends: '2030' },
  iq_test: { iq_score: 110, classification: 'Hi', percentile: 70, highlight_1: 'a', highlight_2: 'b' },
  vyapar: { window_label: 'Jan 2027', window_sub: 's', fit_label: 'f', fit_sub: 's', type_label: 't', hard_ends: 'e', breath: 'b' },
  marriage: { moon_sign_en: 'Aries', moon_sign: 'Aries', current_dasha: 'Sun Mahadasha — Moon Antardasha', name: 'N', place: 'P', dob: '1990-01-01', first_window_teaser: 'Jan 2027' },
};
T.career_intelligence_v2 = T.career_intelligence;
const PAGES = [
  ['/en/life-blueprint', 'blueprint'], ['/hi/life-blueprint', 'blueprint'],
  ['/en/compatibility', 'milan'], ['/hi/compatibility', 'milan'],
  ['/en/career-intelligence', 'career_intelligence'], ['/en/career-intelligence-v2', 'career_intelligence_v2'],
  ['/en/business-growth', 'vyapar'], ['/hi/business-growth', 'vyapar'],
  ['/en/marriage-v3', 'marriage'], ['/hi/marriage-v3', 'marriage'], ['/en/iq-test', 'iq_test'],
];

async function setup(page, product, orders) {
  page.on('dialog', (d) => d.dismiss());
  await page.route(/razorpay|google|facebook|doubleclick|fonts\./, (r) => r.abort());
  await page.route('**/api/**', async (r) => {
    const u = new URL(r.request().url());
    if (u.pathname.startsWith('/api/report/')) return r.fulfill({ json: { paid: false, teaser: T[product], who: { name: 'Asha', dob: '1990-01-01' }, product } });
    if (u.pathname === '/api/order') { orders.push(JSON.parse(r.request().postData())); return r.fulfill({ json: { error: 'stop_here' } }); }
    if (u.pathname === '/api/count') return r.fulfill({ json: { count: 5 } });
    return r.fulfill({ json: {} });
  });
}

for (const [url, product] of PAGES) {
  test(`${url}: a stale contact from an earlier visitor is not sent on a restored Pay`, async ({ page }) => {
    const orders = [];
    await page.addInitScript(() => sessionStorage.setItem('axtro_contact', JSON.stringify({ phone: '+919999900001', email: 'b@x.com' })));
    await setup(page, product, orders);
    await page.goto(url + '?rid=' + RID);
    await expect.poll(() => page.evaluate(() => !!window.__axRestored)).toBe(true);
    await page.evaluate(() => startPayment().catch(() => {}));   // Razorpay is blocked here; the order body is what we check
    await expect.poll(() => orders.length).toBe(1);
    expect(orders[0].report_id).toBe(RID);
    expect(orders[0].phone).toBeNull();
    expect(orders[0].email).toBeNull();
  });

  test(`${url}: another product's link does not restore, its own does`, async ({ page }) => {
    const other = PAGES.find(([, p]) => p !== product)[1];
    await setup(page, other, []);
    await page.goto(url + '?rid=' + RID);
    await page.waitForTimeout(500);
    expect(await page.evaluate(() => !!window.__axRestored)).toBe(false);
    expect(await page.evaluate(() => window.REPORT_ID)).toBeNull();
    const own = await page.context().newPage();
    await setup(own, product, []);
    await own.goto(url + '?rid=' + RID);
    await expect.poll(() => own.evaluate(() => !!window.__axRestored)).toBe(true);
  });
}
