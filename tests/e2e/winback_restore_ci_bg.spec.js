// Win-back link ?rid=<id> on Career Intelligence (v1, v2) and Business Growth (en, hi):
// unpaid rid restores the preview, Pay orders with NO phone and no browser dialog,
// paid rid -> /report/<id>, 404/bad rid -> page untouched. All /api calls are mocked.
const { test, expect } = require('./fixtures');

const RID = 'AbC123xyz_-9';
const CI_TEASER = { name: 'Asha Verma', dob: '1995-08-15', place: 'Pune', archetype: 'The Strategic Builder',
  chart: { lagna_en: 'Aries', planets: {} }, dimensions: {}, phase: 'Consolidation' };
const BG_TEASER = { window_label: 'Mar 2031 to 2034', fit_label: 'Retail Zen', type_label: 'Quiet compounder' };

const PAGES = [
  { path: '/en/career-intelligence', teaser: CI_TEASER, shown: '#sampleReport', text: ['.ps-cv-name', 'Asha Verma'], pay: '#unlockBtn' },
  { path: '/en/career-intelligence-v2', teaser: CI_TEASER, shown: '#sampleReport', text: ['#tv-cv-name', 'Asha Verma'], pay: '#unlockBtn' },
  { path: '/en/business-growth', teaser: BG_TEASER, shown: '#sampleReport', text: ['#tv-window', 'Mar 2031 to 2034'], pay: '#sampleReport .ps-cta' },
  { path: '/hi/business-growth', teaser: BG_TEASER, shown: '#sampleReport', text: ['#tv-window', 'Mar 2031 to 2034'], pay: '#sampleReport .ps-cta' },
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
  test.describe(p.path, () => {
    test('unpaid rid restores the preview and Pay orders with NO phone, no dialog', async ({ page }) => {
      const orders = [];
      const dialogs = [];
      await mockApi(page, { json: { paid: false, teaser: p.teaser, who: { name: 'Asha', dob: '1995-08-15' } } }, orders);
      page.on('dialog', (d) => { dialogs.push(d.message()); d.dismiss(); });
      await page.goto(p.path + '?rid=' + RID);
      await expect(page.locator(p.shown)).toHaveClass(/show/);
      await expect(page.locator(p.text[0])).toContainText(p.text[1]);
      expect(await page.evaluate(() => window.REPORT_ID)).toBe(RID);
      await page.locator(p.pay).first().click();
      await expect.poll(() => orders.length).toBe(1);
      expect(orders[0].report_id).toBe(RID);
      expect(orders[0].phone).toBeNull();
      expect(orders[0].email).toBeNull();
      await page.waitForTimeout(300);
      expect(dialogs.filter((m) => !/Payment setup issue|पेमेंट सेटअप/.test(m))).toEqual([]);
    });

    test('paid rid redirects to the report', async ({ page }) => {
      await mockApi(page, { json: { paid: true, report: {} } }, []);
      await page.route((u) => u.pathname === '/report/' + RID, (r) => r.fulfill({ body: 'report', contentType: 'text/html' }));
      await page.goto(p.path + '?rid=' + RID);
      await page.waitForURL('**/report/' + RID);
    });

    test('unknown rid (404) and bad rid leave the page unchanged', async ({ page }) => {
      await mockApi(page, { status: 404, json: { detail: 'report not found' } }, []);
      for (const q of ['?rid=' + RID, '?rid=short', '']) {
        await page.goto(p.path + q);
        await page.waitForTimeout(300);
        await expect(page.locator(p.shown)).not.toHaveClass(/show/);
        expect(await page.evaluate(() => window.REPORT_ID)).toBeNull();
      }
    });
  });
}
