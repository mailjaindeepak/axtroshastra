// /en/career-intelligence-v3: form -> Razorpay with no preview. Razorpay and /api/order are stubbed
// (no live keys in CI); /api/kundli, demo pay and the report page are real.
const { test, expect } = require('./fixtures');
const URL_ = '/en/career-intelligence-v3';

async function setup(page, { pay = true } = {}) {
  const seen = { kundli: [], orders: [] };
  page.on('request', (r) => { if (r.url().endsWith('/api/kundli')) seen.kundli.push(JSON.parse(r.postData())); });
  await page.route('**/checkout.razorpay.com/**', (r) => r.fulfill({ contentType: 'application/javascript', body: '' }));
  await page.route('**/api/order', (r) => {
    seen.orders.push(JSON.parse(r.request().postData()));
    return r.fulfill({ json: { key_id: 'k', razorpay_order_id: 'order_x', amount: 49900, currency: 'INR' } });
  });
  await page.addInitScript((pay) => {
    window.Razorpay = function (o) {
      this.open = async () => {
        window.__opened = (window.__opened || 0) + 1;
        if (!pay) return o.modal.ondismiss();
        await fetch('/api/_demo_pay/' + window.REPORT_ID, { method: 'POST' });
        o.handler({ razorpay_payment_id: 'pay_TEST' });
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
  expect(seen.kundli[0]).toMatchObject({ product: 'career_intelligence', variant: URL_, tob: '07:45', time_quality: 'T0' });
  expect(seen.kundli[0].lat).toBeTruthy();
  expect(seen.orders[0].phone).toMatch(/^\+9198114377?4/);
});

test('closing Razorpay keeps the report: the same details reopen payment, changed details make a new one', async ({ page }, info) => {
  const seen = await setup(page, { pay: false });
  await fill(page, info.project.name === 'mobile' ? '9811437743' : '9811437744');
  await submit(page);
  await expect(page.locator('#resume')).toContainText('Payment not completed');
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
