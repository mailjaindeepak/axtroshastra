// /en/career-intelligence-v3: form -> Razorpay with no preview. Razorpay and /api/order are stubbed
// (no live keys in CI); /api/kundli, demo pay and the report page are real.
const { test, expect } = require('./fixtures');
const URL_ = '/en/career-intelligence-v3';

async function setup(page, { pay = true, query = '' } = {}) {
  const seen = { kundli: [], orders: [], verified: 0, events: [] };
  await page.exposeFunction('__log', (e) => { seen.events.push(e); });
  page.on('request', (r) => { if (r.url().endsWith('/api/kundli')) seen.kundli.push(JSON.parse(r.postData())); });
  await page.route('**/checkout.razorpay.com/**', (r) => r.fulfill({ contentType: 'application/javascript', body: '' }));
  await page.route('**/api/order', (r) => {
    seen.orders.push(JSON.parse(r.request().postData()));
    return r.fulfill({ json: { key_id: 'k', razorpay_order_id: 'order_x', amount: 49900, currency: 'INR' } });
  });
  // as in production, the report becomes paid only because the page called /api/verify
  await page.route('**/api/verify', async (r) => {
    seen.verified++;
    expect(JSON.parse(r.request().postData())).toEqual({ razorpay_payment_id: 'pay_TEST', razorpay_order_id: 'order_x', razorpay_signature: 'sig' });
    await page.request.post('/api/_demo_pay/' + seen.orders.at(-1).report_id);
    return r.fulfill({ json: { ok: true } });
  });
  await page.addInitScript((pay) => {
    window.fbq = (kind, name, data, opt) => { window.__log('fbq ' + name); if (name === 'Purchase') window.__log('buy ' + JSON.stringify([data, opt])); };
    window.dataLayer = [];
    window.dataLayer.push = function (a) { if (a && a[0] === 'event') { window.__log('gtag ' + a[1]); if (a[1] === 'purchase') window.__log('ga ' + JSON.stringify(a[2])); } return Array.prototype.push.apply(this, arguments); };
    window.Razorpay = function (o) {
      window.__rzp = { key: o.key, order_id: o.order_id, amount: o.amount, currency: o.currency, prefill: o.prefill };
      this.open = async () => {
        window.__opened = (window.__opened || 0) + 1;
        if (!pay) return o.modal.ondismiss();
        o.handler({ razorpay_payment_id: 'pay_TEST', razorpay_order_id: 'order_x', razorpay_signature: 'sig' });
      };
    };
  }, pay);
  await page.goto(URL_ + query);
  return seen;
}
async function fill(page, phone, { time = true } = {}) {
  await page.locator('#f-name').pressSequentially('Variant Buyer');   // real typing: form_start ignores scripted input
  await page.fill('#f-dd', '18'); await page.selectOption('#f-mm', '05'); await page.fill('#f-yy', '1984');
  if (time) { await page.selectOption('#f-hh', '7'); await page.fill('#f-mm2', '45'); await page.selectOption('#f-ap', 'AM'); }
  await page.fill('#f-place', 'Jaipur');
  await page.locator('#f-place-list .ci', { hasText: 'Jaipur' }).first().click();
  await page.fill('#f-whatsapp', phone);
}
const submit = (page) => page.locator('#kundliForm button[type="submit"]').click();

test('form goes straight to payment, then to the paid report', async ({ page }, info) => {
  const seen = await setup(page);
  await fill(page, info.project.name === 'mobile' ? '9811437741' : '9811437742');
  await submit(page);
  await page.waitForURL(/\/report\//, { timeout: 25_000 });
  await expect(page.getByText('Your 9 career questions, answered')).toBeVisible();
  expect(seen.verified).toBe(1);
  for (const e of ['fbq Lead', 'fbq InitiateCheckout', 'fbq Purchase', 'gtag form_start', 'gtag generate_lead', 'gtag begin_checkout', 'gtag purchase'])
    expect(seen.events.filter((x) => x === e), e).toHaveLength(1);
  expect(seen.events).toContain('ga ' + JSON.stringify({ transaction_id: seen.orders[0].report_id, currency: 'INR', value: 499 }));
  expect(seen.events).toContain('buy ' + JSON.stringify([{ value: 499, currency: 'INR' }, { eventID: seen.orders[0].report_id }]));
  expect(seen.kundli[0]).toMatchObject({ product: 'career_intelligence', variant: URL_, tob: '07:45', time_quality: 'T0' });
  expect(seen.kundli[0].lat).toBeTruthy();
  expect(seen.orders[0].phone).toMatch(/^\+9198114377?4/);
});

test('closing Razorpay keeps the report: the same details reopen payment, changed details make a new one', async ({ page }, info) => {
  const seen = await setup(page, { pay: false });
  await fill(page, info.project.name === 'mobile' ? '9811437743' : '9811437744');
  await submit(page);
  await expect(page.locator('#resume')).toContainText('Payment not completed');
  expect(await page.evaluate(() => window.__rzp)).toEqual({ key: 'k', order_id: 'order_x', amount: 49900, currency: 'INR', prefill: { contact: seen.kundli[0].phone } });
  await page.click('#resumeBtn');
  await expect.poll(() => page.evaluate(() => window.__opened)).toBe(2);
  await page.click('#resumeAlt');
  await submit(page);
  await expect.poll(() => page.evaluate(() => window.__opened)).toBe(3);
  expect(seen.kundli).toHaveLength(1);
  expect(new Set(seen.orders.map((o) => o.report_id)).size).toBe(1);
  await page.click('#resumeAlt');
  await page.fill('#f-dd', '19');
  await submit(page);
  await expect.poll(() => page.evaluate(() => window.__opened)).toBe(4);
  expect(seen.kundli).toHaveLength(2);
  expect(new Set(seen.orders.map((o) => o.report_id)).size).toBe(2);
});

test('missing or impossible answers are shown inline and never sent', async ({ page }) => {
  const seen = await setup(page);
  await fill(page, '9811437745', { time: false });
  await submit(page);
  await expect(page.locator('#f-tob-hint')).toContainText('hour, minute and AM/PM');
  await page.check('#unknownTime');
  await submit(page);
  await expect(page.locator('#f-approx-hint')).toContainText('rough time');
  await page.selectOption('#f-approx', 'unknown');
  await page.fill('#f-dd', '31'); await page.selectOption('#f-mm', '02');
  await submit(page);
  await expect(page.locator('#f-dob-hint')).toContainText("doesn't exist");
  await page.fill('#f-dd', '18');
  // an impossible minute is refused, never changed to 59
  await page.uncheck('#unknownTime');
  await page.selectOption('#f-hh', '7'); await page.selectOption('#f-ap', 'AM'); await page.fill('#f-mm2', '75');
  await submit(page);
  expect(await page.inputValue('#f-mm2')).toBe('75');
  expect(await page.$eval('#f-mm2', (e) => e.matches(':invalid') && e === document.activeElement)).toBe(true);
  expect(await page.inputValue('#f-tob')).toBe('');
  await page.fill('#f-mm2', '45');
  await page.fill('#f-whatsapp', '12345');
  await submit(page);
  await expect(page.locator('#f-wa-hint')).toContainText('valid 10-digit');
  expect(seen.kundli).toHaveLength(0);
});

test('Razorpay script failed to load: trying again fetches it and opens payment', async ({ page }, info) => {
  const seen = await setup(page, { pay: false });
  await page.evaluate(() => { window.__R = window.Razorpay; delete window.Razorpay; });
  await page.route('**/checkout.razorpay.com/**', (r) => r.abort());
  await fill(page, info.project.name === 'mobile' ? '9811437747' : '9811437748');
  await submit(page);
  await expect(page.locator('#resume')).toContainText("Payment didn't open");
  expect(seen.orders).toHaveLength(0);
  await page.route('**/checkout.razorpay.com/**', (r) => r.fulfill({ contentType: 'application/javascript', body: 'window.Razorpay = window.__R;' }));
  await page.click('#resumeBtn');
  await expect.poll(() => page.evaluate(() => window.__opened)).toBe(1);
});

test('an order request that hangs gives the page back', async ({ page }, info) => {
  await page.clock.install();
  await setup(page);
  await page.route('**/api/order', () => {});
  await fill(page, info.project.name === 'mobile' ? '9811437749' : '9811437750');
  await submit(page);
  await expect(page.locator('#waitP')).toHaveText('Opening secure payment');
  await page.clock.fastForward(21_000);
  await expect(page.locator('#resume')).toContainText("Payment didn't open");
  await expect(page.locator('#wait')).toBeHidden();
});

test('a used free pass says so, and paying then works without it', async ({ page }, info) => {
  const seen = await setup(page, { pay: false, query: '?pass=USED1' });
  await page.route('**/api/order', (r) => {
    const b = JSON.parse(r.request().postData());
    return b.pass ? r.fulfill({ json: { error: 'invalid_pass' } }) : r.fallback();
  });
  await fill(page, info.project.name === 'mobile' ? '9811437765' : '9811437766');
  await submit(page);
  await expect(page.locator('#resumeH')).toHaveText('This free pass has been used');
  await page.click('#resumeBtn');
  await expect.poll(() => page.evaluate(() => window.__opened)).toBe(1);
  expect(seen.orders).toHaveLength(1);
  expect(seen.orders[0].pass).toBe(null);
});

test('win-back link: shows continue to payment, and orders the saved report without a phone', async ({ page }, info) => {
  const seen = await setup(page, { pay: false });
  await fill(page, info.project.name === 'mobile' ? '9811437760' : '9811437761');
  await submit(page);
  await expect(page.locator('#resume')).toBeVisible();
  const rid = seen.orders[0].report_id;
  await page.evaluate(() => { sessionStorage.clear(); localStorage.clear(); });
  await page.goto(URL_ + '?rid=' + rid);
  await expect(page.locator('#resumeH')).toHaveText('Variant, your report is ready to unlock');
  await expect(page.locator('#kundliForm')).toBeHidden();
  await page.click('#resumeBtn');
  await expect.poll(() => seen.orders.length).toBe(2);
  expect(seen.orders[1]).toMatchObject({ report_id: rid, phone: null });
});

test('back from the paid report: no stuck "building" screen, and the report opens again', async ({ page }, info) => {
  await setup(page);
  let opened = 0;
  await page.route('**/report/*', (r) => r.request().isNavigationRequest() ? (opened++, r.fulfill({ status: 204 })) : r.fallback());   // stay on the page
  await fill(page, info.project.name === 'mobile' ? '9811437762' : '9811437763');
  await submit(page);
  await expect.poll(() => opened, { timeout: 20_000 }).toBe(1);
  await expect(page.locator('#wait')).toBeVisible();
  await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true })));
  await expect(page.locator('#wait')).toBeHidden();
  await expect(page.locator('#resumeH')).toHaveText('Your report is ready');
  await page.click('#resumeBtn');
  await expect.poll(() => opened).toBe(2);
  await page.click('#resumeAlt');
  await expect(page.locator('#kundliForm')).toBeVisible();
  await expect(page.locator('#resumeBtn')).toContainText('Continue to payment');
});

test('a save that hangs gives the form back', async ({ page }) => {
  await page.clock.install();
  await setup(page);
  await page.route('**/api/kundli', () => {});
  await fill(page, '9811437755');
  await submit(page);
  await expect(page.locator('#waitP')).toHaveText('Working out your chart');
  await page.clock.fastForward(31_000);
  await expect(page.locator('#formErr')).toContainText('not been charged');
  await expect(page.locator('#wait')).toBeHidden();
});

test('paid but the report check hangs: says not to pay again and links to the report', async ({ page }, info) => {
  await page.clock.install();
  await setup(page);
  await page.route('**/api/report/*', () => {});
  await fill(page, info.project.name === 'mobile' ? '9811437756' : '9811437757');
  await submit(page);
  await expect(page.locator('#waitP')).toHaveText('Building your report');
  for (let i = 0; i < 12; i++) await page.clock.runFor(10_000);
  await expect(page.locator('#waitS')).toContainText("don't pay again");
  await expect(page.locator('#waitS a')).toHaveAttribute('href', /^\/report\//);
  // open it, then come back: the message must not cover the page for good
  await page.route('**/report/*', (r) => r.request().isNavigationRequest() ? r.fulfill({ status: 204 }) : r.fallback());
  await page.click('#waitS a');
  await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true })));
  await expect(page.locator('#wait')).toBeHidden();
});

for (const rough of [true, false]) {
  test(`Back button: the birth time shown is the one sent (${rough ? 'rough' : 'exact'})`, async ({ page }, info) => {
    const seen = await setup(page, { pay: false });
    await fill(page, (info.project.name === 'mobile' ? '98114377' : '98114378') + (rough ? '58' : '59'));
    if (rough) { await page.check('#unknownTime'); await page.selectOption('#f-approx', 'din'); }
    await page.goto('/privacy');
    await page.goBack();
    await expect(page.locator('#unknownTime')).toBeChecked({ checked: rough });
    await expect(page.locator('#tobApprox')).toBeVisible({ visible: rough });
    await expect(page.locator('#tobField')).toBeVisible({ visible: !rough });
    // browsers do not restore day and year (autocomplete off); the form asks for them again
    await page.fill('#f-dd', '18');
    await page.fill('#f-yy', '1984');
    await page.fill('#f-place', 'Jaipur');
    await page.locator('#f-place-list .ci', { hasText: 'Jaipur' }).first().click();
    await submit(page);
    await expect(page.locator('#resume')).toBeVisible();
    expect(seen.kundli[0]).toMatchObject(rough ? { time_quality: 'T2', time_band: 'din', tob: null } : { time_quality: 'T0', tob: '07:45' });
  });
}

for (const [what, reply] of [['a free pass', { free: true }], ['an already paid report', { already_paid: true }]]) {
  test(`${what} opens the report without Razorpay`, async ({ page }, info) => {
    const seen = await setup(page, { query: reply.free ? '?pass=PASS123' : '' });
    await page.route('**/api/order', async (r) => {
      expect(JSON.parse(r.request().postData()).pass).toBe(reply.free ? 'PASS123' : null);
      await page.request.post('/api/_demo_pay/' + JSON.parse(r.request().postData()).report_id);
      return r.fulfill({ json: reply });
    });
    await fill(page, (info.project.name === 'mobile' ? '98114377' : '98114378') + (reply.free ? '51' : '52'));
    await submit(page);
    await page.waitForURL(/\/report\//, { timeout: 15_000 });
    expect(seen.events).not.toContain('fbq Purchase');
    expect(seen.verified).toBe(0);
  });
}

test('a bad minute left behind does not block "no idea" silently', async ({ page }, info) => {
  const seen = await setup(page, { pay: false });
  await fill(page, info.project.name === 'mobile' ? '9811437753' : '9811437754');
  await page.fill('#f-mm2', '.5');
  await page.check('#unknownTime');
  await page.selectOption('#f-approx', 'unknown');
  await submit(page);
  await expect(page.locator('#resume')).toBeVisible();
  expect(seen.kundli[0]).toMatchObject({ time_quality: 'T3', tob: null });
});

test('a failed save says so and does not open payment', async ({ page }) => {
  const seen = await setup(page);
  await page.route('**/api/kundli', (r) => r.fulfill({ status: 500, body: 'no' }));
  await fill(page, '9811437746');
  await submit(page);
  await expect(page.locator('#formErr')).toContainText('not been charged');
  expect(seen.orders).toHaveLength(0);
});

test('sample pages open full size and close', async ({ page }) => {
  await setup(page);
  await page.click('.nine .shot');
  await expect(page.locator('#viewer')).toBeVisible();
  await expect(page.locator('#viewerCap')).toHaveText('Sample report, page 2 of 59');
  await page.click('#viewerX');
  await expect(page.locator('#viewer')).toBeHidden();
});

test('no sideways scroll, and the bottom bar steps aside at the form', async ({ page }) => {
  await setup(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
  await expect(page.locator('#stickyBar')).toBeHidden();
  await page.locator('#who').scrollIntoViewIfNeeded();
  await expect(page.locator('#stickyBar')).toBeVisible();
  await page.locator('#kundliForm').scrollIntoViewIfNeeded();
  await expect(page.locator('#stickyBar')).toBeHidden();
});

// Ads are optimised on this event, so it must reach Meta, X and our own database, once per page load.
test('form started: sent to Meta, X and our server on the first real entry, once', async ({ page }) => {
  await page.route(/facebook\.net|ads-twitter|googletagmanager/, (r) => r.abort());   // calls stay in the pixels' own queues
  const saved = [];
  page.on('response', (r) => { if (r.url().endsWith('/api/event')) saved.push([JSON.parse(r.request().postData()).event, r.status()]); });
  const sent = () => page.evaluate(() => ({
    meta: window.fbq.queue.map((a) => [...a]).filter((a) => a[1] === 'FormStart'),
    x: window.twq.queue.map((a) => [...a]).filter((a) => a[0] === 'event').map((a) => a[1]),
  }));
  await page.goto(URL_);
  await page.click('.cta a.btn');                       // going to the form is not starting it
  expect(await sent()).toEqual({ meta: [], x: [] });
  await page.click('#f-name');                          // nor is a tap
  expect(await sent()).toEqual({ meta: [], x: [] });
  await page.locator('#f-name').pressSequentially('Asha'); await page.locator('#f-dd').pressSequentially('1');
  await expect.poll(() => saved.filter((e) => e[0] === 'form_start')).toEqual([['form_start', 200]]);
  expect(await sent()).toEqual({ meta: [['trackCustom', 'FormStart']], x: ['tw-rgvp6-rix15'] });
});

test('language switch carries the birth details, not the name', async ({ page }) => {
  await setup(page);
  await fill(page, '9811437748');
  await page.click('#axlang a[hreflang="hi"]');
  await page.waitForURL('**/hi/career-intelligence-v3');
  await expect(page.locator('#f-dd')).toHaveValue('18');
  await expect(page.locator('#f-mm')).toHaveValue('05');
  await expect(page.locator('#f-tob')).toHaveValue('07:45');
  await expect(page.locator('#f-place')).toHaveValue(/Jaipur/);
  await expect(page.locator('#f-whatsapp')).toHaveValue('9811437748');
  await expect(page.locator('#f-name')).toHaveValue('');
});

test('Hindi page: form goes straight to payment and orders the Hindi report', async ({ page }) => {
  const seen = await setup(page, { pay: false });
  await page.goto('/hi/career-intelligence-v3');
  await fill(page, '9811437749');
  await submit(page);
  await expect(page.locator('#resumeH')).toHaveText('पेमेंट पूरा नहीं हुआ');
  expect(seen.kundli[0]).toMatchObject({ product: 'career_intelligence', variant: '/hi/career-intelligence-v3' });
  expect(seen.orders).toHaveLength(1);
});

// axEvent is the shared beacon's; replace it so these tests see exactly what the page sends.
async function engagement(page, path) {
  await page.addInitScript(() => { window.__ev = []; Object.defineProperty(window, 'axEvent', { get: () => (n, l) => window.__ev.push(n + ':' + l), set() {} }); });
  await page.goto(path);
  return () => page.evaluate(() => window.__ev);
}
for (const path of [URL_, '/hi/career-intelligence-v3']) {
  test(`${path}: scroll depth is sent once each at 25, 50 and 75`, async ({ page }) => {
    const sent = await engagement(page, path);
    const to = (p) => page.evaluate((x) => scrollTo({ top: (document.documentElement.scrollHeight - innerHeight) * x, behavior: 'instant' }), p);
    await to(0.2); await page.waitForTimeout(150); expect(await sent()).toEqual([]);
    await to(0.3); await expect.poll(sent).toEqual(['scroll:25']);
    await to(0.8); await expect.poll(sent).toEqual(['scroll:25', 'scroll:50', 'scroll:75']);
    await to(0); await to(0.9); await page.waitForTimeout(200); expect(await sent()).toHaveLength(3);
  });

  test(`${path}: button clicks are named, and a jump to the form is not counted as scrolling`, async ({ page }) => {
    const sent = await engagement(page, path);
    await page.click('[data-ev=get_my_report_hero]');
    await page.waitForTimeout(1700);
    expect(await sent()).toEqual(['button_click:get_my_report_hero']);
    await page.click('[data-ev=pay_499]');
    await page.click('[data-ev=sample_page_54]'); await page.click('#viewerX');
    await page.evaluate(() => document.getElementById('who').scrollIntoView({ behavior: 'instant' }));   // the bar is hidden near the form
    await page.click('[data-ev=get_my_report_sticky]');
    const clicks = async () => (await sent()).filter((x) => x.startsWith('button_click'));   // reaching the Pay button may pass 75%
    await expect.poll(clicks).toEqual(['get_my_report_hero', 'pay_499', 'sample_page_54', 'get_my_report_sticky'].map((x) => 'button_click:' + x));
  });
}

// v4 is this page sold at the full MRP of Rs 999: same flow, and the ad platforms are told 999.
for (const [path, phone] of [['/en/career-intelligence-v4', '981143776'], ['/hi/career-intelligence-v4', '981143777']]) {
  test(`${path} sells at Rs 999 and reports 999`, async ({ page }, info) => {
    const seen = await setup(page);
    await page.goto(path);
    await expect(page.locator('.deal')).toHaveText('MRP ₹999');
    await expect(page.locator('#order .price')).toHaveText('₹999 MRP');
    await fill(page, phone + (info.project.name === 'mobile' ? '1' : '2'));
    await submit(page);
    await page.waitForURL(/\/report\//, { timeout: 25_000 });
    expect(seen.kundli[0]).toMatchObject({ product: 'career_intelligence', variant: path });
    expect(seen.events).toContain('buy ' + JSON.stringify([{ value: 999, currency: 'INR' }, { eventID: seen.orders[0].report_id }]));
    expect(seen.events).toContain('ga ' + JSON.stringify({ transaction_id: seen.orders[0].report_id, currency: 'INR', value: 999 }));
  });
}
