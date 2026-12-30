// /en and /hi/life-blueprint-v2: long sales page, form last, no preview. Form -> /api/kundli -> /api/order -> Razorpay.
// All /api calls and Razorpay are stubbed.
const { test, expect } = require('./fixtures');

const RID = 'AbC123xyz_-9';
const CITY = { name: 'Pune', name_hi: 'पुणे', region: 'Maharashtra', country: 'India', label: 'Pune, Maharashtra', lat: 18.52, lon: 73.85, tz: 'Asia/Kolkata' };

async function setup(page, { paid = false, kundli = {}, report } = {}) {
  const calls = { kundli: [], order: [], verify: [] };
  let settled = paid;
  await page.addInitScript(() => {
    window.__fb = [];
    window.fbq = function () { window.__fb.push([].slice.call(arguments)); };   // the page's own snippet keeps an existing fbq
  });
  await page.route('https://checkout.razorpay.com/**', (r) => r.fulfill({ contentType: 'text/javascript',
    body: 'window.Razorpay=function(o){window.__rzp=o;window.__opens=(window.__opens||0)+1;};window.Razorpay.prototype.open=function(){};' }));
  await page.route('**/api/city-suggest*', (r) => r.fulfill({ json: { results: [CITY] } }));
  await page.route('**/api/kundli', (r) => { calls.kundli.push(r.request().postDataJSON()); r.fulfill({ json: { report_id: RID, teaser: { moon_sign_en: 'Scorpio' } }, ...kundli }); });
  await page.route('**/api/order', (r) => { calls.order.push(r.request().postDataJSON()); r.fulfill({ json: { razorpay_order_id: 'order_1', amount: 49900, currency: 'INR', key_id: 'rzp_test_x' } }); });
  await page.route('**/api/verify', (r) => { calls.verify.push(1); settled = true; r.fulfill({ json: { ok: true } }); });
  await page.route('**/api/report/**', (r) => r.fulfill(report || { json: settled ? { paid: true, report: {} } : { paid: false, teaser: { moon_sign_en: 'Scorpio' }, who: { name: 'Asha', dob: '1995-08-15' }, product: 'blueprint' } }));
  await page.route((u) => u.pathname === '/report/' + RID, (r) => r.fulfill({ body: 'the report', contentType: 'text/html' }));
  return calls;
}
async function fill(page) {
  await page.locator('#f-name').pressSequentially('Asha Rao');
  await page.selectOption('#f-gender', 'female');
  await page.fill('#f-dd', '19'); await page.selectOption('#f-mm', '08'); await page.fill('#f-yy', '1991');
  await page.selectOption('#f-hh', '12'); await page.fill('#f-min', '5'); await page.selectOption('#f-ap', 'AM');
  await page.locator('#f-place').pressSequentially('Pun'); await page.locator('#cities div').first().click();
  await page.fill('#f-whatsapp', '98765 43210');
}
const starts = (page) => page.evaluate(() => window.__fb.filter((a) => a[1] === 'FormStart').length);
const opens = (page) => page.evaluate(() => window.__opens || 0);

// Engagement events: read what the page hands to sendBeacon.
async function engagement(page) {
  await page.addInitScript(() => { window.__ev = []; navigator.sendBeacon = (u, b) => { b.text().then((t) => { const e = JSON.parse(t); if (e.label) window.__ev.push(e.event + ':' + e.label); }); return true; }; });
  return () => page.evaluate(() => window.__ev);
}

const LANGS = {
  en: { PATH: '/en/life-blueprint-v2', unpaid: 'Payment was not completed', sum: ['Asha Rao', '19-08-1991', '12:05 AM', 'Pune, Maharashtra', 'Scorpio'],
        noDate: 'does not exist', minutes: 'between 0 and 59', notCharged: 'You have not been charged' },
  hi: { PATH: '/hi/life-blueprint-v2', unpaid: 'भुगतान पूरा नहीं हुआ', sum: ['Asha Rao', '19-08-1991', '12:05 AM', 'पुणे', 'वृश्चिक'],
        noDate: 'मौजूद नहीं है', minutes: '0 से 59', notCharged: 'कोई पैसा नहीं लिया गया' },
};

for (const [lang, { PATH, unpaid, sum, noDate, minutes, notCharged }] of Object.entries(LANGS)) test.describe(lang, () => {
test('form start fires once, on real typing, not on buttons, taps or focus', async ({ page }) => {
  await setup(page); await page.goto(PATH);
  await page.locator('.hero [data-order]').first().click();
  await expect(page.locator('#order')).toBeInViewport();
  await page.locator('#f-name').click(); await page.locator('#f-dd').focus();
  expect(await starts(page)).toBe(0);
  await page.locator('#f-name').pressSequentially('As');
  expect(await starts(page)).toBe(1);
  await page.locator('#f-dd').pressSequentially('19');
  expect(await starts(page)).toBe(1);
});

test('form goes straight to Razorpay, then to the report', async ({ page }) => {
  const calls = await setup(page); await page.goto(PATH); await fill(page);
  await page.locator('#payBtn').click();
  await expect.poll(() => opens(page)).toBe(1);
  expect(calls.kundli[0]).toMatchObject({ name: 'Asha Rao', gender: 'female', dob: '1991-08-19', tob: '00:05', time_quality: 'T0', lat: 18.52, tz: 'Asia/Kolkata', phone: '+919876543210', product: 'blueprint', variant: PATH });
  expect(calls.order[0]).toMatchObject({ report_id: RID, phone: '+919876543210' });
  expect(await page.evaluate(() => window.__rzp.amount)).toBe(49900);
  await page.evaluate(() => window.__rzp.handler({ razorpay_payment_id: 'p', razorpay_order_id: 'order_1', razorpay_signature: 's' }));
  await page.waitForURL('**/report/' + RID);
  expect(calls.verify.length).toBe(1);
});

test('closing Razorpay keeps the details; paying again reuses the report, changed details do not', async ({ page }) => {
  const calls = await setup(page); await page.goto(PATH); await fill(page);
  await page.locator('#payBtn').click();
  await expect.poll(() => opens(page)).toBe(1);
  await page.evaluate(() => window.__rzp.modal.ondismiss());
  await expect(page.locator('#payStatus')).toContainText(unpaid);
  for (const t of sum) await expect(page.locator('#sumList')).toContainText(t);
  await page.locator('#unlockBtn').click();
  await expect.poll(() => opens(page)).toBe(2);
  expect(calls.kundli.length).toBe(1);
  await page.evaluate(() => window.__rzp.modal.ondismiss());
  await page.locator('#editBtn').click();
  await page.locator('#payBtn').click();                       // nothing changed
  await expect.poll(() => opens(page)).toBe(3);
  expect(calls.kundli.length).toBe(1);
  await page.evaluate(() => window.__rzp.modal.ondismiss());
  await page.locator('#editBtn').click(); await page.fill('#f-dd', '20'); await page.locator('#payBtn').click();
  await expect.poll(() => opens(page)).toBe(4);
  expect(calls.kundli.length).toBe(2);
});

test('missing or impossible details are shown next to the field and nothing is sent', async ({ page }) => {
  const calls = await setup(page); await page.goto(PATH);
  await page.locator('#payBtn').click();
  for (const id of ['name', 'gender', 'dob', 'tob', 'place', 'wa']) await expect(page.locator('#e-' + id)).not.toBeEmpty();
  await expect(page.locator('#f-name')).toBeFocused();
  await fill(page); await page.fill('#f-dd', '31'); await page.selectOption('#f-mm', '02'); await page.fill('#f-min', '75');
  await page.locator('#payBtn').click();
  await expect(page.locator('#e-dob')).toContainText(noDate);
  await expect(page.locator('#e-tob')).toContainText(minutes);
  expect(calls.kundli.length).toBe(0);
});

test('unknown birth time: must choose a rough time, then sends the right quality', async ({ page }) => {
  const calls = await setup(page); await page.goto(PATH); await fill(page);
  await page.check('#unknownTime'); await page.locator('#payBtn').click();
  await expect(page.locator('#e-approx')).not.toBeEmpty();
  await page.selectOption('#f-approx', 'shaam'); await page.locator('#payBtn').click();
  await expect.poll(() => calls.kundli.length).toBe(1);
  expect(calls.kundli[0]).toMatchObject({ time_quality: 'T2', time_band: 'shaam', tob: null });
});

test('a server error leaves the form usable and says nothing was charged', async ({ page }) => {
  await setup(page, { kundli: { status: 500, json: { detail: 'boom' } } }); await page.goto(PATH); await fill(page);
  await page.locator('#payBtn').click();
  await expect(page.locator('#e-form')).toContainText(notCharged);
  await expect(page.locator('#payBtn')).toBeEnabled();
  expect(await opens(page)).toBe(0);
});

test('reminder link opens the order summary and pays with the saved number', async ({ page }) => {
  const calls = await setup(page); await page.goto(PATH + '?rid=' + RID);
  await expect(page.locator('#sumList')).toContainText('Asha');
  await expect(page.locator('#kundliForm')).toBeHidden();
  await page.locator('#unlockBtn').click();
  await expect.poll(() => opens(page)).toBe(1);
  expect(calls.order[0]).toMatchObject({ report_id: RID, phone: null });
});

test('no sideways scroll, sticky button hides at the form', async ({ page }) => {
  await setup(page); await page.goto(PATH);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  await expect(page.locator('.axs-nav-btn')).toBeVisible();
  await expect(page.locator('#stickyBar')).toBeHidden();
  await page.evaluate((s) => document.querySelector(s).scrollIntoView({ behavior: 'instant' }), '.qs');
  await expect(page.locator('#stickyBar')).toBeVisible();
  await page.locator('#order h2').scrollIntoViewIfNeeded();
  await page.evaluate(() => document.getElementById('order').scrollIntoView({ behavior: 'instant' }));
  await expect(page.locator('#stickyBar')).toBeHidden();
});

test('scroll depth is sent once each at 25, 50 and 75', async ({ page }) => {
  await setup(page); const sent = await engagement(page); await page.goto(PATH);
  const to = (p) => page.evaluate((x) => scrollTo({ top: (document.documentElement.scrollHeight - innerHeight) * x, behavior: 'instant' }), p);
  await to(0.2); await page.waitForTimeout(150); expect(await sent()).toEqual([]);
  await to(0.3); await expect.poll(sent).toEqual(['scroll:25']);
  await to(0.8); await expect.poll(sent).toEqual(['scroll:25', 'scroll:50', 'scroll:75']);
  await to(0); await to(0.9); await page.waitForTimeout(200); expect((await sent()).length).toBe(3);
});

test('each button is named, and its jump to the form is not counted as scrolling', async ({ page }) => {
  await setup(page); const sent = await engagement(page); await page.goto(PATH);
  const [first, ...rest] = ['get_my_report_hero', 'pay_499'];
  await page.locator('[data-ev=' + first + ']').click();
  await page.waitForTimeout(1700);
  expect(await sent()).toEqual(['button_click:' + first]);
  for (const b of rest) await page.locator('[data-ev=' + b + ']').click();
  await page.evaluate((s) => document.querySelector(s).scrollIntoView({ behavior: 'instant' }), '#inside'); await page.locator('[data-ev=get_my_report_sticky]').click();
  // going to the pay button is real scrolling, so a depth event may sit between the clicks
  await expect.poll(async () => (await sent()).filter((x) => x.startsWith('button_click'))).toEqual([first, ...rest, 'get_my_report_sticky'].map((x) => 'button_click:' + x));
  expect(await page.evaluate(() => window.__fb.filter((a) => /FormStart/.test(a[1])).length)).toBe(0);
});

test('language switch carries the birth details, not the name or the report, and is not a second form start', async ({ page }) => {
  const other = LANGS[lang === 'en' ? 'hi' : 'en'];
  const calls = await setup(page); await page.goto(PATH); await fill(page);
  await page.locator('#payBtn').click(); await expect.poll(() => opens(page)).toBe(1);        // a report in this language exists
  await page.evaluate(() => window.__rzp.modal.ondismiss());
  await page.locator('#axlang a:not(.on)').click();
  await page.waitForURL('**' + other.PATH);
  await expect(page.locator('#f-dd')).toHaveValue('19');
  for (const [id, v] of [['name', ''], ['gender', 'female'], ['mm', '08'], ['yy', '1991'], ['hh', '12'], ['min', '5'], ['ap', 'AM'], ['place', 'Pune, Maharashtra'], ['whatsapp', '98765 43210']])
    await expect(page.locator('#f-' + id)).toHaveValue(v);
  await expect(page.locator('#kundliForm')).toBeVisible();
  expect(await page.evaluate(() => window.REPORT_ID)).toBe(null);
  await page.locator('#f-name').pressSequentially('आशा');
  expect(await starts(page)).toBe(0);                                                          // already counted on the first page
  await page.locator('#payBtn').click(); await expect.poll(() => calls.kundli.length).toBe(2);
  expect(calls.kundli[1]).toMatchObject({ name: 'आशा', variant: other.PATH, lat: 18.52, tob: '00:05' });
  await page.reload();
  await expect(page.locator('#f-dd')).toHaveValue('');                                         // carried once, not on a refresh
});

test('the switch does not cover the brand line', async ({ page }) => {
  await setup(page); await page.goto(PATH);
  const a = await page.locator('#axlang').boundingBox(), b = await page.locator('.brand').boundingBox();
  expect(b.y).toBeGreaterThanOrEqual(a.y + a.height);
});

test('price, buy button and promise are on the first screen', async ({ page }) => {
  await setup(page); await page.goto(PATH);
  for (const s of ['.deal', '[data-ev=get_my_report_hero]', '.hero .fine']) await expect(page.locator(s)).toBeInViewport({ ratio: 1 });
});

test('sticky bar shows as soon as the hero is gone', async ({ page }) => {
  await setup(page); await page.goto(PATH);
  await page.evaluate(() => scrollTo({ top: document.querySelector('.hero').offsetHeight + 5, behavior: 'instant' }));
  await expect(page.locator('#stickyBar')).toBeVisible();
});

test('sample pages open full size and close', async ({ page }) => {
  await setup(page); await page.goto(PATH);
  for (const n of [lang === 'en' ? '6' : '5']) {
    const b = page.locator('[data-p="' + n + '"]');                       // mostly behind the wheel: tap the edge that shows
    await b.click({ position: { x: (await b.evaluate((e) => e.offsetWidth)) - 6, y: 60 } });
    await expect(page.locator('#viewerCap')).toContainText(lang === 'en' ? 'page ' + n + ' of 45' : 'पन्ना ' + n + ' (कुल 42)');
    await expect.poll(() => page.evaluate(() => document.getElementById('viewerImg').naturalWidth)).toBe(650);
    await page.locator('#viewerX').click();
    await expect(page.locator('#viewer')).toBeHidden();
  }
});
});
