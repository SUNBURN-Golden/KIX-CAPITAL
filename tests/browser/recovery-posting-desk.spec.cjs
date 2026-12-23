const {test, expect} = require('@playwright/test');
const {spawn} = require('child_process');
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');

const root = path.resolve(__dirname, '../..');
const storageKey = 'kix-capital-pending-v1';
const port = 8951;
const base = `http://127.0.0.1:${port}`;

function getState() {
  return new Promise((resolve, reject) => {
    const req = http.get(`${base}/api/state`, {timeout: 500}, response => {
      let body = '';
      response.on('data', chunk => body += chunk);
      response.on('end', () => {try {resolve(JSON.parse(body));} catch (error) {reject(error);}});
    });
    req.on('error', reject);
    req.on('timeout', () => req.destroy(Error('timeout')));
  });
}

async function withServer(scenario, run) {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'kix-recovery-desk-'));
  const log = fs.openSync(path.join(directory, 'server.log'), 'a');
  const child = spawn('python3', ['tests/browser/support/recovery_server.py', '--port', String(port), '--scenario', scenario], {cwd: root, stdio: ['ignore', log, log]});
  fs.closeSync(log);
  try {
    await expect.poll(async () => {
      if (child.exitCode !== null) throw Error(fs.readFileSync(path.join(directory, 'server.log'), 'utf8'));
      try {return !!(await getState()).instance_id;} catch {return false;}
    }, {timeout: 8000}).toBe(true);
    await run();
  } finally {
    if (child.exitCode === null && child.signalCode === null) {
      const exited = new Promise(resolve => child.once('exit', resolve));
      child.kill('SIGTERM');
      await exited;
    }
    fs.rmSync(directory, {recursive: true, force: true});
  }
}

const overlay = async request => (await (await request.get(`${base}/api/overlay`)).json());
const manifest = async request => (await (await request.get(`${base}/api/export/manifest`)).json());
const pending = page => page.evaluate(key => localStorage.getItem(key), storageKey);
const recoveryRow = view => view.recovery.advances.find(row => row.advance_id === 'sim-recovery');
const sourceQuote = (view, claim='sim-committed') => recoveryRow(view).quotes.find(q => q.source_ref.claim_id === claim);
function watch(page) {
  const seen = {posts: [], gets: [], errors: []};
  page.on('request', request => {
    const url = new URL(request.url());
    if (request.method() === 'POST' && url.pathname !== '/api/session') seen.posts.push(request.postDataJSON());
    if (request.method() === 'GET') seen.gets.push(url.pathname + url.search);
  });
  page.on('pageerror', error => seen.errors.push(String(error)));
  return seen;
}
async function open(page) {
  await page.goto(`${base}/?case=sim-recovery#desk`);
  await expect(page.locator('#desk-recovery')).toBeVisible();
  await expect(page.locator('#desk-refresh')).toBeEnabled();
}
async function role(page, name) {
  await page.locator('#role').selectOption(name);
  await expect(page.locator('#role-status')).toContainText(name);
  await expect(page.locator('#role')).toBeEnabled();
}
async function fillRecovery(page, view, amount='1000', claim='sim-committed') {
  await page.locator('#desk-recovery-source').selectOption(sourceQuote(view, claim).quote_ref);
  await page.locator('#desk-recovery-amount').fill(amount);
}
async function submit(page, op) {
  const response = page.waitForResponse(r => r.url().endsWith('/api/overlay/commands') && r.request().method() === 'POST');
  await page.locator(op === 'post_recovery' ? '#desk-recovery-post' : '#desk-recovery-writeoff').click();
  const result = await response;
  const body = await result.json();
  await expect(page.locator('#desk-refresh')).toBeEnabled();
  return {status: result.status(), body};
}
async function raw(request, body) {
  const state = await getState();
  return request.post(`${base}/api/overlay/commands`, {headers: {'X-Capital-Token': state.local_token}, data: {instance_id: state.instance_id, ...body}});
}
async function compareFacts(page, view) {
  const row = recoveryRow(view);
  for (const key of ['default_day_status', 'default_sim_day', 'writeoff_sim_day', 'writeoff_eligible', 'principal_krw', 'interest_krw', 'default_interest_krw', 'claim_krw', 'outstanding_loss_krw', 'residual_claim_krw']) {
    await expect(page.locator(`#desk-recovery-facts [data-field="${key}"]`)).toHaveText(row[key] === null ? '— (unavailable)' : String(row[key]));
  }
  await expect(page.locator('#desk-recovery-quotes tr')).toHaveCount(row.quotes.length);
  for (const q of row.quotes) {
    const cells = await page.locator('#desk-recovery-quotes tr').filter({hasText: q.quote_ref}).locator('td').allTextContents();
    expect(cells).toEqual([JSON.stringify(q.source_ref), q.quote_ref, String(q.available_krw), String(q.amount_krw), q.waterfall_step]);
  }
}

for (const width of [1280, 375]) test(`recovery, explicit write-off, then late recovery use server values at ${width}px`, async ({page, request}) => {
  await withServer('normal', async () => {
    const seen = watch(page);
    await page.setViewportSize({width, height: 900});
    await open(page);
    const original = await manifest(request);
    let view = await overlay(request);
    await expect(page.locator('#desk-cash-status')).toContainText('IMMUTABLE_FIXTURES_REQUIRED');
    await compareFacts(page, view);
    await expect(page.locator('#desk-recovery-status')).toContainText('reserve_binding=NOT_BOUND');
    await expect(page.locator('#desk-recovery-source')).toHaveValue('');
    await expect(page.locator('#desk-recovery-approval-a')).not.toBeChecked();
    await fillRecovery(page, view);
    // Keyboard order remains ordinary DOM order, including explicit simulation controls.
    await page.locator('#desk-recovery-source').focus();
    for (const id of ['desk-recovery-amount', 'desk-recovery-approval-a', 'desk-recovery-approval-b', 'desk-recovery-decline', 'desk-recovery-post', 'desk-recovery-writeoff']) {
      await page.keyboard.press('Tab');
      await expect(page.locator(`#${id}`)).toBeFocused();
    }
    await page.locator('#desk-recovery-approval-a').check();
    const first = await submit(page, 'post_recovery');
    expect(first.status).toBe(200);
    expect(seen.posts[0]).toEqual({instance_id: view.instance_id, operation_id: first.body.operation_id, op: 'post_recovery', advance_ref: 'sim-recovery', at_sim_day: view.sim_day, amount_krw: 1000, source_ref: sourceQuote(view).source_ref, quote_ref: sourceQuote(view).quote_ref, approvals: [{approver_label: 'sim-approver-a'}]});
    view = await overlay(request);
    await compareFacts(page, view);
    expect(view.recovery.entries[0].allocation).toEqual(first.body.entry.allocation);
    await expect(page.locator('#desk-recovery-entries')).toContainText(JSON.stringify(first.body.entry.allocation, null, 2).split('\n')[1].trim());
    await expect(page.locator('#desk-recovery-amount')).toHaveValue('');
    await expect(page.locator('#desk-recovery-approval-a')).not.toBeChecked();
    // Move the disposable book to its write-off date using the existing clock command.
    await expect(page.locator('#desk-advance')).toBeDisabled();
    const tick = await raw(request, {op: 'advance_day', operation_id: 'setup-writeoff-day', from_sim_day: view.sim_day, to_sim_day: 100, reason: 'SIMULATED test setup'});
    expect(tick.ok()).toBe(true);
    view = await overlay(request);
    expect(recoveryRow(view).writeoff_eligible).toBe(true);
    await page.locator('#desk-refresh').click();
    await expect(page.locator('#desk-refresh')).toBeEnabled();
    await compareFacts(page, view);
    await page.locator('#desk-recovery-decline').fill('SIMULATED_DECLINED');
    const wo = await submit(page, 'post_writeoff');
    expect(wo.status).toBe(200);
    expect(seen.posts[1]).toEqual({instance_id: view.instance_id, operation_id: wo.body.operation_id, op: 'post_writeoff', advance_ref: 'sim-recovery', at_sim_day: 100, approvals: [], setoff_declined_reason: 'SIMULATED_DECLINED'});
    await expect(page.locator('#desk-recovery-facts')).toContainText('recorded WRITEOFFtrue');
    await expect(page.locator('#desk-recovery-entries')).toContainText('"waterfall_trace"');
    await expect(page.locator('#desk-recovery-entries')).toContainText('UNBUILT_V1');
    view = await overlay(request);
    await compareFacts(page, view);
    await fillRecovery(page, view, '100');
    const late = await submit(page, 'post_recovery');
    expect(late.status).toBe(200);
    expect(late.body.entry.phase).toBe('POST_WRITEOFF');
    view = await overlay(request);
    await compareFacts(page, view);
    expect(recoveryRow(view).residual_claim_krw).toBe(late.body.entry.residual_claim_krw);
    const final = await manifest(request);
    expect(final.sections.journal).toEqual(original.sections.journal);
    expect((await getState()).state_digest).toBe(view.observed_state_digest);
    expect((await getState()).cases[0].phase).toBe('DEFAULTED');
    await expect(page.locator('#desk-recovery-controls')).toBeVisible();
    expect(await pending(page)).toBeNull();
    const dimensions = await page.evaluate(() => ({scroll: document.documentElement.scrollWidth, width: innerWidth}));
    expect(dimensions.scroll).toBeLessThanOrEqual(dimensions.width);
    fs.mkdirSync(path.join(root, 'test-results/recovery-posting-desk'), {recursive: true});
    await page.screenshot({path: path.join(root, `test-results/recovery-posting-desk/lifecycle-${width}.png`), fullPage: true});
    expect(seen.errors).toEqual([]);
    expect(seen.posts.map(body => body.op)).toEqual(['post_recovery', 'post_writeoff', 'post_recovery']);
  });
});

for (const [scenario, op, error, decline] of [
  ['normal', 'post_writeoff', 'WRITEOFF_NOT_ELIGIBLE', ''],
  ['eligible', 'post_writeoff', 'WRITEOFF_SETOFF_AVAILABLE', ''],
  ['high', 'post_writeoff', 'TWO_PERSON_REQUIRED', 'SIMULATED_DECLINED'],
  ['high', 'post_recovery', 'TWO_PERSON_REQUIRED', ''],
  ['policy-race', 'post_writeoff', 'NOT_BOUND', 'SIMULATED_DECLINED'],
  ['normal', 'post_recovery', 'RECOVERY_WATERFALL_ORDER', ''],
]) test(`server refusal ${error} for ${op} is shown once without resubmission`, async ({page, request}) => {
  await withServer(scenario, async () => {
    const seen = watch(page);
    await open(page);
    const before = await overlay(request);
    if (op === 'post_recovery') await fillRecovery(page, before, scenario === 'high' ? '50000001' : '1', scenario === 'high' ? 'demo-alpha-arena' : 'sim-pending');
    if (decline) await page.locator('#desk-recovery-decline').fill(decline);
    const result = await submit(page, op);
    expect(result.status).toBeGreaterThanOrEqual(400);
    expect(result.body.error).toBe(error);
    await expect(page.locator('#notice')).toContainText(error);
    expect((await overlay(request)).recovery.entries).toEqual(before.recovery.entries);
    expect(await pending(page)).toBeNull();
    await page.reload();
    await expect(page.locator('#desk-refresh')).toBeEnabled();
    expect(seen.posts).toHaveLength(1);
    expect(seen.posts[0].approvals).toEqual([]);
    expect(seen.errors).toEqual([]);
  });
});

test('two selected synthetic labels satisfy the existing server threshold, without implying identity', async ({page, request}) => {
  await withServer('high', async () => {
    const seen = watch(page);
    await open(page);
    await expect(page.locator('#desk-recovery-approvals legend')).toContainText('not authenticated second-person approval');
    await fillRecovery(page, await overlay(request), '50000001', 'demo-alpha-arena');
    await page.locator('#desk-recovery-approval-b').check();
    await page.locator('#desk-recovery-approval-a').check();
    expect((await submit(page, 'post_recovery')).status).toBe(200);
    expect(seen.posts[0].approvals).toEqual([{approver_label: 'sim-approver-a'}, {approver_label: 'sim-approver-b'}]);
    expect(await pending(page)).toBeNull();
  });
});

test('stale quote refusal retains original source and quote and never retries', async ({page, request}) => {
  await withServer('normal', async () => {
    const seen = watch(page);
    await open(page);
    const old = await overlay(request), q = sourceQuote(old);
    await fillRecovery(page, old, '100');
    const other = await raw(request, {operation_id: 'other-tab-recovery', op: 'post_recovery', advance_ref: 'sim-recovery', at_sim_day: old.sim_day, amount_krw: 1, source_ref: q.source_ref, quote_ref: q.quote_ref, approvals: []});
    expect(other.ok()).toBe(true);
    const result = await submit(page, 'post_recovery');
    expect(result.body.error).toBe('RECOVERY_QUOTE_STALE');
    await expect(page.locator('#notice')).toContainText('RECOVERY_QUOTE_STALE');
    expect(seen.posts).toHaveLength(1);
    expect(seen.posts[0].quote_ref).toBe(q.quote_ref);
    expect(seen.posts[0].source_ref).toEqual(q.source_ref);
    expect((await overlay(request)).recovery.entries).toHaveLength(1);
    await expect(page.locator('#desk-recovery-source')).toHaveValue('');
    await expect(page.locator('#desk-recovery-amount')).toHaveValue('');
  });
});

for (const op of ['post_recovery', 'post_writeoff']) for (const delivered of [false, true]) test(`${op} lost response delivered=${delivered} keeps original identity across reload and resolves only via lookup`, async ({page, request}) => {
  await withServer('eligible', async () => {
    const seen = watch(page);
    await open(page);
    const view = await overlay(request);
    if (op === 'post_recovery') await fillRecovery(page, view);
    else await page.locator('#desk-recovery-decline').fill('SIMULATED_DECLINED');
    await page.locator('#desk-recovery-approval-b').check();
    await page.route('**/api/overlay/commands', async route => {
      if (delivered) expect((await route.fetch()).ok()).toBe(true);
      await route.abort();
    });
    await page.locator(op === 'post_recovery' ? '#desk-recovery-post' : '#desk-recovery-writeoff').click();
    await expect(page.locator('#notice')).toContainText('UNKNOWN');
    await expect(page.locator('#desk-refresh')).toBeEnabled();
    const saved = await pending(page), original = JSON.parse(saved);
    expect(original).toEqual(seen.posts[0]);
    await page.reload();
    await expect(page.locator('#recover')).toBeEnabled();
    expect(await pending(page)).toBe(saved);
    for (const id of ['desk-recovery-post', 'desk-recovery-writeoff', 'desk-recovery-source', 'desk-recovery-amount', 'desk-recovery-approval-a', 'desk-recovery-decline', 'desk-advance']) await expect(page.locator(`#${id}`)).toBeDisabled();
    await page.locator('#desk-refresh').click();
    await expect(page.locator('#desk-refresh')).toBeEnabled();
    expect(await pending(page)).toBe(saved);
    await page.locator('#recover').click();
    await expect(page.locator('#desk-refresh')).toBeEnabled();
    if (delivered) {
      await expect(page.locator('#recovery')).toBeHidden();
      expect(await pending(page)).toBeNull();
      expect((await overlay(request)).recovery.entries).toHaveLength(1);
    } else {
      await expect(page.locator('#notice')).toContainText('UNKNOWN');
      expect(await pending(page)).toBe(saved);
      await expect(page.locator('#desk-recovery-post')).toBeDisabled();
      expect((await overlay(request)).recovery.entries).toHaveLength(0);
    }
    expect(seen.posts).toHaveLength(1);
    expect(seen.gets).toContain(`/api/overlay?operation_id=${original.operation_id}`);
    expect(seen.gets.some(url => url.startsWith('/api/operations/'))).toBe(false);
    expect(seen.errors).toEqual([]);
  });
});

for (const [outcome, scenario, message] of [
  ['refused', 'high', '요청 거절: TWO_PERSON_REQUIRED'],
  ['accepted', 'normal', 'post_recovery · SIMULATED 기록 반영'],
  ['unknown', 'normal', '요청 결과 UNKNOWN'],
]) test(`recovery POST result (${outcome}) stays visible when the state refresh fails`, async ({page, request}) => {
  await withServer(scenario, async () => {
    const seen = watch(page);
    await open(page);
    const view = await overlay(request);
    if (outcome === 'refused') await fillRecovery(page, view, '50000001', 'demo-alpha-arena');
    else await fillRecovery(page, view);
    if (outcome === 'unknown') await page.route('**/api/overlay/commands', route => route.abort());
    await page.route('**/api/state', route => route.fulfill({status: 503, json: {error: 'STATE_UNAVAILABLE'}}), {times: 1});
    const refresh = page.waitForResponse(response => response.url() === `${base}/api/state`);
    await page.locator('#desk-recovery-post').click();
    expect((await refresh).status()).toBe(503);
    const notice = page.locator('#notice');
    await expect(notice).toContainText('현재 상태를 조회하지 못했습니다.');
    await expect(notice).toContainText(message);
    expect(seen.posts).toHaveLength(1);
    if (outcome === 'unknown') {
      expect(JSON.parse(await pending(page))).toEqual(seen.posts[0]);
      await expect(page.locator('#recover')).toBeEnabled();
      await expect(page.locator('#desk-recovery-writeoff')).toBeDisabled();
    } else {
      expect(await pending(page)).toBeNull();
      await expect(page.locator('#recovery')).toBeHidden();
    }
    expect((await overlay(request)).recovery.entries.map(entry => entry.entry_id)).toEqual(outcome === 'accepted' ? [seen.posts[0].operation_id] : []);
    expect(seen.errors).toEqual([]);
  });
});

test('a confirmed recovery receipt lookup stays visible when the follow-up state request fails', async ({page, request}) => {
  await withServer('normal', async () => {
    const seen = watch(page);
    await open(page);
    await fillRecovery(page, await overlay(request));
    await page.locator('#desk-recovery-approval-a').check();
    await page.route('**/api/overlay/commands', async route => {
      expect((await route.fetch()).ok()).toBe(true);
      await route.abort();
    });
    await page.locator('#desk-recovery-post').click();
    await expect(page.locator('#notice')).toContainText('UNKNOWN');
    await expect(page.locator('#recover')).toBeEnabled();
    const original = JSON.parse(await pending(page));

    await page.route('**/api/state', route => route.fulfill({status: 503, json: {error: 'STATE_UNAVAILABLE'}}), {times: 1});
    const lookup = page.waitForResponse(response => response.url() === `${base}/api/overlay?operation_id=${original.operation_id}`);
    const refresh = page.waitForResponse(response => response.url() === `${base}/api/state`);
    await page.locator('#recover').click();
    expect((await (await lookup).json()).operation.operation_id).toBe(original.operation_id);
    expect((await refresh).status()).toBe(503);
    await expect(page.locator('#notice')).toHaveText('SIMULATED · 원 오버레이 요청이 서버에 반영되어 있습니다. 현재 상태를 조회하지 못했습니다.');
    await expect(page.locator('#recovery')).toBeHidden();
    await expect(page.locator('#desk-recovery-post')).toBeEnabled();
    expect(await pending(page)).toBeNull();
    expect(seen.posts).toEqual([original]);
    expect((await overlay(request)).recovery.entries.map(entry => entry.entry_id)).toEqual([original.operation_id]);
    expect(seen.errors).toEqual([]);
  });
});

test('auditor reads recovery data; observer initial, switch and pending reload send no protected requests', async ({page, request}) => {
  await withServer('eligible', async () => {
    const seen = watch(page);
    await open(page);
    const view = await overlay(request), q = sourceQuote(view);
    const saved = JSON.stringify({instance_id: view.instance_id, operation_id: 'observer-pending', op: 'post_recovery', advance_ref: 'sim-recovery', at_sim_day: view.sim_day, amount_krw: 1, source_ref: q.source_ref, quote_ref: q.quote_ref, approvals: []});
    await role(page, 'auditor');
    await compareFacts(page, view);
    await expect(page.locator('#desk-recovery-controls')).toBeHidden();
    await expect(page.locator('#desk-audit')).toBeVisible();
    await page.evaluate(({key, saved}) => {
      localStorage.setItem(key, saved);
      window.dispatchEvent(new StorageEvent('storage', {key}));
    }, {key: storageKey, saved});
    seen.gets.length = 0;
    await role(page, 'observer');
    await expect(page.locator('#desk-forbidden')).toBeVisible();
    await expect(page.locator('#recover')).toBeDisabled();
    await page.locator('#recover').dispatchEvent('click');
    await expect(page.locator('#role')).toBeEnabled();
    await page.reload();
    await expect(page.locator('#role-status')).toContainText('observer');
    await expect(page.locator('#role')).toBeEnabled();
    await expect(page.locator('#recover')).toBeDisabled();
    expect(await pending(page)).toBe(saved);
    // Observer holds state:read and health:read: the diagnostics panel may read
    // /api/health, but no metrics, projection, overlay or export routes.
    const protectedGets = seen.gets.filter(url => url.startsWith('/api/') && !url.startsWith('/api/state') && !url.startsWith('/api/health') && !url.startsWith('/api/readiness') && !url.startsWith('/api/scenarios'));
    expect(protectedGets).toEqual([]);
    expect(seen.posts).toEqual([]);
    expect(seen.errors).toEqual([]);
  });
});

test('observer resolves a pending legacy F04 command through receipt:read', async ({page}) => {
  await withServer('normal', async () => {
    const seen = watch(page);
    await page.goto(base);
    const offer = page.getByRole('button', {name: '모의 제안 생성'});
    await expect(page.locator('#notice')).toContainText('합성 데이터');
    await page.locator('#fixture').selectOption('sim-pending');
    await page.route('**/api/commands', async route => {
      expect((await (await route.fetch()).json()).outcome).toBe('ACCEPTED');
      await route.abort();
    });
    await offer.click();
    await expect(page.locator('#notice')).toContainText('UNKNOWN');
    await expect(page.locator('#recover')).toBeEnabled();
    const original = JSON.parse(await pending(page));

    await role(page, 'observer');
    await expect(page.locator('#recover')).toBeEnabled();
    await expect(offer).toBeDisabled();
    const receiptPath = `/api/operations/${encodeURIComponent(original.operation_id)}?instance_id=${encodeURIComponent(original.instance_id)}`;
    const lookup = page.waitForResponse(response => response.url() === `${base}${receiptPath}`);
    await page.locator('#recover').click();
    const receipt = await (await lookup).json();
    expect(receipt).toMatchObject({operation_id: original.operation_id, instance_id: original.instance_id, outcome: 'ACCEPTED'});
    await expect(page.locator('#notice')).toContainText('모의 기록을 반영했습니다.');
    await expect(page.locator('#recovery')).toBeHidden();
    await expect(offer).toBeDisabled();
    expect(await pending(page)).toBeNull();
    expect(seen.gets.filter(url => url.startsWith('/api/operations/') || url.startsWith('/api/overlay?operation_id='))).toEqual([receiptPath]);
    expect(seen.posts).toEqual([original]);
    expect(seen.errors).toEqual([]);
  });
});

for (const scenario of ['unavailable', 'unanchored', 'no-sources']) test(`${scenario} clears stale controls and preserves unavailable values`, async ({page}) => {
  await withServer(scenario, async () => {
    const seen = watch(page);
    await open(page);
    if (scenario === 'no-sources') {
      await expect(page.locator('#desk-recovery-empty')).toContainText('견적 없음');
      await expect(page.locator('#desk-recovery-post')).toBeDisabled();
      await expect(page.locator('#desk-recovery-writeoff')).toBeEnabled();
    } else {
      await expect(page.locator('#desk-recovery-controls')).toBeHidden();
      await expect(page.locator('#desk-recovery-status')).toContainText(scenario === 'unavailable' ? 'NOT_BOUND' : 'DEFAULT_DAY_UNKNOWN');
      await expect(page.locator('#desk-recovery-source option')).toHaveCount(0);
    }
    expect(seen.posts).toEqual([]);
    expect(seen.errors).toEqual([]);
  });
});

test('missing, malformed and incompatible recovery snapshots clear drafted source, amount and labels', async ({page}) => {
  await withServer('normal', async () => {
    await open(page);
    for (const change of ['missing', 'malformed', 'incompatible', 'malformed-entry', 'unanchored-with-quotes']) {
      await page.unroute('**/api/overlay');
      await page.locator('#desk-refresh').click();
      await expect(page.locator('#desk-refresh')).toBeEnabled();
      await page.locator('#desk-recovery-source').selectOption({index: 1});
      await page.locator('#desk-recovery-amount').fill('123');
      await page.locator('#desk-recovery-approval-a').check();
      await page.route('**/api/overlay', async route => {
        const response = await route.fetch(), body = await response.json();
        if (change === 'missing') delete body.recovery;
        if (change === 'malformed') body.recovery.advances[0].claim_krw = null;
        if (change === 'incompatible') body.recovery.advances[0].quotes[0].state_digest = 'old-cut';
        if (change === 'malformed-entry') body.recovery.entries = [null];
        if (change === 'unanchored-with-quotes') Object.assign(recoveryRow(body), {default_day_status: 'DEFAULT_DAY_UNKNOWN', quotes: [null]});
        await route.fulfill({response, json: body});
      });
      await page.locator('#desk-refresh').click();
      await expect(page.locator('#desk-refresh')).toBeEnabled();
      await expect(page.locator('#desk-recovery-status')).toContainText('unavailable or incompatible');
      await expect(page.locator('#desk-recovery-controls')).toBeHidden();
      await expect(page.locator('#desk-recovery-quotes tr')).toHaveCount(0);
      await expect(page.locator('#desk-recovery-source option')).toHaveCount(0);
      await expect(page.locator('#desk-recovery-amount')).toHaveValue('');
      await expect(page.locator('#desk-recovery-approval-a')).not.toBeChecked();
    }
  });
});

for (const op of ['post_recovery', 'post_writeoff']) test(`${op} rejects malformed POST and mismatched lookup receipts without clearing UNKNOWN`, async ({page, request}) => {
  await withServer('eligible', async () => {
    const seen = watch(page);
    await open(page);
    if (op === 'post_recovery') await fillRecovery(page, await overlay(request));
    else await page.locator('#desk-recovery-decline').fill('SIMULATED_DECLINED');
    await page.locator('#desk-recovery-approval-a').check();
    await page.route('**/api/overlay/commands', async route => {
      const response = await route.fetch(), body = await response.json();
      body.actor = 'AUTHENTICATED';
      await route.fulfill({response, json: body});
    });
    await submit(page, op);
    await expect(page.locator('#notice')).toContainText('UNKNOWN');
    const saved = await pending(page);
    const mutations = [
      view => {view.instance_id = 'old-instance';},
      view => {view.operation = null;},
      view => {view.operation.operation_id = 'different-operation';},
      view => {view.operation.op = 'advance_day';},
      view => {view.operation.sim_day = 101;},
      view => {view.operation.entry.advance_id = 'different-advance';},
      view => {view.operation.entry.entry_kind = 'acceleration_event';},
      view => {view.operation.entry.entry_id = 'other-id';},
      view => {view.operation.entry.command.at_sim_day = 101;},
      view => {view.operation.entry.command.approvals = [{approver_label: 'sim-approver-b'}];},
      view => {view.operation.f04_journal_written = true;},
    ];
    if (op === 'post_recovery') mutations.push(
      view => {view.operation.entry.command.quote_ref = 'other-quote';},
      view => {view.operation.entry.command.source_ref.source_cut = 'other-cut';},
      view => {view.operation.entry.amount_krw = 999;},
    );
    else mutations.push(view => {view.operation.entry.command.setoff_declined_reason = 'DIFFERENT_REASON';});
    for (const mutate of mutations) {
      await page.route('**/api/overlay?operation_id=*', async route => {
        const response = await route.fetch(), body = await response.json();
        mutate(body);
        await route.fulfill({response, json: body});
      });
      await page.locator('#recover').click();
      await expect(page.locator('#recover')).toBeEnabled();
      await expect(page.locator('#notice')).toContainText('UNKNOWN');
      expect(await pending(page)).toBe(saved);
      await expect(page.locator('#desk-recovery-writeoff')).toBeDisabled();
      await page.unroute('**/api/overlay?operation_id=*');
    }
    await page.locator('#recover').click();
    await expect(page.locator('#recovery')).toBeHidden();
    expect(await pending(page)).toBeNull();
    expect(seen.posts).toHaveLength(1);
    expect(seen.errors).toEqual([]);
  });
});

test('amount syntax and changed case clear drafts without inventing allocation or approvals', async ({page, request}) => {
  await withServer('normal', async () => {
    const seen = watch(page);
    await open(page);
    const view = await overlay(request);
    await fillRecovery(page, view);
    for (const value of ['', '0', '-1', '1.5', '1e3', '9007199254740992']) {
      await page.locator('#desk-recovery-amount').fill(value);
      await page.locator('#desk-recovery-post').click();
      await expect(page.locator('#notice')).toContainText('안전한 정수');
    }
    const state = await getState();
    expect((await request.post(`${base}/api/commands`, {headers: {'X-Capital-Token': state.local_token}, data: {instance_id: state.instance_id, operation_id: 'other-case-offer', op: 'offer', advance_id: 'sim-other', args: {fixture_id: 'sim-pending', amount: 1000}}})).ok()).toBe(true);
    await page.locator('#desk-refresh').click();
    await expect(page.locator('#desk-refresh')).toBeEnabled();
    await fillRecovery(page, view, '123');
    await page.locator('#desk-recovery-approval-a').check();
    await page.locator('#desk-case').selectOption('sim-other');
    await expect(page.locator('#desk-recovery')).toBeHidden();
    await page.locator('#desk-case').selectOption('sim-recovery');
    await expect(page.locator('#desk-recovery-source')).toHaveValue('');
    await expect(page.locator('#desk-recovery-amount')).toHaveValue('');
    await expect(page.locator('#desk-recovery-approval-a')).not.toBeChecked();
    expect(seen.posts).toEqual([]);
    expect(seen.errors).toEqual([]);
  });
});

const caseAction = (page, op) => page.locator(`#actions [data-op="${op}"]`);
async function caseReceipt(page, op) {
  await page.evaluate(() => { location.hash = 'workspace'; });
  const response = page.waitForResponse(r => r.url().endsWith('/api/commands'));
  await caseAction(page, op).click();
  const receipt = await (await response).json();
  await expect(page.locator('#refresh')).toBeEnabled();
  return receipt;
}

async function drawAndAdvance(page, request, mutable = false) {
  await page.goto(`${base}/?case=sim-recovery#workspace`);
  expect((await caseReceipt(page, 'draw')).outcome).toBe('ACCEPTED');
  await page.evaluate(() => { location.hash = 'desk'; });
  if (mutable) {
    await expect(page.locator('#desk-cash-status')).toContainText('IMMUTABLE_FIXTURES_REQUIRED');
    await expect(page.locator('#desk-advance')).toBeDisabled();
    const tick = await raw(request, {op: 'advance_day', operation_id: 'setup-day10', from_sim_day: 0, to_sim_day: 10, reason: 'SIMULATED test setup'});
    expect(tick.ok()).toBe(true);
    await page.locator('#desk-refresh').click();
    expect((await overlay(request)).sim_day).toBe(10);
    await expect(page.locator('#desk-clock')).toContainText('INCOMPLETE');
  } else {
    await expect(page.locator('#desk-clock')).toContainText('sim_day 0');
    await page.locator('#desk-days').fill('10');
    const tick = page.waitForResponse(r => r.url().endsWith('/api/overlay/commands'));
    await page.locator('#desk-advance').click();
    expect((await tick).ok()).toBe(true);
    await expect(page.locator('#desk-clock')).toContainText('sim_day 10');
  }
  await expect(page.locator('#desk-refresh')).toBeEnabled();
}

test('browser draw and desk clock anchor an accepted default without recovery sources', async ({page, request}) => {
  await withServer('immutable-pre-draw', async () => {
    const seen = watch(page);
    await drawAndAdvance(page, request);
    const receipt = await caseReceipt(page, 'default');
    expect(receipt).toMatchObject({outcome: 'ACCEPTED', approvals: [], recovery_authority: {principal_krw: 90000}});
    expect(await pending(page)).toBeNull();
    expect(seen.posts.map(p => p.op)).toEqual(['draw', 'advance_day', 'default']);
    expect((await getState()).cases[0].phase).toBe('DEFAULTED');
    const view = await overlay(request);
    await page.evaluate(() => { location.hash = 'desk'; });
    expect(recoveryRow(view)).toMatchObject({default_day_status: 'KNOWN', default_sim_day: 10, quotes: []});
    await compareFacts(page, view);
    await expect(page.locator('#desk-recovery-post')).toBeDisabled();
  });
});

for (const lost of [false, true]) test(`anchored default via ${lost ? 'original lookup' : 'POST'} enables bounded recovery`, async ({page, request}) => {
  await withServer('mutable-pre-draw', async () => {
    const seen = watch(page);
    await drawAndAdvance(page, request, true);
    if (lost) {
      await page.route('**/api/commands', async route => {
        const receipt = await (await route.fetch()).json();
        expect(receipt.outcome).toBe('ACCEPTED');
        await route.abort();
      });
      await page.evaluate(() => { location.hash = 'workspace'; });
      await caseAction(page, 'default').click();
      await expect(page.locator('#notice')).toContainText('UNKNOWN');
      const saved = await pending(page);
      const original = JSON.parse(saved);
      expect(original).toEqual(seen.posts.at(-1));
      await page.reload();
      await expect(page.locator('#recover')).toBeEnabled();
      await expect(caseAction(page, 'reconcile')).toBeDisabled();
      expect(await pending(page)).toBe(saved);
      await page.locator('#recover').click();
      await expect(page.locator('#recovery')).toBeHidden();
      expect(seen.gets).toContain(`/api/operations/${original.operation_id}?instance_id=${original.instance_id}`);
    } else {
      expect((await caseReceipt(page, 'default')).outcome).toBe('ACCEPTED');
    }
    expect(await pending(page)).toBeNull();
    await page.evaluate(() => { location.hash = 'desk'; });
    const view = await overlay(request);
    await compareFacts(page, view);
    const quote = sourceQuote(view, 'sim-pending');
    expect(quote.amount_krw).toBeGreaterThan(0);
    await fillRecovery(page, view, '1', 'sim-pending');
    await expect(page.locator('#desk-recovery-post')).toBeEnabled();
    const posted = await submit(page, 'post_recovery');
    expect(posted.status).toBe(200);
    expect(seen.posts.map(p => p.op)).toEqual(['draw', 'default', 'post_recovery']);
    expect(seen.posts.at(-1)).toMatchObject({source_ref: quote.source_ref, quote_ref: quote.quote_ref, amount_krw: 1});
    expect((await overlay(request)).recovery.entries[0].allocation).toEqual(posted.body.entry.allocation);
    expect(await pending(page)).toBeNull();
    expect(seen.errors).toEqual([]);
  });
});

test('invalid default evidence and identities keep the original request UNKNOWN', async ({page, request}) => {
  await withServer('immutable-pre-draw', async () => {
    const seen = watch(page);
    await drawAndAdvance(page, request);
    await page.route('**/api/commands', async route => {
      const response = await route.fetch(), json = await response.json();
      delete json.recovery_authority;
      await route.fulfill({response, json});
    });
    await caseReceipt(page, 'default');
    await expect(page.locator('#notice')).toContainText('UNKNOWN');
    const saved = await pending(page);
    expect(JSON.parse(saved)).toEqual(seen.posts.at(-1));
    const a = {approver_label: 'sim-a'}, b = {approver_label: 'sim-b'};
    const mutations = [
      r => delete r.approvals,
      r => delete r.recovery_authority,
      r => r.approvals = [{approver_label: 'bad label'}],
      r => r.approvals = [a, a],
      r => r.approvals = [b, a],
      r => r.approvals = [a],
      r => r.recovery_authority.principal_krw++,
      r => r.recovery_authority.two_person_threshold_krw = 0,
      r => r.recovery_authority.two_person_threshold_krw = 1,
      r => r.recovery_authority.policy_digest = 'A'.repeat(64),
      r => r.recovery_authority.extra = true,
      r => r.extra = true,
      r => r.result.credit.phase = 'DRAWN',
      r => r.operation_id = 'other',
      r => r.instance_id = 'other',
      r => r.result.credit.advance_id = 'sim-other',
      r => r.result.applied = 'draw',
    ];
    for (const mutate of mutations) {
      await page.route('**/api/operations/**', async route => {
        const response = await route.fetch(), json = await response.json();
        mutate(json);
        await route.fulfill({response, json});
      }, {times: 1});
      await page.locator('#recover').click();
      await expect(page.locator('#recover')).toBeEnabled();
      await expect(page.locator('#notice')).toContainText('UNKNOWN');
      await expect(caseAction(page, 'reconcile')).toBeDisabled();
      expect(await pending(page)).toBe(saved);
    }
    await page.locator('#recover').click();
    await expect(page.locator('#recovery')).toBeHidden();
    expect(await pending(page)).toBeNull();
    expect(seen.posts.map(p => p.op)).toEqual(['draw', 'advance_day', 'default']);
  });
});

test('plain historical default stays unanchored after the first clock advance', async ({page, request}) => {
  await withServer('immutable-pre-draw', async () => {
    await page.goto(`${base}/?case=sim-recovery#workspace`);
    await caseReceipt(page, 'draw');
    const receipt = await caseReceipt(page, 'default');
    expect(receipt.outcome).toBe('ACCEPTED');
    expect(receipt).not.toHaveProperty('approvals');
    expect(receipt).not.toHaveProperty('recovery_authority');
    expect(await pending(page)).toBeNull();
    await page.evaluate(() => { location.hash = 'desk'; });
    await page.locator('#desk-days').fill('10');
    await page.locator('#desk-advance').click();
    await expect(page.locator('#desk-clock')).toContainText('sim_day 10');
    expect(recoveryRow(await overlay(request))).toMatchObject({default_day_status: 'DEFAULT_DAY_UNKNOWN', quotes: []});
    await expect(page.locator('#desk-recovery-post')).toBeDisabled();
  });
});

for (const op of ['draw', 'default']) test(`default evidence is invalid on ${op === 'draw' ? 'draw' : 'rejected default'} receipts`, async ({page, request}) => {
  await withServer('immutable-pre-draw', async () => {
    await page.goto(`${base}/?case=sim-recovery#workspace`);
    if (op === 'default') {
      await caseReceipt(page, 'draw');
      // Another organizer defaulted the case while this tab still shows DRAWN.
      const state = await getState();
      const other = await request.post(`${base}/api/commands`, {headers: {'X-Capital-Token': state.local_token},
        data: {instance_id: state.instance_id, operation_id: 'other-default', op, advance_id: 'sim-recovery', args: {}}});
      expect((await other.json()).outcome).toBe('ACCEPTED');
    }
    await page.route('**/api/commands', async route => {
      const response = await route.fetch(), json = await response.json();
      json.approvals = [];
      json.recovery_authority = {principal_krw: 90000, two_person_threshold_krw: 90000, policy_digest: 'a'.repeat(64)};
      await route.fulfill({response, json});
    });
    const receipt = await caseReceipt(page, op);
    expect(receipt.outcome).toBe(op === 'draw' ? 'ACCEPTED' : 'REJECTED');
    await expect(page.locator('#notice')).toContainText('UNKNOWN');
    expect(JSON.parse(await pending(page)).operation_id).toBe(receipt.operation_id);
    await page.locator('#recover').click();
    await expect(page.locator('#recovery')).toBeHidden();
    if (op === 'default') await expect(page.locator('#notice')).toContainText(receipt.error);
    expect(await pending(page)).toBeNull();
  });
});

test('lookup requires the canonical approval set even without a day anchor', async ({page, request}) => {
  await withServer('immutable-pre-draw', async () => {
    await page.goto(`${base}/?case=sim-recovery#workspace`);
    await caseReceipt(page, 'draw');
    const state = await getState();
    const a = {approver_label: 'sim-a'}, b = {approver_label: 'sim-b'};
    const body = {instance_id: state.instance_id, operation_id: 'sim-approved-default', op: 'default',
      advance_id: 'sim-recovery', args: {}, approvals: [b, a, a]};
    // The case button never manufactures approvals. Restore a pending API command for lookup.
    await page.evaluate(([key, value]) => localStorage.setItem(key, JSON.stringify(value)), [storageKey, body]);
    const response = await request.post(`${base}/api/commands`, {headers: {'X-Capital-Token': state.local_token}, data: body});
    expect(await response.json()).toMatchObject({outcome: 'ACCEPTED', approvals: [a, b]});
    await page.reload();
    for (const approvals of [null, [b, a], [a, b, b], [a]]) {
      await page.route('**/api/operations/**', async route => {
        const response = await route.fetch(), json = await response.json();
        if (approvals) json.approvals = approvals;
        else {
          delete json.approvals;
          delete json.recovery_authority;
        }
        await route.fulfill({response, json});
      }, {times: 1});
      await page.locator('#recover').click();
      await expect(page.locator('#recover')).toBeEnabled();
      await expect(page.locator('#notice')).toContainText('UNKNOWN');
      expect(JSON.parse(await pending(page))).toEqual(body);
    }
    await page.locator('#recover').click();
    await expect(page.locator('#recovery')).toBeHidden();
    expect(await pending(page)).toBeNull();
  });
});
