const {test, expect} = require('@playwright/test');
const {getJson, startServer} = require('./helpers/capital-server.cjs');
const fs = require('fs');
const os = require('os');
const path = require('path');

const root = path.resolve(__dirname, '../..');
const LABEL = 'simulated policy application — not executed distribution, not bank movement';

test('adopted order is shown beside fixture orders and the page does not POST', async ({page}) => {
  const started = await startServer();
  const posts = [];
  page.on('request', request => { if (request.method() === 'POST') posts.push(request.url()); });
  try {
    const {base, state: before} = started;
    await page.goto(`${base}/#policy`);
    await expect(page.locator('#policy-label')).toHaveText(LABEL);
    await expect(page.locator('#policy-outcome')).toContainText('DECIDED');
    const simulation = await getJson(base, '/api/policy/simulation');
    expect(simulation.status).toBe(200);
    expect(simulation.body.label).toBe(LABEL);
    expect(simulation.body.mode).toBe('SIMULATED_POLICY_APPLICATION');
    expect(simulation.body.funds_executed).toBe(false);
    expect(simulation.body.workspace_mutated).toBe(false);
    expect(simulation.body.comparison).toHaveLength(3);
    await expect(page.locator('#policy-head th[data-kind="DECIDED"]')).toHaveCount(1);
    await expect(page.locator('#policy-head th[data-kind="FIXTURE"]')).toHaveCount(2);
    const decided = simulation.body.comparison.find(row => row.kind === 'DECIDED');
    for (const line of decided.per_payee) {
      const cell = page.locator(`#policy-body td[data-kind="DECIDED"][data-payee="${line.payee}"]`);
      await expect(cell).toContainText(String(line.distributed));
      await expect(cell).toContainText(String(line.face));
      await expect(cell).toContainText(String(line.outstanding));
    }
    await expect(page.locator('#policy-unsupported')).toContainText('UNSUPPORTED_BY_PINNED_FSM');
    await expect(page.locator('#policy-unsupported')).toContainText('computed false');
    expect(posts).toEqual([]);
    const after = await getJson(base, '/api/state');
    expect(after.body.state_digest).toBe(before.state_digest);
    expect(after.body.operation_count).toBe(before.operation_count);
    await page.setViewportSize({width: 375, height: 667});
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
  } finally {
    await started.stop();
  }
});

test('undecided allocation stays comparison-only', async ({page}) => {
  const note = path.join(os.tmpdir(), `kix-capital-policy-note-${process.pid}.md`);
  const source = fs.readFileSync(path.join(root, 'docs/decisions/CAPITAL_SETTLEMENT_POLICY.md'), 'utf8');
  const flipped = source.replace('"status": "ADOPTED"', '"status": "UNDETERMINED"');
  fs.writeFileSync(note, flipped);
  const started = await startServer({args: ['--policy-note', note]});
  const posts = [];
  page.on('request', request => { if (request.method() === 'POST') posts.push(request.url()); });
  try {
    const {base} = started;
    await page.goto(`${base}/#policy`);
    await expect(page.locator('#policy-label')).toHaveText(LABEL);
    await expect(page.locator('#policy-outcome')).toContainText('POLICY_UNDECIDED');
    await expect(page.locator('#policy-head th[data-kind="DECIDED"]')).toHaveCount(0);
    await expect(page.locator('#policy-head th[data-kind="FIXTURE"]')).toHaveCount(2);
    const simulation = await getJson(base, '/api/policy/simulation');
    expect(simulation.body.outcome).toBe('POLICY_UNDECIDED');
    expect(simulation.body.decided).toBeNull();
    expect(simulation.body.comparison.every(row => row.kind === 'FIXTURE')).toBe(true);
    expect(posts).toEqual([]);
  } finally {
    await started.stop();
    fs.rmSync(note, {force: true});
  }
});
