const {test, expect} = require('@playwright/test');
const {routeOnce} = require('./helpers/route-once.cjs');
const {getJson, startDesk, startServer, withDesk} = require('./helpers/capital-server.cjs');
const http = require('node:http');

const won = value => new Intl.NumberFormat('ko-KR').format(value);

function watch(page) {
  const seen = {errors: [], posts: [], gets: []};
  page.on('pageerror', error => seen.errors.push(String(error)));
  page.on('console', message => { if (message.type() === 'error') seen.errors.push(message.text()); });
  page.on('request', request => {
    if (request.method() === 'POST') seen.posts.push({url: new URL(request.url()).pathname, body: request.postData()});
    else seen.gets.push(new URL(request.url()).pathname);
  });
  return seen;
}

const commandPosts = seen => seen.posts.filter(post => post.url !== '/api/session');
const metricsGets = seen => seen.gets.filter(item => item === '/api/metrics');

async function expectDiagnosticsCleared(page) {
  await expect(page.locator('#desk-diag-label')).toContainText('사용할 수 없습니다');
  await expect(page.locator('#desk-diag-health')).toHaveText('healthunavailable');
  await expect(page.locator('#desk-diag-capacity-rows')).toHaveText('capacityunavailable');
  await expect(page.locator('#desk-diag-command-rows')).toHaveText('metricsunavailable');
  await expect(page.locator('#desk-diag-eventlog')).toHaveText('event_logunavailable');
  await expect(page.locator('#desk-diag-gaps')).not.toContainText('external_exporters');
}

test('a restart on an occupied port fails before requesting any state or sending commands', async () => {
  const requests = [];
  const listener = http.createServer((request, response) => {
    requests.push(request.method + ' ' + request.url);
    response.end(JSON.stringify({instance_id: 'unrelated', local_token: 'SIMULATED'}));
  });
  await new Promise(resolve => listener.listen(0, '127.0.0.1', resolve));
  try {
    await expect(startDesk({port: listener.address().port, seed: false})).rejects.toThrow('Capital fixture exited');
    expect(requests).toEqual([]);
  } finally {
    await new Promise(resolve => listener.close(resolve));
  }
});

test('a live child serving a different temporary workspace is rejected', async ({}, testInfo) => {
  // Override the requested workspace to simulate an otherwise healthy, misconfigured child.
  const other = testInfo.outputPath('other');
  const unexpected = startServer({workspace: testInfo.outputDir, args: ['--workspace', other]});
  try {
    await expect(unexpected).rejects.toThrow('unexpected workspace');
  } finally {
    await unexpected.then(server => server.stop(), () => {});
  }
});

test('organizer sees health, capacity and counters that match the APIs, refreshed only on demand', async ({page}) => {
  await withDesk(async (base, state) => {
    const seen = watch(page);
    await page.setViewportSize({width: 1280, height: 900});
    await page.goto(`${base}/#desk`);
    await expect(page.locator('#desk-diag')).toBeVisible();
    const health = (await getJson(base, '/api/health')).body;
    const metrics = (await getJson(base, '/api/metrics')).body;
    const overlay = (await getJson(base, '/api/overlay')).body;
    await expect(page.locator('#desk-diag-label')).toContainText('LOCAL_OBSERVABILITY');
    await expect(page.locator('#desk-diag-health')).toContainText('health_status');
    await expect(page.locator('#desk-diag-health')).toContainText(health.status);
    await expect(page.locator('#desk-diag-health')).toContainText(health.workspace_status);
    await expect(page.locator('#desk-diag-health')).toContainText('LOCAL_OBSERVABILITY');
    await expect(page.locator('#desk-diag-capacity-rows')).toContainText(`${won(state.operation_count)}/${won(state.operation_capacity)}`);
    await expect(page.locator('#desk-diag-capacity-rows')).toContainText('DEMO_BOUND_NOT_FINANCIAL_LIMIT_NOT_STAGE5_CAPACITY');
    expect(overlay.capacity && typeof overlay.capacity === 'object').toBe(true);
    await expect(page.locator('#desk-diag-capacity-rows')).toContainText(`${won(overlay.capacity.entries.current)}/${won(overlay.capacity.entries.max)}`);
    await expect(page.locator('#desk-diag-capacity-rows')).toContainText(won(overlay.capacity.max_step_days));
    const commands = metrics.counters.commands;
    for (const op of Object.keys(commands)) {
      const row = page.locator('#desk-diag-command-rows tr').filter({has: page.getByRole('cell', {name: op, exact: true})});
      await expect(row.locator('td').nth(1)).toHaveText(won(commands[op].ACCEPTED));
      await expect(row.locator('td').nth(2)).toHaveText(won(commands[op].REJECTED));
    }
    const log = metrics.counters.event_log;
    await expect(page.locator('#desk-diag-eventlog')).toContainText('event_log.written');
    await expect(page.locator('#desk-diag-eventlog')).toContainText(`event_log.errors${log.errors}`);
    await expect(page.locator('#desk-diag-eventlog')).toContainText(`event_log.dropped${log.dropped}`);
    await expect(page.locator('#desk-diag-eventlog')).toContainText(won(log.max_bytes));
    await expect(page.locator('#desk-diag-gaps')).toContainText('external_exporters · NOT_BOUND');
    await expect(page.locator('#desk-diag-note')).toContainText('재시작');
    // a manual refresh renders the new counters after a command receipt
    const posted = await page.request.post(`${base}/api/commands`, {
      headers: {'X-Capital-Token': state.local_token},
      data: {instance_id: state.instance_id, operation_id: 'diag-offer-1', op: 'offer', advance_id: 'sim-diag-offer', args: {fixture_id: 'sim-committed', amount: 1000}},
    });
    expect(posted.ok()).toBeTruthy();
    const unsupported = await page.request.post(`${base}/api/commands`, {
      headers: {'X-Capital-Token': state.local_token},
      data: {instance_id: state.instance_id, operation_id: 'diag-unsupported', op: 'unsupported', advance_id: 'sim-diag-offer', args: {}},
    });
    expect(unsupported.status()).toBe(400);
    expect((await unsupported.json()).error).toBe('UNSUPPORTED_OPERATION');
    const before = metricsGets(seen).length;
    await expect(page.locator('#notice')).toContainText('합성 데이터로 시작하세요');
    await page.locator('#desk-diag-refresh').click();
    await expect(page.locator('#notice')).toContainText('진단 값을 다시 조회했습니다');
    const after = (await getJson(base, '/api/metrics')).body;
    const offer = page.locator('#desk-diag-command-rows tr').filter({has: page.getByRole('cell', {name: 'offer', exact: true})});
    await expect(offer.locator('td').nth(1)).toHaveText(won(after.counters.commands.offer.ACCEPTED));
    const other = page.locator('#desk-diag-command-rows tr').filter({has: page.getByRole('cell', {name: 'other', exact: true})});
    await expect(other.locator('td').nth(2)).toHaveText('1');
    await expect(page.locator('#desk-diag-note')).toContainText('other.REJECTED에는 receipt 없이 HTTP 400');
    await expect(page.locator('#desk-diag caption').last()).toContainText('receipt 없는 미지원 명령');
    expect(metricsGets(seen).length).toBe(before + 1);
    expect(commandPosts(seen)).toEqual([]);
    expect(seen.errors).toEqual([]);
  });
});

test('auditor gets the same permitted diagnostics; observer gets health only with the server denial shown', async ({page}) => {
  await withDesk(async base => {
    const seen = watch(page);
    await page.setViewportSize({width: 1280, height: 900});
    await page.goto(`${base}/#desk`);
    await expect(page.locator('#desk-diag')).toBeVisible();
    const switched = page.waitForResponse(response => response.url().endsWith('/api/session') && response.request().method() === 'POST');
    await page.locator('#role').selectOption('auditor');
    expect((await switched).ok()).toBeTruthy();
    await expect(page.locator('#role-status')).toContainText('auditor');
    await expect(page.locator('#desk-diag-capacity-rows')).toContainText('DEMO_BOUND_NOT_FINANCIAL_LIMIT_NOT_STAGE5_CAPACITY');
    await expect(page.locator('#desk-diag-command-rows tr').first()).toBeVisible();
    await expect(page.locator('#desk-diag-eventlog')).toContainText('event_log.written');
    let finishBind;
    const bindPending = new Promise(resolve => { finishBind = resolve; });
    await page.route('**/api/session', async route => {
      await bindPending;
      await route.continue();
    });
    await expect(page.locator('#role')).toBeEnabled();
    const mark = seen.gets.length;
    const observerSwitch = page.waitForResponse(response => response.url().endsWith('/api/session') && response.request().method() === 'POST');
    try {
      await page.locator('#role').selectOption('observer');
      await expect(page.locator('#desk-diag-capacity-rows')).toContainText('unavailable');
      await expect(page.locator('#desk-diag-command-rows')).toContainText('unavailable');
      await expect(page.locator('#desk-diag-eventlog')).toContainText('unavailable');
    } finally {
      finishBind();
    }
    expect((await observerSwitch).ok()).toBeTruthy();
    await expect(page.locator('#role-status')).toContainText('observer');
    const health = (await getJson(base, '/api/health')).body;
    await expect(page.locator('#desk-diag-health')).toContainText(health.workspace_status);
    await expect(page.locator('#desk-diag-health')).toContainText('LOCAL_OBSERVABILITY');
    await expect(page.locator('#desk-diag-capacity-rows')).toContainText('metrics:read');
    await expect(page.locator('#desk-diag-command-rows')).toContainText('metrics:read');
    await expect(page.locator('#desk-diag-gaps li')).toHaveCount(0);
    const observerGets = seen.gets.slice(mark);
    expect(observerGets).toContain('/api/health');
    expect(observerGets).not.toContain('/api/metrics');
    expect(observerGets).not.toContain('/api/overlay');
    expect(observerGets).not.toContain('/api/overlay/slices');
    expect(commandPosts(seen)).toEqual([]);
    expect(seen.errors).toEqual([]);
  });
});

test('a failed metrics read shows an unavailable state once, with no retry or repair controls', async ({page}) => {
  await withDesk(async base => {
    const seen = watch(page);
    let calls = 0;
    await page.goto(`${base}/#desk`);
    await expect(page.locator('#desk-diag')).toBeVisible();
    const health = (await getJson(base, '/api/health')).body;
    await expect(page.locator('#desk-diag-health')).toContainText(health.workspace_status);
    await expect(page.locator('#desk-diag-eventlog')).toContainText('event_log.written');
    await expect(page.locator('#notice')).toContainText('합성 데이터로 시작하세요');
    await page.route('**/api/metrics', route => { calls += 1; route.abort('failed'); });
    await page.locator('#desk-diag-refresh').click();
    await expect(page.locator('#notice')).toContainText('진단 값을 다시 조회했습니다');
    await expect(page.locator('#desk-diag-command-rows')).toContainText('확인하지 못했습니다');
    await expect(page.locator('#desk-diag-eventlog')).toHaveText('event_logunavailable');
    await expect(page.locator('#desk-diag-capacity-rows')).toContainText('DEMO_BOUND_NOT_FINANCIAL_LIMIT_NOT_STAGE5_CAPACITY');
    expect(calls).toBe(1);
    await page.locator('#desk-diag-refresh').click();
    await expect(page.locator('#desk-diag-refresh')).toBeEnabled();
    await expect(page.locator('#desk-diag-command-rows')).toContainText('확인하지 못했습니다');
    await expect(page.locator('#desk-diag-eventlog')).toHaveText('event_logunavailable');
    expect(calls).toBe(2);
    await page.unroute('**/api/metrics');
    await page.locator('#desk-diag-refresh').click();
    await expect(page.locator('#desk-diag-eventlog')).toContainText('event_log.written');
    await expect(page.locator('#desk-diag button')).toHaveCount(1);
    expect(commandPosts(seen)).toEqual([]);
  });
});

test('malformed counters clear metrics without hiding valid health or capacity', async ({page}) => {
  await withDesk(async base => {
    const seen = watch(page);
    await page.goto(`${base}/#desk`);
    const refresh = page.locator('#desk-diag-refresh');
    const log = page.locator('#desk-diag-eventlog');
    await expect(log).toContainText('event_log.written');
    await expect(refresh).toBeEnabled();
    const snapshots = [];
    page.on('response', response => {
      if (new URL(response.url()).pathname === '/api/portfolio/snapshot') snapshots.push(response.status());
    });
    for (const corrupt of [
      c => { c.commands.offer = null; },
      c => { delete c.commands.offer.REJECTED; },
      c => { c.commands.offer.ACCEPTED = -1; },
      c => { c.event_log.written = '0'; },
      c => { c.event_log.dropped = Number.MAX_SAFE_INTEGER + 1; },
      c => { delete c.event_log.errors; },
      c => { c.operation_lookups.UNKNOWN = 0.5; },
      c => { c.rejections.INVALID = false; },
      c => { c.http_requests.other = null; },
    ]) {
      const before = metricsGets(seen).length;
      await routeOnce(page, '**/api/metrics', async route => {
        const body = await (await route.fetch()).json();
        corrupt(body.counters);
        await route.fulfill({json: body});
      });
      await refresh.click();
      await expect(refresh).toBeEnabled();
      await expect(page.locator('#desk-diag-command-rows')).toContainText('카운터를 표시하지 않습니다');
      await expect(log).toHaveText('event_logunavailable');
      await expect(page.locator('#desk-diag-health')).toContainText('LOCAL_OBSERVABILITY');
      await expect(page.locator('#desk-diag-capacity-rows')).toContainText('overlay.entries');
      await expect(page.locator('#desk-diag')).not.toContainText(/NaN|undefined/);
      expect(metricsGets(seen).length).toBe(before + 1);
      expect(snapshots.splice(0)).toEqual([200]);
    }
    await refresh.click();
    await expect(log).toContainText('event_log.written');
    expect(commandPosts(seen)).toEqual([]);
    expect(seen.errors).toEqual([]);
  });
});

test('malformed uptime and capacity fields leave valid metrics readable', async ({page}) => {
  await withDesk(async base => {
    const seen = watch(page);
    await page.goto(`${base}/#desk`);
    await expect(page.locator('#desk-diag-capacity-rows')).toContainText('overlay.entries');
    // The initial slice read still brackets its snapshot with two /api/overlay
    // requests after capacity renders. Only intercept the manual refresh.
    const refresh = page.locator('#desk-diag-refresh');
    await expect(refresh).toBeEnabled();
    for (const [routeName, corrupt] of [
      ['health', body => { body.uptime_seconds = -1; }],
      ['state', body => { delete body.operation_count; }],
      ['overlay', body => { body.capacity.entries.max = null; }],
    ]) {
      await routeOnce(page, '**/api/' + routeName, async route => {
        const body = await (await route.fetch()).json();
        corrupt(body);
        await route.fulfill({json: body});
      });
    }
    await refresh.click();
    await expect(refresh).toBeEnabled();
    await expect(page.locator('#desk-diag-health .unavailable')).toBeVisible();
    const unavailable = page.locator('#desk-diag-capacity-rows .unavailable');
    await expect(unavailable).toHaveCount(2);
    await expect(page.locator('#desk-diag-capacity-rows tr:has(.unavailable) td:first-child'))
      .toHaveText(['commands.receipts', 'overlay.capacity']);
    await expect(page.locator('#desk-diag-eventlog')).toContainText('event_log.written');
    await expect(page.locator('#desk-diag')).not.toContainText(/NaN|undefined/);
    await refresh.click();
    await expect(refresh).toBeEnabled();
    await expect(unavailable).toHaveCount(0);
    await expect(page.locator('#desk-diag-capacity-rows')).toContainText('overlay.entries');
    await expect(page.locator('#desk-diag-health')).toContainText('LOCAL_OBSERVABILITY');
    expect(commandPosts(seen)).toEqual([]);
    expect(seen.errors).toEqual([]);
  });
});

test('a restarted session clears stale diagnostic values back to the new process counters', async ({page}) => {
  await withDesk(async (base, state, restart) => {
    const posted = await page.request.post(`${base}/api/commands`, {
      headers: {'X-Capital-Token': state.local_token},
      data: {instance_id: state.instance_id, operation_id: 'diag-stale-1', op: 'offer', advance_id: 'sim-diag-stale', args: {fixture_id: 'sim-committed', amount: 1000}},
    });
    expect(posted.ok()).toBeTruthy();
    await page.goto(`${base}/#desk`);
    const row = page.locator('#desk-diag-command-rows tr').filter({has: page.getByRole('cell', {name: 'offer', exact: true})});
    await expect(row.locator('td').nth(1)).toHaveText('1');
    const second = await restart();
    expect(second.instance_id).not.toBe(state.instance_id);
    const seen = watch(page);
    await page.goto('about:blank');
    await page.goto(`${base}/#desk`);
    await expect(row.locator('td').nth(1)).toHaveText('0');
    const health = (await getJson(base, '/api/health')).body;
    await expect(page.locator('#desk-diag-health')).toContainText(health.workspace_status);
    await expect(page.locator('#desk-diag-label')).toContainText('LOCAL_OBSERVABILITY');
    expect(commandPosts(seen)).toEqual([]);
    expect(seen.errors).toEqual([]);
  });
});

test('a failed state prerequisite during refresh clears loaded diagnostics in place', async ({page}) => {
  await withDesk(async base => {
    const seen = watch(page);
    await page.setViewportSize({width: 1280, height: 900});
    await page.goto(`${base}/#desk`);
    await expect(page.locator('#desk-diag-label')).toContainText('LOCAL_OBSERVABILITY');
    await expect(page.locator('#desk-diag-eventlog')).toContainText('event_log.written');
    const before = metricsGets(seen).length;
    // Keep the loaded page; fail only the state prerequisite of the refresh.
    await page.route('**/api/state', route => route.abort('failed'));
    await page.locator('#desk-diag-refresh').click();
    await expect(page.locator('#notice')).toContainText('진단 조회에 실패했습니다');
    await expect(page.locator('#desk-diag-label')).toContainText('사용할 수 없습니다');
    await expect(page.locator('#desk-diag-health')).toContainText('unavailable');
    await expect(page.locator('#desk-diag-capacity-rows')).toContainText('unavailable');
    await expect(page.locator('#desk-diag-command-rows')).toContainText('unavailable');
    await expect(page.locator('#desk-diag-eventlog')).toContainText('unavailable');
    await expect(page.locator('#desk-diag-eventlog')).not.toContainText('event_log.written');
    await expect(page.locator('#desk-diag-capacity-rows')).not.toContainText('DEMO_BOUND_NOT_FINANCIAL_LIMIT_NOT_STAGE5_CAPACITY');
    await expect(page.locator('#desk-diag-command-rows tr')).toHaveCount(1);
    // The failed prerequisite stops the refresh: no diagnostics re-read, no retry.
    expect(metricsGets(seen).length).toBe(before);
    await page.unroute('**/api/state');
    await page.locator('#desk-diag-refresh').click();
    await expect(page.locator('#notice')).toContainText('진단 값을 다시 조회했습니다');
    await expect(page.locator('#desk-diag-label')).toContainText('LOCAL_OBSERVABILITY');
    await expect(page.locator('#desk-diag-eventlog')).toContainText('event_log.written');
    await expect(page.locator('#desk-diag-capacity-rows')).toContainText('DEMO_BOUND_NOT_FINANCIAL_LIMIT_NOT_STAGE5_CAPACITY');
    expect(commandPosts(seen)).toEqual([]);
  });
});

test('a failed evidence prerequisite during refresh clears loaded diagnostics in place', async ({page}) => {
  await withDesk(async base => {
    const seen = watch(page);
    await page.setViewportSize({width: 1280, height: 900});
    await page.goto(`${base}/#desk`);
    await expect(page.locator('#desk-diag-label')).toContainText('LOCAL_OBSERVABILITY');
    await expect(page.locator('#desk-diag-eventlog')).toContainText('event_log.written');
    const before = metricsGets(seen).length;
    // Keep the loaded page; state succeeds but the evidence prerequisite fails.
    await page.route('**/api/evidence', route => route.abort('failed'));
    await page.locator('#desk-diag-refresh').click();
    await expect(page.locator('#notice')).toContainText('진단 조회에 실패했습니다');
    await expect(page.locator('#desk-diag-label')).toContainText('사용할 수 없습니다');
    await expect(page.locator('#desk-diag-health')).toContainText('unavailable');
    await expect(page.locator('#desk-diag-capacity-rows')).toContainText('unavailable');
    await expect(page.locator('#desk-diag-command-rows')).toContainText('unavailable');
    await expect(page.locator('#desk-diag-eventlog')).toContainText('unavailable');
    await expect(page.locator('#desk-diag-eventlog')).not.toContainText('event_log.written');
    await expect(page.locator('#desk-diag-capacity-rows')).not.toContainText('DEMO_BOUND_NOT_FINANCIAL_LIMIT_NOT_STAGE5_CAPACITY');
    expect(metricsGets(seen).length).toBe(before);
    await page.unroute('**/api/evidence');
    await page.locator('#desk-diag-refresh').click();
    await expect(page.locator('#notice')).toContainText('진단 값을 다시 조회했습니다');
    await expect(page.locator('#desk-diag-label')).toContainText('LOCAL_OBSERVABILITY');
    await expect(page.locator('#desk-diag-eventlog')).toContainText('event_log.written');
    expect(commandPosts(seen)).toEqual([]);
  });
});

test('an in-page server restart clears stale diagnostics without navigating away', async ({page}) => {
  await withDesk(async (base, first, restart) => {
    const posted = await page.request.post(`${base}/api/commands`, {
      headers: {'X-Capital-Token': first.local_token},
      data: {instance_id: first.instance_id, operation_id: 'diag-inpage-1', op: 'offer', advance_id: 'sim-diag-inpage', args: {fixture_id: 'sim-committed', amount: 1000}},
    });
    expect(posted.ok()).toBeTruthy();
    const seen = watch(page);
    await page.setViewportSize({width: 1280, height: 900});
    await page.goto(`${base}/#desk`);
    const row = page.locator('#desk-diag-command-rows tr').filter({has: page.getByRole('cell', {name: 'offer', exact: true})});
    await expect(row.locator('td').nth(1)).toHaveText('1');
    // Restart on the same port while the page keeps its old token and DOM.
    const second = await restart();
    expect(second.instance_id).not.toBe(first.instance_id);
    await page.locator('#desk-diag-refresh').click();
    await expect(page.locator('#notice')).toContainText('진단 조회에 실패했습니다');
    await expect(page.locator('#desk-diag-label')).toContainText('사용할 수 없습니다');
    await expect(page.locator('#desk-diag-health')).toContainText('unavailable');
    await expect(page.locator('#desk-diag-capacity-rows')).toContainText('unavailable');
    await expect(page.locator('#desk-diag-command-rows')).toContainText('unavailable');
    await expect(page.locator('#desk-diag-command-rows')).not.toContainText('offer');
    await expect(page.locator('#desk-diag-eventlog')).toContainText('unavailable');
    expect(commandPosts(seen)).toEqual([]);
    // Killing the process under the live page produces transport-level console
    // noise (403 for the stale token, reset/empty response on reused idle
    // sockets); Chromium retries and the assertions above pin the outcome.
    // Uncaught page errors are not resource noise and remain fatal here.
    expect(seen.errors.filter(item => !item.startsWith('Failed to load resource:'))).toEqual([]);
    // Recovery is a fresh load against the new process: counters start at 0.
    await page.reload();
    const fresh = page.locator('#desk-diag-command-rows tr').filter({has: page.getByRole('cell', {name: 'offer', exact: true})});
    await expect(fresh.locator('td').nth(1)).toHaveText('0');
    await expect(page.locator('#desk-diag-label')).toContainText('LOCAL_OBSERVABILITY');
  });
});

test('a restart after successful metrics and before overlay discards the entire refresh', async ({page}) => {
  await withDesk(async (base, first, restart) => {
    const pending = {instance_id: first.instance_id, operation_id: 'sim-unknown', op: 'offer',
      advance_id: 'sim-unknown', args: {fixture_id: 'sim-committed', amount: 1000}};
    await page.addInitScript(original => {
      if (!sessionStorage.getItem('sim-unknown-seeded')) {
        localStorage.setItem('kix-capital-pending-v1', JSON.stringify(original));
        sessionStorage.setItem('sim-unknown-seeded', '1');
      }
    }, pending);
    const readPending = () => page.evaluate(() => JSON.parse(localStorage.getItem('kix-capital-pending-v1')));
    await page.goto(`${base}/#desk`);
    await expect(page.locator('#recover')).toBeEnabled();
    await expect(page.locator('#desk-diag-eventlog')).toContainText('event_log.written');
    const seen = watch(page);
    let release;
    const gate = new Promise(resolve => { release = resolve; });
    await routeOnce(page, '**/api/overlay', async route => {
      await gate;
      await route.continue();
    });
    const metrics = page.waitForResponse('**/api/metrics');
    const overlay = page.waitForRequest('**/api/overlay');
    const rejection = page.waitForResponse('**/api/overlay');
    try {
      await page.locator('#desk-diag-refresh').click();
      expect((await (await metrics).json()).instance_id).toBe(first.instance_id);
      expect((await overlay).headers()['x-capital-token']).toBe(first.local_token);
      expect((await restart()).instance_id).not.toBe(first.instance_id);
    } finally {
      release();
    }
    const response = await rejection;
    expect(response.status()).toBe(403);
    expect((await response.json()).error).toBe('LOCAL_TOKEN_REQUIRED');
    await expect(page.locator('#desk-diag-refresh')).toBeEnabled();
    await expectDiagnosticsCleared(page);
    await expect(page.locator('#notice')).toContainText('진단 조회에 실패했습니다');
    expect(metricsGets(seen)).toHaveLength(1);
    expect(seen.gets.filter(path => path === '/api/overlay')).toHaveLength(1);
    expect(seen.posts).toEqual([]);
    expect(await readPending()).toEqual(pending);
    await expect(page.locator('#desk-advance')).toBeDisabled();
    await page.reload();
    await expect(page.locator('#desk-diag-eventlog')).toContainText('event_log.written');
    // The previous instance's receipt is unknown, but the new session is valid.
    const lookup = page.waitForResponse('**/api/operations/sim-unknown?**');
    await page.locator('#recover').click();
    expect((await (await lookup).json()).error).toBe('SESSION_CHANGED');
    await expect(page.locator('#notice')).toContainText('UNKNOWN');
    await expect(page.locator('#desk-diag-eventlog')).toContainText('event_log.written');
    expect(await readPending()).toEqual(pending);
    expect(seen.posts).toEqual([]);
  });
});

test('session errors on optional reads clear diagnostics even when the other endpoints still work', async ({page}) => {
  await withDesk(async base => {
    await page.goto(`${base}/#desk`);
    const refresh = page.locator('#desk-diag-refresh');
    await expect(refresh).toBeEnabled();
    for (const [path, status, error] of [
      ['health', 403, 'LOCAL_TOKEN_REQUIRED'], ['metrics', 403, 'SESSION_REQUIRED'],
      ['portfolio/snapshot?**', 409, 'SESSION_CHANGED'], ['export/manifest', 403, 'LOCAL_TOKEN_REQUIRED'],
      ['overlay/slices', 403, 'LOCAL_TOKEN_REQUIRED'],
    ]) {
      await expect(page.locator('#desk-diag-eventlog')).toContainText('event_log.written');
      await routeOnce(page, '**/api/' + path, route => route.fulfill({status, json: {error}}));
      await refresh.click();
      await expect(refresh).toBeEnabled();
      await expectDiagnosticsCleared(page);
      await expect(page.locator('#notice')).toContainText('진단 조회에 실패했습니다');
      await refresh.click();
      await expect(refresh).toBeEnabled();
      await expect(page.locator('#desk-diag-label')).toContainText('LOCAL_OBSERVABILITY');
    }
  });
});

test('a changed instance with a failing evidence read clears the previous session diagnostics', async ({page}) => {
  await withDesk(async (base, first, restart) => {
    const posted = await page.request.post(`${base}/api/commands`, {
      headers: {'X-Capital-Token': first.local_token},
      data: {instance_id: first.instance_id, operation_id: 'diag-restart-evidence-1', op: 'offer', advance_id: 'sim-diag-restart-evidence', args: {fixture_id: 'sim-committed', amount: 1000}},
    });
    expect(posted.ok()).toBeTruthy();
    const seen = watch(page);
    await page.setViewportSize({width: 1280, height: 900});
    await page.goto(`${base}/#desk`);
    const row = page.locator('#desk-diag-command-rows tr').filter({has: page.getByRole('cell', {name: 'offer', exact: true})});
    await expect(row.locator('td').nth(1)).toHaveText('1');
    const second = await restart();
    expect(second.instance_id).not.toBe(first.instance_id);
    // Controlled prerequisite failure: let /api/state return the restarted
    // process's real snapshot (the page's old token would otherwise 403),
    // then fail /api/evidence so the new state never reaches the commit.
    await page.route('**/api/state', async route => {
      await route.fulfill({status: 200, json: second});
    });
    let failEvidence;
    const evidenceFailure = new Promise(resolve => { failEvidence = resolve; });
    await page.route('**/api/evidence', async route => {
      await evidenceFailure;
      await route.abort('failed');
    });
    await page.locator('#desk-diag-refresh').click();
    // The new instance clears the old values while evidence is still pending,
    // before the failure catch or final state/deskData replacement can run.
    await expect(page.locator('#desk-diag-label')).toContainText('세션이 바뀌어');
    await expect(page.locator('#desk-diag-health')).toContainText('unavailable');
    await expect(page.locator('#desk-diag-capacity-rows')).toContainText('unavailable');
    await expect(page.locator('#desk-diag-command-rows')).toContainText('unavailable');
    await expect(page.locator('#desk-diag-command-rows')).not.toContainText('offer');
    await expect(page.locator('#desk-diag-eventlog')).toContainText('unavailable');
    failEvidence();
    await expect(page.locator('#notice')).toContainText('진단 조회에 실패했습니다');
    // The fulfilled state carried the new process token, so removing the
    // controlled failures lets a manual refresh recover without navigation.
    await page.unroute('**/api/state');
    await page.unroute('**/api/evidence');
    await page.locator('#desk-diag-refresh').click();
    await expect(page.locator('#notice')).toContainText('진단 값을 다시 조회했습니다');
    await expect(page.locator('#desk-diag-label')).toContainText('LOCAL_OBSERVABILITY');
    const fresh = page.locator('#desk-diag-command-rows tr').filter({has: page.getByRole('cell', {name: 'offer', exact: true})});
    await expect(fresh.locator('td').nth(1)).toHaveText('0');
    const health = (await getJson(base, '/api/health')).body;
    await expect(page.locator('#desk-diag-health')).toContainText(health.workspace_status);
    expect(commandPosts(seen)).toEqual([]);
  });
});

test('keyboard walkthrough reaches the diagnostics refresh and capacity labels stay readable', async ({page}) => {
  await withDesk(async base => {
    const seen = watch(page);
    await page.goto(`${base}/#desk`);
    await expect(page.locator('#desk-diag')).toBeVisible();
    const active = () => page.evaluate(() => document.activeElement && (document.activeElement.id || document.activeElement.tagName));
    let reached = false;
    for (let index = 0; index < 60 && !reached; index += 1) {
      await page.keyboard.press('Tab');
      reached = (await active()) === 'desk-diag-refresh';
    }
    expect(reached).toBe(true);
    await expect(page.locator('#notice')).toContainText('합성 데이터로 시작하세요');
    const before = metricsGets(seen).length;
    await page.keyboard.press('Enter');
    await expect(page.locator('#notice')).toContainText('진단 값을 다시 조회했습니다');
    await expect.poll(() => metricsGets(seen).length).toBe(before + 1);
    const cells = await page.locator('#desk-diag-capacity-rows td').allTextContents();
    expect(cells.join(' ')).toMatch(/\d+\/\d+/);
    expect(cells.join(' ')).toContain('DEMO_BOUND_NOT_FINANCIAL_LIMIT_NOT_STAGE5_CAPACITY');
    expect(commandPosts(seen)).toEqual([]);
    expect(seen.errors).toEqual([]);
    // Keyboard-only failure path: a controlled prerequisite failure must clear
    // every loaded value, and Tab+Enter must restore them without a mouse.
    // The busy fence disables the focused button, so Tab back to it first.
    await page.route('**/api/state', route => route.abort('failed'));
    for (let index = 0; index < 60 && (await active()) !== 'desk-diag-refresh'; index += 1) await page.keyboard.press('Tab');
    expect(await active()).toBe('desk-diag-refresh');
    await page.keyboard.press('Enter');
    await expect(page.locator('#notice')).toContainText('진단 조회에 실패했습니다');
    await expect(page.locator('#desk-diag-label')).toContainText('사용할 수 없습니다');
    await expect(page.locator('#desk-diag-health')).toContainText('unavailable');
    await expect(page.locator('#desk-diag-capacity-rows')).toContainText('unavailable');
    await expect(page.locator('#desk-diag-command-rows')).toContainText('unavailable');
    await expect(page.locator('#desk-diag-eventlog')).toContainText('unavailable');
    await page.unroute('**/api/state');
    for (let index = 0; index < 60 && (await active()) !== 'desk-diag-refresh'; index += 1) await page.keyboard.press('Tab');
    expect(await active()).toBe('desk-diag-refresh');
    await page.keyboard.press('Enter');
    await expect(page.locator('#notice')).toContainText('진단 값을 다시 조회했습니다');
    await expect(page.locator('#desk-diag-label')).toContainText('LOCAL_OBSERVABILITY');
    const restored = await page.locator('#desk-diag-capacity-rows td').allTextContents();
    expect(restored.join(' ')).toMatch(/\d+\/\d+/);
    expect(commandPosts(seen)).toEqual([]);
  });
});
