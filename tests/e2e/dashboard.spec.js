// Admin dashboard front end: stale answers, per-tab errors, timeout, apostrophes, phone layout.
// Every /api/admin/* call is stubbed with page.route, so no data is needed; the app only
// has to serve /admin?key=<STATS_KEY> (run the app with STATS_KEY set, default "testkey").
const { test, expect } = require('./fixtures');

const KEY = process.env.STATS_KEY || 'testkey';

// Reply shapes carry both the old and the new field names, so one stub serves either page.
function custReply(rows, extra) {
  return Object.assign({
    cat: 'customers', rows: rows, page: 0, has_next: false, note: '',
    customers: rows, testers: [], developers: [],
  }, extra || {});
}
function person(phone) {
  return { phone: phone, name: 'N ' + phone, reports: 1, spend_inr: 100, paid: 1 };
}

const DEFAULTS = {
  config: () => ({ config: { wallet_states: [], llm: { recent: [], live_today: 3, fallbacks: 0, avg_gen_s: 4, slowest_s: 9, credit_left: '$5', spent_month: '$1', pct: 40 } } }),
  overview: () => ({ totals: { paid_count: 0, test_count: 0, revenue_inr: 0 }, reports: [], undelivered: [], undelivered_total: 0, undelivered_has_next: false, revenue_7d: [] }),
  deliveries: () => ({ deliveries: [], counts: {}, next: null }),
  otp_logins: () => ({ logins: [] }),
  ops_health: () => ({ checks: [] }),
  payments_list: () => ({ rows: [], cards: {}, funnel: [], has_next: false }),
  payments: () => ({}),
  developers: () => ({ developers: [] }),
  customers: () => custReply([]),
  team: () => ({ phones: [], emails: [] }),
};

// handlers: { name: (route, url) => reply | undefined }; a reply is {status?, json}; undefined = default JSON
async function stub(page, handlers) {
  handlers = handlers || {};
  await page.route('**/api/admin/**', async (route) => {
    const u = new URL(route.request().url());
    const name = u.pathname.replace('/api/admin/', '');
    const h = handlers[name];
    const reply = h ? await h(route, u) : undefined;
    if (reply) return route.fulfill(reply);
    const d = DEFAULTS[name];
    return route.fulfill({ json: d ? d() : {} });
  });
}
async function openDash(page, tab) {
  await page.goto('/admin?key=' + encodeURIComponent(KEY));
  await page.locator('.tab[data-t="' + tab + '"]').click();
}

test('a slow old Customers reply does not overwrite a newer one', async ({ page }) => {
  await stub(page, {
    customers: async (route, u) => {
      const q = u.searchParams.get('q') || '';
      if (q === 'aaa') { await new Promise((r) => setTimeout(r, 2500)); return { json: custReply([person('1111111111')]) }; }
      if (q === 'bbb') return { json: custReply([person('2222222222')]) };
    },
  });
  await openDash(page, 'customers');
  const q = page.locator('#cust-q');
  const sawOld = page.waitForRequest((r) => /customers\?.*q=aaa/.test(r.url()));
  await q.fill('aaa');
  await sawOld;
  await q.fill('bbb');
  await expect(page.locator('#cust-customers')).toContainText('2222222222');
  await page.waitForTimeout(3200);   // let the slow old reply land
  await expect(page.locator('#cust-customers')).toContainText('2222222222');
  await expect(page.locator('#cust-customers')).not.toContainText('1111111111');
});

test('a 403 shows inside the Customers tab', async ({ page }) => {
  await stub(page, { customers: () => ({ status: 403, json: { detail: 'forbidden' } }) });
  await openDash(page, 'customers');
  await expect(page.locator('#p-customers')).toContainText(/key/i);
});

test('a hung request shows a timeout error', async ({ page }) => {
  await page.addInitScript(() => { window.__API_TIMEOUT_MS = 1000; });
  await stub(page, { customers: () => new Promise(() => {}) });   // never answers
  await openDash(page, 'customers');
  await expect(page.locator('#p-customers')).toContainText(/too long|timed out/i, { timeout: 6000 });
});

test('a team email with an apostrophe can be removed', async ({ page }) => {
  let removed = null;
  await stub(page, {
    team: async (route, u) => {
      if (route.request().method() === 'GET') return { json: { phones: [], emails: [{ value: "o'brien@x.com", label: 'x' }] } };
    },
    'team/remove': async (route) => { removed = route.request().postDataJSON().value; return { json: { ok: true } }; },
  });
  await page.goto('/admin?key=' + encodeURIComponent(KEY));
  await page.getByRole('button', { name: /Team exclusions/ }).click();
  await page.locator('#teamPass').fill('anything');
  await page.getByRole('button', { name: 'Unlock' }).click();
  await page.locator('#teamList button[title="Remove"]').click();
  await expect.poll(() => removed).toBe("o'brien@x.com");
});

test('the LLM tab fits a 390px phone', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await stub(page);
  await openDash(page, 'llm');
  await expect(page.locator('#llm-cards .card').first()).toBeVisible();
  const w = await page.evaluate(() => [document.documentElement.scrollWidth, 390]);
  expect(w[0]).toBeLessThanOrEqual(w[1]);
});

function delivery(rid, status) {
  return { rid: rid, status: status, created_at: '2026-12-01T10:00:00Z', pay_phone: '9000000001',
    deliver_phone: '9000000001', forward_message: 'hi', is_test: false };
}
function delReply(delivered, pending, rows) {
  return { deliveries: rows, counts: { total_real: delivered + pending, delivered: delivered, pending: pending }, next: null };
}
function ovReply(total, rows) {
  return { totals: { paid_count: 90, test_count: 0, revenue_inr: 0 }, reports: [], undelivered: rows,
    undelivered_total: total, undelivered_has_next: false, revenue_7d: [] };
}

test('marking a delivery re-reads the Delivery cards', async ({ page }) => {
  let gets = 0, posted = null;
  await stub(page, {
    deliveries: () => ({ json: ++gets === 1 ? delReply(5, 2, [delivery('r1', 'pending')]) : delReply(6, 1, [delivery('r1', 'delivered')]) }),
    delivery_status: (route) => { posted = route.request().postDataJSON(); return { json: { ok: true } }; },
  });
  await openDash(page, 'whatsapp');
  await expect(page.locator('#dl-cards')).toContainText('of 7 real');
  await page.locator('#dl-log button[data-status="delivered"]').click();
  await expect.poll(() => gets).toBe(2);
  expect(posted.status).toBe('delivered');
  await expect(page.locator('#dl-cards')).toContainText('of 7 real');
  await expect(page.locator('#dl-cards .card').first()).toContainText('6');
  await expect(page.locator('#dl-cards .card').nth(1)).toContainText('1');
});

test('marking a row on Overview re-reads the banner count', async ({ page }) => {
  let gets = 0;
  await stub(page, {
    overview: () => ({ json: ++gets === 1 ? ovReply(69, [delivery('r1', 'pending')]) : ovReply(68, []) }),
    delivery_status: () => ({ json: { ok: true } }),
  });
  await openDash(page, 'overview');
  await expect(page.locator('#ov-attn')).toContainText('69 paid reports NOT delivered');
  await page.locator('#ov-undelivered button[data-status="delivered"]').click();
  await expect(page.locator('#ov-attn')).toContainText('68 paid reports NOT delivered');
  expect(gets).toBe(2);
});

test('a Delivered click on the Delivery tab refreshes Overview when opened', async ({ page }) => {
  let ov = 0;
  await stub(page, {
    overview: () => ({ json: ++ov === 1 ? ovReply(69, []) : ovReply(68, []) }),
    deliveries: () => ({ json: delReply(5, 2, [delivery('r1', 'pending')]) }),
    delivery_status: () => ({ json: { ok: true } }),
  });
  await openDash(page, 'whatsapp');
  await page.locator('#dl-log button[data-status="delivered"]').click();
  await page.locator('.tab[data-t="overview"]').click();
  await expect(page.locator('#ov-attn')).toContainText('68 paid reports NOT delivered');
});

test('a failed status save says why', async ({ page }) => {
  await stub(page, {
    deliveries: () => ({ json: delReply(5, 2, [delivery('r1', 'pending')]) }),
    delivery_status: () => ({ status: 500, json: { detail: 'boom' } }),
  });
  await openDash(page, 'whatsapp');
  const dlg = page.waitForEvent('dialog');
  // Not awaited yet: an open alert can keep click() from resolving, so close the alert first (CI hung here for 30s).
  const click = page.locator('#dl-log button[data-status="delivered"]').click();
  const d = await dlg;
  await d.dismiss();
  await click;
  expect(d.message()).toMatch(/server had a problem/i);
});

test('a status save that hangs times out with a message', async ({ page }) => {
  await page.addInitScript(() => { window.__API_TIMEOUT_MS = 1000; });
  await stub(page, {
    deliveries: () => ({ json: delReply(5, 2, [delivery('r1', 'pending')]) }),
    delivery_status: () => new Promise(() => {}),
  });
  await openDash(page, 'whatsapp');
  const dlg = page.waitForEvent('dialog', { timeout: 6000 });
  // Not awaited yet: an open alert can keep click() from resolving, so close the alert first (CI hung here for 30s).
  const click = page.locator('#dl-log button[data-status="delivered"]').click();
  const d = await dlg;
  await d.dismiss();
  await click;
  expect(d.message()).toMatch(/too long/i);
});

test('the Customers search box does not promise name search it cannot do', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await stub(page);
  await openDash(page, 'customers');
  await expect(page.locator('#cust-q')).toHaveAttribute('placeholder', 'Phone, email, account name or id');
  await expect(page.locator('#p-customers')).toContainText('Name search covers account names only; a name that exists only inside a report cannot be found.');
  const w = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(w).toBeLessThanOrEqual(390);
});

test('a slow old Payments reply does not overwrite a newer one (shared guard only)', async ({ page }) => {
  const cards = (n) => ({ rows: [], cards: { real_count: n, total_count: n }, funnel: [], has_next: false });
  await stub(page, {
    payments_list: async (route, u) => {
      if (u.searchParams.get('who') === 'real') return { json: cards(222) };
      await new Promise((r) => setTimeout(r, 2500));
      return { json: cards(111) };
    },
  });
  const sawOld = page.waitForRequest((r) => /payments_list\?page=1/.test(r.url()) && !/who=/.test(r.url()));
  await openDash(page, 'payments');
  await sawOld;
  await page.locator('#pay-filter').selectOption('real');
  await expect(page.locator('#pay-cards')).toContainText('222');
  await page.waitForTimeout(3200);   // let the slow old reply land
  await expect(page.locator('#pay-cards')).toContainText('222');
  await expect(page.locator('#pay-cards')).not.toContainText('111');
});

test('a customer with a +44 number opens with the plus sign encoded', async ({ page }) => {
  let detailUrl = null;
  await stub(page, {
    customers: () => ({ json: custReply([person('+447700900123')]) }),
    customer: (route, u) => { detailUrl = route.request().url(); return { json: { history: [{ rid: 'rid-uk-1', product: 'milan', amount_inr: 499, paid: 1, status: 'delivered', created_at: '2026-12-01T10:00:00Z', payment_id: 'pay_x', deliver_phone: '+447700900123' }] } }; },
  });
  await openDash(page, 'customers');
  await page.locator('#cust-customers .cwho').first().click();
  await expect.poll(() => detailUrl).not.toBeNull();
  expect(detailUrl).toContain('phone=%2B447700900123');
  await expect(page.locator('#cmBody')).toContainText('rid-uk-1');
});

test('a refused customer lookup does not show the 10-digit text', async ({ page }) => {
  await stub(page, {
    customers: () => ({ json: custReply([person('+12025550143')]) }),
    customer: () => ({ status: 422, json: { detail: 'bad' } }),
  });
  await openDash(page, 'customers');
  await page.locator('#cust-customers .cwho').first().click();
  await expect(page.locator('#cmBody')).toContainText(/could not look up/i);
  await expect(page.locator('#cmBody')).not.toContainText('10-digit');
});
