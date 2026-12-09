// Win-back link: /en/life-blueprint?rid=<id> restores the saved preview (no form fill),
// shows the Pay button, asks for the WhatsApp number, and pays. Paid rid -> /report/<id>.
// 404 / no rid -> page untouched. All /api calls are mocked (no backend data needed).
const { test, expect } = require('./fixtures');

const RID = 'AbC123xyz_-9';
const TEASER = { lagna_en: 'Aries', planets: {}, wheel: {}, sections: [] };

async function mockApi(page, reportReply, orderCalls) {
  await page.route('**/api/report/**', (r) => r.fulfill(reportReply));
  await page.route('**/api/order', (r) => {
    orderCalls.push(r.request().postDataJSON());
    r.fulfill({ json: { error: 'stop_here' } });   // stop before Razorpay
  });
  await page.route('**/api/count', (r) => r.fulfill({ json: { count: 0 } }));
}

test('unpaid rid restores the preview (name + DOB) and Pay orders with NO phone (server uses the saved one)', async ({ page }) => {
  const orders = [];
  await mockApi(page, { json: { paid: false, teaser: TEASER, who: { name: 'Asha', dob: '1995-08-15' } } }, orders);
  page.on('dialog', (d) => { throw new Error('no browser dialog expected: ' + d.type()); });
  await page.goto('/en/life-blueprint?rid=' + RID);
  await expect(page.locator('#teaser')).toHaveClass(/show/);
  expect(await page.evaluate(() => window.REPORT_ID)).toBe(RID);
  await expect(page.locator('.ps-cv-name')).toHaveText('Asha');
  await expect(page.locator('.ps-cv-dob')).toContainText('15 August 1995');
  await page.locator('#unlockBtn').click();
  await expect.poll(() => orders.length).toBe(1);
  expect(orders[0].report_id).toBe(RID);
  expect(orders[0].phone).toBeNull();
});

test('paid rid redirects to the report', async ({ page }) => {
  await mockApi(page, { json: { paid: true, report: {} } }, []);
  await page.route((u) => u.pathname === '/report/' + RID, (r) => r.fulfill({ body: 'report', contentType: 'text/html' }));
  await page.goto('/en/life-blueprint?rid=' + RID);
  await page.waitForURL('**/report/' + RID);
});

test('unknown rid (404) and bad rid leave the page unchanged', async ({ page }) => {
  const orders = [];
  await mockApi(page, { status: 404, json: { detail: 'report not found' } }, orders);
  for (const q of ['?rid=' + RID, '?rid=short', '']) {
    await page.goto('/en/life-blueprint' + q);
    await page.waitForTimeout(300);
    await expect(page.locator('#teaser')).not.toHaveClass(/show/);
    expect(await page.evaluate(() => window.REPORT_ID)).toBeNull();
  }
});

// A restored cover shows text a DIFFERENT person typed into the form earlier (the ?rid= link can
// be forwarded), so it must be shown as text, never run as HTML.
test('restored cover escapes a hostile name (no script runs, name shown as text)', async ({ page }) => {
  const evil = '<svg/onload=window.__xss=1>Eve';
  await mockApi(page, { json: { paid: false, teaser: TEASER, who: { name: evil, dob: '1995-08-15' } } }, []);
  await page.goto('/en/life-blueprint?rid=' + RID);
  await expect(page.locator('#teaser')).toHaveClass(/show/);
  expect(await page.evaluate(() => window.__xss)).toBeUndefined();
  await expect(page.locator('.ps-cv-name')).toHaveText(evil);
});
