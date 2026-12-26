// ?rid= restore safety, on every funnel page (API fully mocked via page.route):
//  1. a phone/email left in this tab by an EARLIER visitor (sessionStorage axtro_contact) is never sent
//     on a restored Pay (it would re-own the report and redirect delivery),
//  2. a link for one product opened on another product's page does not restore,
//  3. the matching product still restores,
//  4. the rid check, trailing slashes, a slow response that must not overwrite a newer preview,
//     the Razorpay options built on a restored page, and the scroll to the preview.
const { test, expect } = require('./fixtures');

const RID = 'abcd1234efgh5678';
const PL = { Sun: { sign: 'Aries', sign_en: 'Aries', dignity: 'neutral', retro: false } };
const T = {
  blueprint: { moon_sign_en: 'Aries', lagna_en: 'Leo', current_dasha: 'Sun Mahadasha — Moon Antardasha', dasha_till: 'Jan 2027', cur_ad_lord: 'Moon', planets: { ...PL, Moon: { sign: 'Leo', dignity: 'own', retro: false } }, wheel: { career: 'thriving' }, nakshatra: 'x', pada: 1, name: 'X', place: 'P', dob: '1990-01-01' },
  milan: { p1_name: 'A', p2_name: 'B', p1_moon_en: 'Aries', p2_moon_en: 'Leo', p1_nak: 'Ashwini', p2_nak: 'Magha', match_pct: 70, verdict: 'ok' },
  career_intelligence: { name: 'A', dob: '1990-01-01', tob: '10:00', place: 'Delhi', archetype: 'X', archetype_blurb: 'y', chart: { lagna_en: 'Aries', ref_sign: 0, planets: { Sun: { sign_en: 'Aries', sign: 0, dignity: 'own', retro: false } } }, about_you: {}, dimensions: {}, current_md: 'Sun', md_ends: '2030' },
  iq_test: { iq_score: 110, classification: 'Hi', percentile: 70, highlight_1: 'a', highlight_2: 'b' },
  vyapar: { window_label: 'Jan 2027', window_sub: 's', fit_label: 'f', fit_sub: 's', type_label: 't', hard_ends: 'e', breath: 'b' },
  marriage: { moon_sign_en: 'Aries', moon_sign: 'Aries', current_dasha: 'Sun Mahadasha — Moon Antardasha', name: 'N', place: 'P', dob: '1990-01-01', first_window_teaser: 'Jan 2027',
    nakshatra: 'Ashwini', pada: 1, dasha_till: 'Jan 2027', windows_count: 1, horizon: [2026, 2036], timeline_hints: [{ left_pct: 10, width_pct: 20 }], chart: { ref_sign: 0, planets: { Sun: { sign: 0, sign_en: 'Aries' } } } },
  annual_report: { name: 'Asha Rao', basis: 'lagna', moon_sign: 'Aries', lagna_sign: 'Leo', nakshatra: 'Ashwini', period: 'Sun', emphasis_area: 'career', kundli: { Aries: ['Su'] }, planets: [{ name: 'Sun', sign: 'Aries', dignity: 'exalted' }], questions: ['Q1', 'Q2'] },
};
T.career_intelligence_v2 = T.career_intelligence;
const PAGES = [
  ['/en/life-blueprint', 'blueprint'], ['/hi/life-blueprint', 'blueprint'],
  ['/en/compatibility', 'milan'], ['/hi/compatibility', 'milan'],
  ['/en/career-intelligence', 'career_intelligence'], ['/hi/career-intelligence', 'career_intelligence'], ['/en/career-intelligence-v2', 'career_intelligence_v2'], ['/en/career-intelligence-v3', 'career_intelligence'], ['/hi/career-intelligence-v3', 'career_intelligence'],
  ['/en/business-growth', 'vyapar'], ['/hi/business-growth', 'vyapar'],
  ['/en/marriage-v3', 'marriage'], ['/hi/marriage-v3', 'marriage'], ['/en/iq-test', 'iq_test'],
  ['/en/marriage-v2', 'marriage'], ['/hi/marriage-v2', 'marriage'], ['/en/annual-report', 'annual_report'],
  ['/en/marriage', 'marriage'], ['/hi/marriage', 'marriage'],
];
const POPUP = ['/en/marriage', '/hi/marriage'];   // Pay asks for the number in a popup first, so no order goes out on its own

const RZP_STUB = 'window.Razorpay=function(o){window.__rzp=o;this.open=function(){}};';
async function setup(page, product, orders, { delay = 0, calls, gate } = {}) {
  page.on('dialog', (d) => d.dismiss());
  await page.route(/razorpay|google|facebook|doubleclick|fonts\./, (r) => r.abort());
  await page.route(/checkout\.razorpay\.com/, (r) => r.fulfill({ contentType: 'text/javascript', body: RZP_STUB }));
  await page.route('**/api/**', async (r) => {
    const u = new URL(r.request().url());
    if (u.pathname.startsWith('/api/report/')) {
      if (calls) calls.push(u.pathname);
      if (delay) await new Promise((res) => setTimeout(res, delay));
      if (gate) await gate;                                     // held until the test releases it
      return r.fulfill({ json: { paid: false, teaser: T[product], who: { name: 'Asha', dob: '1990-01-01' }, product } });
    }
    if (u.pathname === '/api/order') { orders.push(JSON.parse(r.request().postData())); return r.fulfill({ json: { razorpay_order_id: 'o', amount: 1, currency: 'INR', key_id: 'k' } }); }
    if (u.pathname === '/api/count') return r.fulfill({ json: { count: 5 } });
    return r.fulfill({ json: {} });
  });
}

for (const [url, product] of PAGES) {
  if (POPUP.includes(url)) {
    test(`${url}: a restored Pay asks for the number and never shows an earlier visitor's`, async ({ page }) => {
      const orders = [];
      await page.addInitScript(() => sessionStorage.setItem('axtro_contact', JSON.stringify({ phone: '+919999900001', email: 'b@x.com' })));
      await setup(page, product, orders);
      await page.goto(url + '?rid=' + RID);
      await expect.poll(() => page.evaluate(() => !!window.__axRestored)).toBe(true);
      await expect(page.locator('#t-name')).toContainText('Asha');
      await page.evaluate(() => { startPayment().catch(() => {}); });
      const phone = page.locator('input[type=tel]:visible').last();
      await expect(phone).toBeVisible();
      expect(await phone.inputValue()).toBe('');
      expect(await page.content()).not.toContain('9999900001');
      expect(orders).toEqual([]);
    });
  } else test(`${url}: a stale contact from an earlier visitor is not sent on a restored Pay`, async ({ page }) => {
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
    expect(await page.evaluate(() => sessionStorage.getItem('axtro_contact'))).toBeNull();
    // the Razorpay options are really built on a restored page, with NO contact prefilled
    await expect.poll(() => page.evaluate(() => !!window.__rzp)).toBe(true);
    expect(await page.evaluate(() => Object.keys(window.__rzp.prefill || {}))).toEqual([]);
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

test('rid check: only 8-40 chars of [A-Za-z0-9_-] are ever fetched', async ({ page }) => {
  const calls = [];
  await setup(page, 'blueprint', [], { calls });
  for (const bad of ['short', 'a'.repeat(41), 'abcd1234/../x', 'abc def 12345', 'abcd1234.9']) {
    await page.goto('/en/life-blueprint?rid=' + encodeURIComponent(bad));
    await page.waitForTimeout(250);
    expect(await page.evaluate(() => !!window.__axRestored)).toBe(false);
  }
  expect(calls).toEqual([]);                                   // not one request for a bad rid
  for (const ok of ['abcd1234', 'a'.repeat(40)]) {
    await page.goto('/en/life-blueprint?rid=' + ok);
    await expect.poll(() => page.evaluate(() => !!window.__axRestored)).toBe(true);
  }
});

test('trailing slash does not defeat the product check', async ({ page }) => {
  await setup(page, 'milan', []);
  await page.goto('/en/life-blueprint/?rid=' + RID);           // a milan report on the blueprint page
  await page.waitForTimeout(400);
  expect(await page.evaluate(() => !!window.__axRestored)).toBe(false);
  const own = await page.context().newPage();
  await setup(own, 'blueprint', []);
  await own.goto('/en/life-blueprint/?rid=' + RID);
  await expect.poll(() => own.evaluate(() => !!window.__axRestored)).toBe(true);
});

test('a slow restore response never overwrites a preview the visitor made meanwhile', async ({ page }) => {
  // The restore response is held until the visitor has made a new preview, so the order is fixed (a plain
  // delay raced the page load on slow CI machines).
  let release;
  const gate = new Promise((res) => { release = res; });
  await setup(page, 'blueprint', [], { gate });
  await page.goto('/en/life-blueprint?rid=' + RID);
  await page.evaluate(() => { window.REPORT_ID = 'NEWREPORT123456'; window.AX_CONTACT = { phone: '+919999900009', email: null }; });
  const done = page.waitForEvent('requestfinished', (r) => r.url().includes('/api/report/'));
  release();
  await done;
  await page.waitForTimeout(300);                              // let the restore's promise chain run
  expect(await page.evaluate(() => window.REPORT_ID)).toBe('NEWREPORT123456');
  expect(await page.evaluate(() => window.AX_CONTACT.phone)).toBe('+919999900009');
  expect(await page.evaluate(() => !!window.__axRestored)).toBe(false);
});

for (const url of ['/en/business-growth', '/hi/business-growth']) {
  test(`${url}: a restored visitor lands on the preview, not the top of the page`, async ({ page }) => {
    await setup(page, 'vyapar', []);
    await page.goto(url + '?rid=' + RID);
    await expect.poll(() => page.evaluate(() => window.scrollY), { timeout: 5000 }).toBeGreaterThan(200);
  });
}

// Hostile text typed into the form by SOMEONE ELSE reaches a victim through the ?rid= link (the name in
// `who`, and name/place/partner names echoed in the teaser). It must never run as script on ANY page.
const EVIL = ['"><svg/onload=window.__pwn=(window.__pwn||0)+1>', '<img src=x onerror="window.__pwn=(window.__pwn||0)+1">'];
const hostile = (o, p) => Array.isArray(o) ? o.map((x) => hostile(x, p))
  : (o && typeof o === 'object') ? Object.fromEntries(Object.entries(o).map(([k, v]) =>
      [k, ['name', 'place', 'p1_name', 'p2_name', 'tob'].includes(k) ? p : hostile(v, p)])) : o;

for (const [url, product] of PAGES) {
  EVIL.forEach((payload, i) => {
    test(`${url}: hostile name/place never runs as script (#${i})`, async ({ page }) => {
      const errs = [];
      page.on('pageerror', (e) => errs.push(e.message));
      await setup(page, product, []);
      await page.route('**/api/report/**', (r) => r.fulfill({ json: { paid: false, teaser: hostile(T[product], payload), who: { name: payload, dob: '1990-01-01' }, product } }));
      await page.goto(url + '?rid=' + RID);
      await expect.poll(() => page.evaluate(() => !!window.__axRestored)).toBe(true);
      await page.waitForTimeout(400);
      expect(await page.evaluate(() => window.__pwn || 0)).toBe(0);
    });
  });
}

test('restore asks for exactly /api/report/<rid> and keeps the teaser it got', async ({ page }) => {
  const calls = [];
  await setup(page, 'blueprint', [], { calls });
  await page.goto('/en/life-blueprint?rid=' + RID);
  await expect.poll(() => page.evaluate(() => !!window.__axRestored)).toBe(true);
  expect(calls).toEqual(['/api/report/' + RID]);
  expect(await page.evaluate(() => window.__teaserData.lagna_en)).toBe('Leo');   // the teaser from the response
});

test('a response with no teaser does not restore; a response with no product still does (documented fail-open)', async ({ page }) => {
  await setup(page, 'blueprint', []);
  await page.route('**/api/report/**', (r) => r.fulfill({ json: { paid: false, who: {}, product: 'blueprint' } }));
  await page.goto('/en/life-blueprint?rid=' + RID);
  await page.waitForTimeout(400);
  expect(await page.evaluate(() => !!window.__axRestored)).toBe(false);
  const p2 = await page.context().newPage();
  await setup(p2, 'blueprint', []);
  await p2.route('**/api/report/**', (r) => r.fulfill({ json: { paid: false, teaser: T.blueprint, who: { name: 'Asha', dob: '1990-01-01' } } }));
  await p2.goto('/en/life-blueprint?rid=' + RID);
  await expect.poll(() => p2.evaluate(() => !!window.__axRestored)).toBe(true);
});

test('annual report: the cover shows the saved name and birth date', async ({ page }) => {
  await setup(page, 'annual_report', []);
  await page.goto('/en/annual-report?rid=' + RID);
  await expect(page.locator('#cvDob')).toHaveText('01-01-1990');
  await expect(page.locator('#cvName')).toHaveText('Asha Rao');
});
