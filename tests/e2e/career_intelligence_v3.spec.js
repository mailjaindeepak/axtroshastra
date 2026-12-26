// /en/career-intelligence-v3: form -> Razorpay with no preview. Razorpay and /api/order are stubbed
// (no live keys in CI); /api/kundli, demo pay and the report page are real.
const { test, expect } = require('./fixtures');
const URL_ = '/en/career-intelligence-v3';

async function setup(page, { pay = true } = {}) {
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
    window.fbq = (kind, name) => window.__log('fbq ' + name);
    window.dataLayer = [];
    window.dataLayer.push = function (a) { if (a && a[0] === 'event') window.__log('gtag ' + a[1]); return Array.prototype.push.apply(this, arguments); };
    window.Razorpay = function (o) {
      window.__rzp = { key: o.key, order_id: o.order_id, amount: o.amount, currency: o.currency, prefill: o.prefill };
      this.open = async () => {
        window.__opened = (window.__opened || 0) + 1;
        if (!pay) return o.modal.ondismiss();
        o.handler({ razorpay_payment_id: 'pay_TEST', razorpay_order_id: 'order_x', razorpay_signature: 'sig' });
      };
    };
  }, pay);
  await page.goto(URL_);
  return seen;
}
async function fill(page, phone, { time = true } = {}) {
  await page.fill('#f-name', 'Variant Buyer');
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
    const seen = await setup(page);
    await page.route('**/api/order', async (r) => {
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
  await page.click('.see');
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
