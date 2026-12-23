/* Real browser regressions for lossless food forms and partial-step retries. */
const { chromium } = require('../.ha-p15-test/node_modules/playwright');
const fs = require('fs');
const assert = require('assert');

(async () => {
  const auth = JSON.parse(fs.readFileSync('.ha-p15-test/test-auth.json'));
  const base = process.env.HN_TEST_URL;
  const browser = await chromium.launch({ executablePath: '/usr/bin/google-chrome', args: ['--no-sandbox'] });
  const context = await browser.newContext({ locale: 'de-DE' });
  await context.addInitScript(({ token, base }) => localStorage.setItem('hassTokens', JSON.stringify({ hassUrl: base, access_token: token.access_token, refresh_token: token.refresh_token, token_type: 'Bearer', expires_in: 1800, expires: Date.now() + 1700000, clientId: base + '/' })), { token: auth.alice, base });
  const page = await context.newPage();
  await page.goto(base + '/hanutrition');
  const p = page.locator('hanutrition-panel');
  await p.getByRole('heading', { name: 'Tagesübersicht' }).waitFor();
  const id = await p.evaluate(async p => {
    const [f] = await p.api('foods/create', { name: 'Mehrere Portionen', nutrients: { protein: { value: 16, status: 'estimated', unit: 'g', definition: 'protein', method: 'synthetic calculation' } }, portions: [{ label: 'Becher', quantity: 250, unit: 'g', conversion_source: 'synthetic label' }, { label: 'Halb', quantity: 125, unit: 'g', conversion_source: 'synthetic label' }] }, true);
    await p.api('foods/preferences', { food_id: f, portions: [{ label: 'Löffel', quantity: 30, unit: 'g', conversion_source: 'synthetic preference' }] }, true);
    return f;
  });
  // Live search, then edit through the catalog row.
  await p.locator('button[data-view="search"]').click();
  await p.locator('#query').fill('Mehrere Portionen');
  await p.getByRole('button', { name: 'Mehrere Portionen bearbeiten', exact: true }).waitFor();
  await p.getByRole('button', { name: 'Mehrere Portionen bearbeiten', exact: true }).click();
  await p.locator('[name="name"]').fill('Portionen erhalten');
  await p.locator('[name="personal_label"]').fill('Privat');
  await p.locator('[name="personal_quantity"]').fill('100');
  await p.getByRole('button', { name: 'Lebensmittel speichern', exact: true }).click();
  await p.getByText('Lebensmittel gespeichert.', { exact: true }).waitFor();
  const food = await p.evaluate((p, id) => p.api('foods/get', { food_id: id }), id);
  assert.deepStrictEqual(food.portions.map(x => [x.label, x.quantity]).sort(), [['Becher', 250], ['Halb', 125]]);
  assert.strictEqual(food.nutrients.protein.status, 'estimated');
  assert.strictEqual(food.nutrients.protein.method, 'synthetic calculation');
  assert(food.portions.every(x => x.conversion_source === 'synthetic label'));
  assert.deepStrictEqual(food.personal.portions.filter(x => x.selectable).map(x => x.label).sort(), ['Löffel', 'Privat']);
  // Invalid quantity is rejected, then corrected without duplicating the food.
  await p.locator('button[data-view="search"]').click();
  await p.getByRole('button', { name: 'Neu anlegen', exact: true }).click();
  const name = 'Formular-Retry ' + Date.now();
  await p.locator('[name="name"]').fill(name);
  await p.locator('[name="personal_label"]').fill('Ungültig bis Korrektur');
  await p.locator('[name="personal_quantity"]').fill('1000001');
  await p.getByRole('button', { name: 'Lebensmittel speichern', exact: true }).click();
  await p.getByText('Eingaben prüfen', { exact: true }).waitFor();
  await p.locator('[name="personal_quantity"]').fill('50');
  await p.getByRole('button', { name: 'Lebensmittel speichern', exact: true }).click();
  await p.getByText('Lebensmittel gespeichert.', { exact: true }).waitFor();
  const result = await p.evaluate((p, name) => p.api('foods/search', { query: name }), name);
  assert.strictEqual(result.count, 1);
  await browser.close();
  console.log('REAL_HA_P15_BROWSER_REGRESSIONS_PASS: multiple-product-and-personal-portions partial-form-retry-no-duplicate');
})().catch(e => { console.error(e); process.exit(1); });
