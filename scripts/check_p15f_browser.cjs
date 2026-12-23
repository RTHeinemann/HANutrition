/* MCP creates proposals first; real human HA browser acts on identical IDs via the API
   (the pending-deletions section was removed from the panel; backend ops remain). */
const { chromium } = require('../.ha-p15-test/node_modules/playwright');
const fs = require('fs');
const assert = require('assert');

(async () => {
  const auth = JSON.parse(fs.readFileSync('.ha-p15-test/test-auth.json'));
  const proposals = JSON.parse(fs.readFileSync('.ha-p15-test/p15f-proposals.json'));
  const base = process.env.HN_TEST_URL;
  const browser = await chromium.launch({ executablePath: '/usr/bin/google-chrome', args: ['--no-sandbox'] });
  async function open(name) {
    const c = await browser.newContext({ locale: 'de-DE' });
    await c.addInitScript(({ token, base }) => localStorage.setItem('hassTokens', JSON.stringify({ hassUrl: base, access_token: token.access_token, refresh_token: token.refresh_token, token_type: 'Bearer', expires_in: 1800, expires: Date.now() + 1700000, clientId: base + '/' })), { token: auth[name], base });
    const page = await c.newPage();
    await page.goto(base + '/hanutrition');
    const p = page.locator('hanutrition-panel');
    await p.getByRole('heading', { name: 'Tagesübersicht' }).waitFor();
    return { page, p };
  }
  const { page, p } = await open('alice');
  const bob = await open('bob');
  async function control(operation) { return bob.p.evaluate((p, operation) => p._hass.callWS({ type: 'hn_test/control', operation }), operation); }
  await bob.p.evaluate(async p => { p.reviewEvents = []; p.reviewUnsubscribe = await p._hass.connection.subscribeEvents(event => p.reviewEvents.push(event)); });
  // Confirm via the human panel API: entry is deleted, audit trail matches.
  const confirmed = await p.evaluate((p, id) => p.api('diary/confirm_delete', { proposal_id: id }, true), proposals.confirm.proposal_id);
  assert.equal(confirmed.deleted, true);
  assert.equal(confirmed.proposal_id, proposals.confirm.proposal_id);
  const current = await p.evaluate((p, id) => p.api('diary/get_entry', { entry_id: id }), proposals.confirm.entry.entry_id);
  assert(current.deleted && current.revision_deleted);
  assert.equal(current.change_reason, 'delete_entry');
  assert.equal(current.proposal_id, proposals.confirm.proposal_id);
  // Reject the second proposal.
  const rejected = await p.evaluate((p, id) => p.api('diary/reject_delete', { proposal_id: id }, true), proposals.reject.proposal_id);
  assert.equal(rejected.status, 'rejected');
  // Expired proposal can no longer be confirmed.
  await control('clock_future');
  await assert.rejects(() => p.evaluate((p, id) => p.api('diary/confirm_delete', { proposal_id: id }, true), proposals.expire.proposal_id), /abgelaufen|confirmation_expired|Bestätigung abgelaufen/);
  await control('clock_restore');
  const events = await bob.p.evaluate(p => { p.reviewUnsubscribe(); return JSON.stringify(p.reviewEvents); });
  for (const proposal of Object.values(proposals)) {
    assert(!events.includes(proposal.proposal_id), 'private proposal in global HA event');
    assert(!events.includes(proposal.entry.entry_id), 'private entry in global HA event');
  }
  console.log('REAL_HA_P15F_NO_PRIVATE_GLOBAL_EVENTS_PASS');
  const audit = await control('proposal_audit');
  for (const [choice, operation] of [['confirm', 'diary:confirm_proposal'], ['reject', 'diary:reject_proposal']]) {
    const rows = audit.filter(x => x.object_id === proposals[choice].proposal_id);
    assert(rows.some(x => x.operation === 'diary:delete_template' && x.actor_id === auth.agent.actor));
    assert(rows.some(x => x.operation === operation && x.actor_id === auth.alice.actor));
  }
  fs.writeFileSync('docs/review/p15f-proposal-audit.json', JSON.stringify({ proposals: Object.fromEntries(Object.entries(proposals).map(([k, v]) => [k, v.proposal_id])), audit }, null, 2));
  // Actual UI editing preserves wall-clock time in HA zone, shifts day, and explicitly removes it.
  const entry = await p.evaluate(async p => {
    const [f, r] = await p.api('foods/create', { name: 'Zeitkorrektur', nutrients: {} }, true);
    const x = await p.api('diary/create_entry', { food_id: f, food_revision: r, quantity: 100, unit: 'g', meal_type: 'snack', local_date: '2026-03-29', occurred_at: '2026-03-29T01:30:00+01:00' }, true);
    return p.api('diary/get_entry', { entry_id: x.entry_id });
  });
  await p.evaluate((p, entry) => p.editEntry(entry), entry);
  assert.equal(await p.locator('[name=time]').inputValue(), '01:30:00');
  await p.locator('[name=local_date]').fill('2026-03-30');
  await p.getByRole('button', { name: 'Korrektur speichern' }).click();
  await p.getByText('Korrektur gespeichert.', { exact: true }).waitFor();
  let saved = await p.evaluate((p, id) => p.api('diary/get_entry', { entry_id: id }), entry.entry_id);
  assert.equal(saved.occurred_at, '2026-03-29T23:30:00.000Z');
  await p.evaluate((p, e) => p.editEntry(e), saved);
  await p.locator('[name=time]').fill('');
  await p.getByRole('button', { name: 'Korrektur speichern' }).click();
  await p.getByText('Korrektur gespeichert.', { exact: true }).waitFor();
  saved = await p.evaluate((p, id) => p.api('diary/get_entry', { entry_id: id }), entry.entry_id);
  assert.equal(saved.occurred_at, null);
  assert.equal(saved.time_precision, 'date_only');
  await browser.close();
  console.log('REAL_HA_P15F_SAME_MCP_PROPOSAL_CONFIRM_REJECT_EXPIRE_AUDIT_AND_TIME_UI_PASS');
})().catch(e => { console.error(e); process.exit(1); });
