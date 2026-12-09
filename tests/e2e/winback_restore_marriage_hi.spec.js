// Win-back link ?rid=<id> on marriage-v3 (EN + HI) and the Hindi Life Blueprint page.
// Unpaid rid -> saved preview + Pay orders with phone null (server uses the saved number), no dialog.
// Paid rid -> /report/<id>. 404 / bad rid -> page unchanged. All /api calls mocked.
const { test, expect } = require('./fixtures');

const RID = 'AbC123xyz_-9';
const TEASER = { lagna_en: 'Aries', planets: {}, wheel: {}, sections: [] };
const PAGES = [
  { name: 'marriage-v3 EN', url: '/en/marriage-v3', pay: '#stickyBtn' },
  { name: 'marriage-v3 HI', url: '/hi/marriage-v3', pay: '#stickyBtn' },
  { name: 'life-blueprint HI', url: '/hi/life-blueprint', pay: '#unlockBtn', name_sel: '#tv-cv-name', dob_sel: '#tv-cv-dob', dob: '15 अगस्त 1995' },
];

async function mockApi(page, reportReply, orderCalls) {
  await page.route('**/api/report/**', (r) => r.fulfill(reportReply));
  await page.route('**/api/order', (r) => {
    orderCalls.push(r.request().postDataJSON());
    r.fulfill({ json: { error: 'stop_here' } });   // stop before Razorpay
  });
  await page.route('**/api/count', (r) => r.fulfill({ json: { count: 0 } }));
}

for (const p of PAGES) {
  test.describe(p.name, () => {
    test('unpaid rid restores the preview and Pay orders with phone null, no dialog', async ({ page }) => {
      const orders = [];
      await mockApi(page, { json: { paid: false, teaser: TEASER, who: { name: 'Asha', dob: '1995-08-15' } } }, orders);
      page.on('dialog', (d) => { throw new Error('no browser dialog expected: ' + d.type()); });
      await page.goto(p.url + '?rid=' + RID);
      await expect(page.locator('#teaser')).toHaveClass(/show/);
      expect(await page.evaluate(() => window.REPORT_ID)).toBe(RID);
      if (p.name_sel) {
        await expect(page.locator(p.name_sel)).toHaveText('Asha');
        await expect(page.locator(p.dob_sel)).toContainText(p.dob);
      }
      await page.locator(p.pay).evaluate((el) => el.click());
      await expect.poll(() => orders.length).toBe(1);
      expect(orders[0].report_id).toBe(RID);
      expect(orders[0].phone).toBeNull();
    });

    test('paid rid redirects to the report', async ({ page }) => {
      await mockApi(page, { json: { paid: true, report: {} } }, []);
      await page.route((u) => u.pathname === '/report/' + RID, (r) => r.fulfill({ body: 'report', contentType: 'text/html' }));
      await page.goto(p.url + '?rid=' + RID);
      await page.waitForURL('**/report/' + RID);
    });

    test('unknown rid (404) and bad rid leave the page unchanged', async ({ page }) => {
      await mockApi(page, { status: 404, json: { detail: 'report not found' } }, []);
      for (const q of ['?rid=' + RID, '?rid=short', '']) {
        await page.goto(p.url + q);
        await page.waitForTimeout(300);
        await expect(page.locator('#teaser')).not.toHaveClass(/show/);
        expect(await page.evaluate(() => window.REPORT_ID)).toBeNull();
      }
    });
  });
}
