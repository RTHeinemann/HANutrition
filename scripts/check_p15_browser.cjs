/* Run against disposable fixture only. Auth file stays outside version control. */
const { chromium } = require('../.ha-p15-test/node_modules/playwright');
const fs = require('fs');
const assert = require('assert');

(async () => {
  const auth = JSON.parse(fs.readFileSync('.ha-p15-test/test-auth.json'));
  const base = process.env.HN_TEST_URL;
  if (!base) throw Error('HN_TEST_URL required');
  const browser = await chromium.launch({ executablePath: '/usr/bin/google-chrome', headless: true, args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  const context = await browser.newContext({ locale: 'de-DE', timezoneId: 'Europe/Berlin', viewport: { width: 1440, height: 1000 } });
  await context.addInitScript(({ token, base }) => localStorage.setItem('hassTokens', JSON.stringify({ hassUrl: base, access_token: token.access_token, refresh_token: token.refresh_token, token_type: 'Bearer', expires_in: 1800, expires: Date.now() + 1700000, clientId: base + '/' })), { token: auth.alice, base });
  const page = await context.newPage();
  await page.goto(base + '/hanutrition');
  const pending = page.locator('dialog-http-pending-config');
  if (await pending.count()) { await pending.getByRole('button', { name: 'Confirm', exact: true }).click(); }
  const p = page.locator('hanutrition-panel');
  await p.getByRole('heading', { name: 'Tagesübersicht' }).waitFor();
  await p.locator('#date').fill('2026-12-19');
  await p.locator('#date').dispatchEvent('change');
  await p.getByRole('heading', { name: 'Tagesübersicht' }).waitFor();
  // Create a food through the catalog form.
  await p.locator('button[data-view="search"]').click();
  await p.getByRole('button', { name: 'Neu anlegen', exact: true }).click();
  const form = p.locator('form');
  for (const [name, value] of Object.entries({ name: 'Mein Proteinquark', brand: 'Synthetisch', category: 'Milchprodukte', barcode: '0012345678901', basis: '100', energy_kcal: '112', protein: '16', fat: '2', carbohydrate_available: '7.5', portion_label: 'Becher', portion_quantity: '250', aliases: 'Frühstücksquark' })) await form.locator(`[name="${name}"]`).fill(value);
  await page.screenshot({ path: 'docs/review/p15-desktop-food-form.png', fullPage: true });
  await p.getByRole('button', { name: 'Lebensmittel speichern', exact: true }).click();
  await p.getByText('Lebensmittel gespeichert.', { exact: true }).waitFor();
  // Book the 250 g portion (112 kcal/100 g -> 280 kcal) into the diary.
  await p.locator('#query').fill('Mein Proteinquark');
  await p.locator('[data-item]').first().waitFor();
  await p.locator('[data-item]').first().click();
  await p.locator('[name="portion"]').selectOption({ label: 'Becher (250 g)' });
  await p.locator('#preview').getByText(/280/).waitFor();
  await page.screenshot({ path: 'docs/review/p15-desktop-portion.png', fullPage: true });
  await p.getByRole('button', { name: 'Ins Tagebuch buchen', exact: true }).click();
  await p.getByText('Eintrag gespeichert.', { exact: true }).waitFor();
  const dayEntries = async () => p.evaluate(async (el) => el.api('diary/list', { start_date: '2026-12-19', end_date_exclusive: '2026-12-20', limit: 50 }));
  // Meals start collapsed; expand before touching entry rows.
  const expandMeal = async (key) => { const toggle = p.locator(`button[data-key="${key}"]`); if (await toggle.getAttribute('aria-expanded') !== 'true') await toggle.click(); };
  await expandMeal('breakfast');
  assert.strictEqual((await dayEntries()).entries.length, 1);
  assert.strictEqual(Math.round((await dayEntries()).entries[0].nutrients.energy_kcal.value), 280);
  await page.screenshot({ path: 'docs/review/p15-desktop-diary.png', fullPage: true });
  // Makros/Zusatzwerte toggle: extras show two columns and no energy ring.
  await p.locator('[data-diary-view="extra"]').click();
  assert.strictEqual(await p.locator('.extraCol').count(), 2);
  assert.strictEqual(await p.locator('.overview .chart').count(), 0);
  await p.locator('[data-diary-view="macros"]').click();
  assert.strictEqual(await p.locator('.overview .chart').count(), 1);
  // Goal bars: seed a range + a minimum goal, reload the diary, expect band + lines and a tap tip.
  await p.evaluate(async (el) => {
    await el.api('goals/set', { valid_from: '2026-12-19', values: { energy_kcal: { mode: 'range', minimum: 2000, maximum: 2400 }, protein: { mode: 'minimum', minimum: 140 } } }, true);
    await el.diary();
  });
  assert.strictEqual(await p.locator('.goalBand').count(), 1);
  assert.strictEqual(await p.locator('.goalLine').count(), 3);
  await p.locator('.nutrient[data-tip]').first().click();
  assert.strictEqual(await p.locator('.goalTip:not([hidden])').count(), 1);
  assert(await p.locator('.goalTip:not([hidden])').first().innerText().then(t => t.includes('2.000')));
  // Covered goal lines turn white so they stay visible on dark bars.
  await p.evaluate((el) => { el._diary.summary.metrics.protein.known_sum = 200; el.renderDiary(); });
  assert.strictEqual(await p.locator('.goalLine.light').count(), 1);
  await p.getByRole('button', { name: 'Mein Proteinquark bearbeiten', exact: true }).click();
  await p.locator('[name="quantity"]').fill('125');
  await p.getByRole('button', { name: 'Korrektur speichern', exact: true }).click();
  await p.getByText('Korrektur gespeichert.', { exact: true }).waitFor();
  assert.strictEqual(Math.round((await dayEntries()).entries[0].nutrients.energy_kcal.value), 140);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: 'docs/review/p15-mobile-diary.png', fullPage: true });
  assert(await p.evaluate(e => e.shadowRoot.querySelector('main').scrollWidth <= 390));
  // Delete is human-confirmed only.
  await expandMeal('breakfast');
  await p.getByRole('button', { name: 'Mein Proteinquark bearbeiten', exact: true }).click();
  await p.getByRole('button', { name: 'Entfernen', exact: true }).click();
  await p.locator('dialog').getByRole('button', { name: 'Verbindlich entfernen', exact: true }).waitFor();
  await page.screenshot({ path: 'docs/review/p15-mobile-confirm.png', fullPage: true });
  await p.locator('dialog').getByRole('button', { name: 'Verbindlich entfernen', exact: true }).click();
  await p.getByText('Eintrag entfernt.', { exact: true }).waitFor();
  assert.strictEqual((await dayEntries()).entries.length, 0);
  await p.locator('button[data-view="search"]').click();
  await page.screenshot({ path: 'docs/review/p15-mobile-search.png', fullPage: true });
  await browser.close();
  console.log('REAL_HA_P15_BROWSER_PASS: A=280 B=140 desktop=1440x1000 mobile=390x844 human-delete-confirmed');
})().catch(e => { console.error(e); process.exit(1); });
