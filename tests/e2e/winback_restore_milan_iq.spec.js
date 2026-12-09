// Win-back link ?rid=<id> on the Milan (en + hi) and IQ-test pages: restores the saved preview,
// Pay orders with phone null (server uses the saved number), no browser dialog. All /api calls mocked.
const { test, expect } = require('./fixtures');

const RID = 'AbC123xyz_-9';
const MILAN = { p1_name: 'Asha', p2_name: 'Ravi', match_pct: 72, verdict: 'Good', p1_nak: 'Rohini', p2_nak: 'Ashwini', p1_moon_en: 'Taurus', p2_moon_en: 'Aries' };
const IQ = { iq_score: 118, classification: 'High Average', percentile: 88, highlight_1: 'Verbal skills' };

const PAGES = [
  { name: 'milan en', path: '/en/compatibility', teaser: MILAN, shown: '#teaser', check: (p) => expect(p.locator('#tv-names')).toContainText('Asha') },
  { name: 'milan hi', path: '/hi/compatibility', teaser: MILAN, shown: '#teaser', check: (p) => expect(p.locator('#tv-names')).toContainText('Ravi') },
  { name: 'iq-test', path: '/en/iq-test', teaser: IQ, shown: '#teaserSection', check: (p) => expect(p.locator('#tv-score')).toHaveText('118', { timeout: 5000 }) },
];

async function mockApi(page, reportReply, orderCalls) {
  await page.route('**/api/report/**', (r) => r.fulfill(reportReply));
  await page.route('**/api/order', (r) => {
    orderCalls.push(r.request().postDataJSON());
    r.fulfill({ json: { error: 'stop_here' } });   // stop before Razorpay
  });
  await page.route('**/api/count', (r) => r.fulfill({ json: { count: 0 } }));
}

for (const pg of PAGES) {
  test.describe(pg.name, () => {
    test('unpaid rid restores the preview and Pay orders with NO phone, no dialog', async ({ page }) => {
      const orders = [];
      await mockApi(page, { json: { paid: false, teaser: pg.teaser, who: { name: 'Asha', dob: '1995-08-15' } } }, orders);
      page.on('dialog', (d) => { throw new Error('no browser dialog expected: ' + d.type()); });
      await page.goto(pg.path + '?rid=' + RID);
      await expect(page.locator(pg.shown)).toBeVisible();
      expect(await page.evaluate(() => window.REPORT_ID)).toBe(RID);
      await pg.check(page);
      await page.locator('#unlockBtn').click();
      await expect.poll(() => orders.length).toBe(1);
      expect(orders[0].report_id).toBe(RID);
      expect(orders[0].phone).toBeNull();
    });

    test('paid rid redirects to the report', async ({ page }) => {
      await mockApi(page, { json: { paid: true, report: {} } }, []);
      await page.route((u) => u.pathname === '/report/' + RID, (r) => r.fulfill({ body: 'report', contentType: 'text/html' }));
      await page.goto(pg.path + '?rid=' + RID);
      await page.waitForURL('**/report/' + RID);
    });

    test('unknown rid (404) and bad rid leave the page unchanged', async ({ page }) => {
      await mockApi(page, { status: 404, json: { detail: 'report not found' } }, []);
      for (const q of ['?rid=' + RID, '?rid=short', '']) {
        await page.goto(pg.path + q);
        await page.waitForTimeout(300);
        await expect(page.locator(pg.shown)).not.toBeVisible();
        expect(await page.evaluate(() => window.REPORT_ID)).toBeNull();
      }
    });
  });
}
