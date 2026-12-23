const {test, expect} = require('@playwright/test');
const {spawn} = require('child_process');
const path = require('path');

const root = path.resolve(__dirname, '../..');
const won = value => new Intl.NumberFormat('ko-KR').format(value);

async function startServer(termsNotBound = false) {
  const args = ['tests/browser/helpers/interest_trace_server.py', '--port', '0'];
  if (termsNotBound) args.push('--terms-not-bound');
  const child = spawn('python3', args, {cwd: root, stdio: ['ignore', 'pipe', 'pipe']});
  let stderr = '';
  child.stderr.on('data', chunk => { stderr += chunk; });
  const ready = await new Promise((resolve, reject) => {
    let buf = '';
    const timer = setTimeout(() => reject(Error(`interest_trace_server timeout: ${stderr}`)), 15000);
    child.stdout.on('data', chunk => {
      buf += chunk;
      const idx = buf.indexOf('\n');
      if (idx >= 0) {
        clearTimeout(timer);
        try { resolve(JSON.parse(buf.slice(0, idx))); }
        catch (err) { reject(Error(`invalid ready JSON: ${buf} (${err})`)); }
      }
    });
    child.once('exit', code => {
      clearTimeout(timer);
      reject(Error(`interest_trace_server exited ${code}: ${stderr}`));
    });
  });
  const stop = async () => {
    if (child.exitCode === null && child.signalCode === null) {
      const exited = new Promise(resolve => child.once('exit', resolve));
      child.kill('SIGTERM');
      await exited;
    }
  };
  return {base: ready.url, port: ready.port, stop};
}

async function withServer(run, options = {}) {
  const srv = await startServer(!!options.termsNotBound);
  try {
    return await run(srv.base);
  } finally {
    await srv.stop();
  }
}

function watch(page) {
  const seen = {pageErrors: [], consoleErrors: [], posts: [], traceGets: [], gets: []};
  page.on('pageerror', error => seen.pageErrors.push(String(error)));
  page.on('console', msg => { if (msg.type() === 'error') seen.consoleErrors.push(msg.text()); });
  page.on('request', req => {
    const url = new URL(req.url());
    if (req.method() === 'POST' && url.pathname !== '/api/session') seen.posts.push(url.pathname);
    if (req.method() === 'GET') {
      seen.gets.push(url.pathname);
      if (url.pathname.endsWith('/interest-trace')) seen.traceGets.push(url.pathname + url.search);
    }
  });
  return seen;
}

async function openDesk(page, base, caseId, role = 'organizer') {
  await page.addInitScript(r => {
    if (!sessionStorage.getItem('kix-capital-role')) sessionStorage.setItem('kix-capital-role', r);
  }, role);
  await page.goto(`${base}/?case=${encodeURIComponent(caseId)}#desk`);
  await expect(page.locator('#desk')).toBeVisible();
  await expect(page.locator('#role-status')).toContainText(role);
  await expect(page.locator('#desk-refresh')).toBeEnabled({timeout: 15000});
}

async function getTrace(request, base, caseId) {
  const st = await (await request.get(`${base}/api/state`)).json();
  const res = await request.get(`${base}/api/cases/${encodeURIComponent(caseId)}/interest-trace?instance_id=${encodeURIComponent(st.instance_id)}`, {
    headers: {'X-Capital-Token': st.local_token},
  });
  expect(res.status()).toBe(200);
  return {state: st, trace: await res.json()};
}

for (const [role, width] of [['organizer', 1280], ['organizer', 375], ['auditor', 1280], ['auditor', 375]]) {
  test(`${role} inspects accrual intervals, 0 KRW carry, repayments and recovery at ${width}px with zero command POSTs`, async ({page, request}) => {
    await withServer(async base => {
      await page.setViewportSize({width, height: 900});
      const seen = watch(page);
      await openDesk(page, base, 'sim-trace-repay', role);

      const panel = page.locator('#desk-interest-trace');
      await expect(panel).toHaveAttribute('data-state', 'idle');
      await expect(panel).toContainText('SIMULATED');
      await expect(panel).toContainText('UNVERIFIED_ASSERTED');
      await expect(page.locator('#desk-trace-body')).toBeHidden();

      const {trace: repayTrace} = await getTrace(request, base, 'sim-trace-repay');
      await page.locator('#desk-trace-open').click();
      await expect(panel).toHaveAttribute('data-state', 'ready');
      await expect(page.locator('#desk-trace-body')).toBeVisible();
      await expect(page.locator('#desk-trace-cut [data-field="trace_digest"]')).toHaveText(repayTrace.trace_digest);
      await expect(page.locator('#desk-trace-cut [data-field="state_digest"]')).toHaveText(repayTrace.cut.state_digest);
      await expect(page.locator('#desk-trace-cut [data-field="overlay_state_digest"]')).toHaveText(repayTrace.cut.overlay_state_digest);
      await expect(page.locator('#desk-trace-totals [data-field="posted_krw"]')).toContainText(`contract=${won(repayTrace.totals.posted_krw.contract)} KRW`);
      await expect(page.locator('#desk-trace-totals [data-field="cumulative_exact"]')).toContainText(`contract=${repayTrace.totals.cumulative_exact.contract}`);
      await expect(page.locator('#desk-trace-segments tr')).toHaveCount(repayTrace.segments.length);
      await expect(page.locator('#desk-trace-payments tr')).toHaveCount(repayTrace.payments.length);
      await expect(page.locator('#desk-trace-payments')).toContainText('SIMULATED-trace-proposal');
      await expect(page.locator('#desk-trace-payments')).toContainText('SIMULATED-trace-rcpt');
      await expect(page.locator('#desk-trace-payments')).toContainText('F04 연계 없음 (상세)');
      await expect(page.locator('#desk-trace-raw')).toHaveText(JSON.stringify(repayTrace, null, 2));

      // Switch to 0 KRW rounding carry case while trace is open -> auto-reloads new case.
      const {trace: carryTrace} = await getTrace(request, base, 'sim-trace-carry');
      const zeroCarrySeg = carryTrace.segments.find(
        s => s.components.contract.posted_krw === 0 && s.components.contract.remainder_after !== '0/1',
      );
      expect(zeroCarrySeg).toBeTruthy();
      await page.locator('#desk-case').selectOption('sim-trace-carry');
      await expect(page.locator('#desk-trace-cut [data-field="advance_id"]')).toHaveText('sim-trace-carry');
      await expect(panel).toHaveAttribute('data-state', 'ready');
      const carryRow = page.locator(`#desk-trace-segments tr[data-overlay-id="${zeroCarrySeg.overlay_id}"]`);
      await expect(carryRow).toContainText('posted=0 KRW');
      await expect(carryRow).toContainText(`rem=${zeroCarrySeg.components.contract.remainder_before}→${zeroCarrySeg.components.contract.remainder_after}`);
      await expect(carryRow).toContainText(`inc=${zeroCarrySeg.components.contract.exact_increment}`);

      // Switch to post-default recovery, stop-day freeze, write-off and late residual recovery case.
      const {trace: recTrace} = await getTrace(request, base, 'sim-trace-recovery');
      await page.locator('#desk-case').selectOption('sim-trace-recovery');
      await expect(page.locator('#desk-trace-cut [data-field="advance_id"]')).toHaveText('sim-trace-recovery');
      await expect(panel).toHaveAttribute('data-state', 'ready');
      await expect(page.locator('#desk-trace-totals [data-field="recovery_paid"]')).toContainText(`interest=${won(recTrace.totals.recovery_paid.paid_interest_krw)} KRW`);
      await expect(page.locator('#desk-trace-totals [data-field="residual_recovery_krw"]')).toHaveText(`${won(recTrace.totals.residual_recovery_krw)} KRW`);
      await expect(page.locator('#desk-trace-totals [data-field="writeoff_adjustments"]')).toContainText(`principal=${won(recTrace.totals.writeoff_adjustments.writeoff_principal_krw)} KRW`);
      await expect(page.locator('#desk-trace-events')).toContainText('WRITEOFF');
      await expect(page.locator('#desk-trace-segments')).toContainText(`stop_day=${recTrace.segments.at(-1).recorded_payload.recovery_witness.stop_day}`);
      await expect(page.locator('#desk-trace-payments')).toContainText('POST_WRITEOFF');

      // Check narrow-screen layout has zero horizontal page overflow.
      const fits = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
      expect(fits).toBe(true);
      expect(seen.posts).toEqual([]);
      expect(seen.pageErrors).toEqual([]);
      expect(seen.consoleErrors).toEqual([]);
    });
  });
}

test('displayed amounts and fractions come verbatim from trace response with zero client math or HTML injection', async ({page}) => {
  await withServer(async base => {
    const seen = watch(page);
    const hostile = '<img src=x onerror=alert(1)>';
    await page.route('**/api/cases/sim-trace-repay/interest-trace*', async route => {
      const response = await route.fetch();
      const body = await response.json();
      // Sentinel deliberately non-summing server values to prove zero client recalculation.
      body.totals.posted_krw.contract = 910001;
      body.totals.posted_krw.default = 47;
      body.totals.cumulative_exact.contract = '777777/13';
      body.totals.due_reader.interest_due_krw = 31337;
      body.segments[0].components.contract.posted_krw = 88888;
      body.segments[0].components.contract.exact_increment = '12345/7';
      body.segments[0].components.contract.remainder_after = '4/7';
      body.payments[0].recorded_payload.evidence_ref = hostile;
      body.diagnostics.push({scope: 'payments', status: 'NOT_BOUND', reason: hostile});
      await route.fulfill({json: body});
    });

    await openDesk(page, base, 'sim-trace-repay', 'organizer');
    await page.locator('#desk-trace-open').click();
    await expect(page.locator('#desk-interest-trace')).toHaveAttribute('data-state', 'ready');
    await expect(page.locator('#desk-trace-totals [data-field="posted_krw"]')).toHaveText(`contract=${won(910001)} KRW · default=${won(47)} KRW`);
    await expect(page.locator('#desk-trace-totals [data-field="cumulative_exact"]')).toContainText('contract=777777/13');
    await expect(page.locator('#desk-trace-totals [data-field="due_reader"]')).toContainText(`interest_due_krw=${won(31337)} KRW`);
    const firstSeg = page.locator('#desk-trace-segments tr').first();
    await expect(firstSeg).toContainText(`posted=${won(88888)} KRW`);
    await expect(firstSeg).toContainText('inc=12345/7');
    await expect(firstSeg).toContainText('→4/7');
    await expect(page.locator('#desk-trace-payments')).toContainText(hostile);
    await expect(page.locator('#desk-trace-diagnostics')).toContainText(hostile);
    await expect(page.locator('#desk-interest-trace img')).toHaveCount(0);
    expect(seen.posts).toEqual([]);
    expect(seen.pageErrors).toEqual([]);
    expect(seen.consoleErrors).toEqual([]);
  });
});

test('entry and receipt references navigate to timeline, auditor chain, hidden-chain fallback, and in-panel fallback', async ({page, request}) => {
  await withServer(async base => {
    const seen = watch(page);
    const {trace} = await getTrace(request, base, 'sim-trace-repay');
    const seg = trace.segments[0];
    const linkedPay = trace.payments[0];
    const unlinkedPay = trace.payments[1];

    // 1. Organizer navigates to #desk-timeline-rows (segment overlay, repayment advance_ref overlay, linked F04 receipt, unlinked F04 drilldown).
    await openDesk(page, base, 'sim-trace-repay', 'organizer');
    await page.locator('#desk-trace-open').click();
    await expect(page.locator('#desk-interest-trace')).toHaveAttribute('data-state', 'ready');

    await page.locator(`#desk-trace-segments tr[data-overlay-id="${seg.overlay_id}"] button`).click();
    const timelineSeg = page.locator(`#desk-timeline-rows tr[data-overlay-id="${seg.overlay_id}"][data-overlay-index="${seg.overlay_index}"]`);
    await expect(timelineSeg).toHaveAttribute('data-evidence-selected', 'true');
    await expect(timelineSeg).toBeFocused();
    await expect(page.locator('#desk-trace-nav-status')).toContainText('#desk-timeline-rows');
    await expect(page.locator('#desk-trace-drilldown')).toBeVisible();
    await expect(page.locator('#desk-trace-drilldown-json')).toHaveText(JSON.stringify(seg, null, 2));

    // Repayment entry matched via advance_ref in timelineRows.
    await page.locator(`#desk-trace-payments tr[data-overlay-id="${linkedPay.overlay_id}"] button`).first().click();
    const timelinePay = page.locator(`#desk-timeline-rows tr[data-overlay-id="${linkedPay.overlay_id}"][data-overlay-index="${linkedPay.overlay_index}"]`);
    await expect(timelinePay).toHaveAttribute('data-evidence-selected', 'true');
    await expect(timelinePay).toBeFocused();

    // Linked F04 receipt row.
    const f04Op = linkedPay.f04_journal_row.entry.idempotency_key;
    const f04Idx = linkedPay.f04_journal_row.journal_index;
    await page.locator(`#desk-trace-payments tr[data-overlay-id="${linkedPay.overlay_id}"] button`).nth(1).click();
    const timelineF04 = page.locator(`#desk-timeline-rows tr[data-operation-id="${f04Op}"][data-journal-index="${f04Idx}"]`);
    await expect(timelineF04).toHaveAttribute('data-evidence-selected', 'true');
    await expect(timelineF04).toBeFocused();
    await expect(page.locator('#desk-trace-drilldown-json')).toContainText(linkedPay.f04_receipt.operation_id);

    // Unlinked interest-only repayment focuses in-panel verbatim drilldown.
    await page.locator(`#desk-trace-payments tr[data-overlay-id="${unlinkedPay.overlay_id}"] button`).nth(1).click();
    await expect(page.locator('#desk-trace-drilldown')).toBeFocused();
    await expect(page.locator('#desk-trace-nav-status')).toContainText('F04 영수증·저널 연계 없음');
    await expect(page.locator('#desk-trace-drilldown-json')).toHaveText(JSON.stringify(unlinkedPay, null, 2));

    // 2. Auditor with healthy reconciliation navigates to #desk-audit-chain.
    await page.locator('#role').selectOption('auditor');
    await expect(page.locator('#desk-audit-content')).toBeVisible();
    await expect(page.locator('#desk-interest-trace')).toHaveAttribute('data-state', 'idle');
    await page.locator('#desk-trace-open').click();
    await expect(page.locator('#desk-interest-trace')).toHaveAttribute('data-state', 'ready');

    await page.locator(`#desk-trace-payments tr[data-overlay-id="${linkedPay.overlay_id}"] button`).nth(1).click();
    const auditF04 = page.locator(`#desk-audit-chain tr[data-operation-id="${f04Op}"][data-journal-index="${f04Idx}"]`);
    await expect(auditF04).toHaveAttribute('data-evidence-selected', 'true');
    await expect(auditF04).toBeFocused();
    await expect(page.locator('#desk-trace-nav-status')).toContainText('#desk-audit-chain');

    // 3. Auditor with 503 reconciliation (#desk-audit-content hidden) falls back explicitly to #desk-timeline-rows.
    await page.route('**/api/reconciliation', route => route.fulfill({status: 503, json: {error: 'SIMULATED_RECON_DOWN'}}));
    await page.locator('#desk-refresh').click();
    await expect(page.locator('#desk-refresh')).toBeEnabled();
    await expect(page.locator('#desk-audit-content')).toBeHidden();
    await page.locator('#desk-trace-open').click();
    await expect(page.locator('#desk-interest-trace')).toHaveAttribute('data-state', 'ready');
    await page.locator(`#desk-trace-segments tr[data-overlay-id="${seg.overlay_id}"] button`).click();
    await expect(timelineSeg).toHaveAttribute('data-evidence-selected', 'true');
    await expect(timelineSeg).toBeFocused();
    await expect(page.locator('#desk-trace-nav-status')).toContainText('#desk-timeline-rows');
    await expect(page.locator('#desk-trace-nav-status')).toContainText('auditor 체인 비활성 대체');
    await page.unroute('**/api/reconciliation');

    // 4. Missing manifest falls back to in-panel drilldown with explicit unavailable status.
    await page.route('**/api/export/manifest', route => route.fulfill({status: 503, json: {error: 'SIMULATED_MANIFEST_DOWN'}}));
    await page.locator('#desk-refresh').click();
    await expect(page.locator('#desk-refresh')).toBeEnabled();
    await page.locator('#desk-trace-open').click();
    await expect(page.locator('#desk-interest-trace')).toHaveAttribute('data-state', 'ready');
    await page.locator(`#desk-trace-segments tr[data-overlay-id="${seg.overlay_id}"] button`).click();
    await expect(page.locator('#desk-trace-drilldown')).toBeFocused();
    await expect(page.locator('#desk-trace-nav-status')).toContainText('매니페스트 근거 표를 사용할 수 없거나');
    await expect(page.locator('#desk-trace-drilldown-json')).toHaveText(JSON.stringify(seg, null, 2));

    expect(seen.posts).toEqual([]);
    expect(seen.pageErrors).toEqual([]);
  });
});

test('delayed previous case response cannot overwrite changed case selection and refresh invalidates trace', async ({page}) => {
  await withServer(async base => {
    const seen = watch(page);
    let releaseFirst;
    const firstGate = new Promise(resolve => { releaseFirst = resolve; });
    await page.route('**/api/cases/sim-trace-repay/interest-trace*', async route => {
      await firstGate;
      await route.continue();
    });

    await openDesk(page, base, 'sim-trace-repay', 'organizer');
    await page.locator('#desk-trace-open').click();
    const panel = page.locator('#desk-interest-trace');
    await expect(panel).toHaveAttribute('data-state', 'loading');
    await expect(panel).toHaveAttribute('aria-busy', 'true');
    await expect(page.locator('#desk-trace-body')).toBeHidden();
    await expect(page.locator('#desk-trace-open')).toBeDisabled();

    // Switch case while first case trace is still in flight.
    await page.locator('#desk-case').selectOption('sim-trace-carry');
    await expect(panel).toHaveAttribute('data-state', 'ready');
    await expect(page.locator('#desk-trace-cut [data-field="advance_id"]')).toHaveText('sim-trace-carry');

    // Release delayed Case A response; Case B must remain intact.
    releaseFirst();
    await page.waitForTimeout(300);
    await expect(page.locator('#desk-trace-cut [data-field="advance_id"]')).toHaveText('sim-trace-carry');
    await expect(page.locator('#desk-trace-payments')).not.toContainText('SIMULATED-trace-proposal');

    // Refresh invalidates open trace and clears DOM.
    await page.locator('#desk-refresh').click();
    await expect(page.locator('#desk-refresh')).toBeEnabled();
    await expect(panel).toHaveAttribute('data-state', 'idle');
    await expect(page.locator('#desk-trace-body')).toBeHidden();
    await expect(page.locator('#desk-trace-raw')).toBeEmpty();
    expect(seen.posts).toEqual([]);
    expect(seen.pageErrors).toEqual([]);
    expect(seen.consoleErrors).toEqual([]);
  });
});

test('INCOMPLETE portfolio snapshot still validates traces against the verified overlay cut', async ({page, request}) => {
  await withServer(async base => {
    const seen = watch(page);
    // Make the snapshot INCOMPLETE without a usable cashflow section: deskData.overlay
    // is never populated, but the overlay cut still matches snapshot.cut and is
    // retained as recoveryOverlay. Valid traces must still render.
    await page.route('**/api/portfolio/snapshot*', async route => {
      const response = await route.fetch();
      const body = await response.json();
      body.complete = false;
      body.status = 'INCOMPLETE';
      body.completeness = {
        ...body.completeness,
        reasons: ['RECONCILIATION_FAILED'],
        sections: {...body.completeness.sections, risk: 'NOT_BOUND'},
      };
      body.risk = null;
      await route.fulfill({json: body});
    });

    const {trace: repayTrace} = await getTrace(request, base, 'sim-trace-repay');
    await openDesk(page, base, 'sim-trace-repay', 'organizer');
    const panel = page.locator('#desk-interest-trace');
    await expect(page.locator('#desk-cash-status')).toContainText('INCOMPLETE');
    await expect(page.locator('#desk-clock')).toContainText('overlay cut');

    await page.locator('#desk-trace-open').click();
    await expect(panel).toHaveAttribute('data-state', 'ready');
    await expect(page.locator('#desk-trace-cut [data-field="advance_id"]')).toHaveText('sim-trace-repay');
    await expect(page.locator('#desk-trace-segments tr')).toHaveCount(repayTrace.segments.length);
    await expect(page.locator('#desk-trace-body')).toBeVisible();

    // NOT_APPLICABLE sibling case uses the same verified cut.
    await page.locator('#desk-case').selectOption('sim-trace-undrawn');
    await expect(panel).toHaveAttribute('data-state', 'empty');
    await expect(page.locator('#desk-trace-status')).toContainText('NOT_DRAWN');
    await expect(page.locator('#desk-trace-cut [data-field="advance_id"]')).toHaveText('sim-trace-undrawn');

    // Sound COMPUTED case with accrual segments.
    await page.locator('#desk-case').selectOption('sim-trace-carry');
    await expect(panel).toHaveAttribute('data-state', 'ready');
    await expect(page.locator('#desk-trace-cut [data-field="advance_id"]')).toHaveText('sim-trace-carry');
    await expect(page.locator('#desk-trace-segments tr').first()).toContainText('posted=');

    expect(seen.posts).toEqual([]);
    expect(seen.pageErrors).toEqual([]);
    expect(seen.consoleErrors).toEqual([]);
  });
});

test('distinct accessible states for empty history (NO_POSTINGS_YET & NOT_DRAWN), unavailable terms, and request/validation failures with retry', async ({page}) => {
  // 1. Empty history (NO_POSTINGS_YET and NOT_DRAWN) + error faults + recovery.
  await withServer(async base => {
    const seen = watch(page);
    await openDesk(page, base, 'sim-trace-empty', 'organizer');
    const panel = page.locator('#desk-interest-trace');

    // Drawn after terms_binding with no subsequent tick -> genuine COMPUTED + NO_POSTINGS_YET -> state='empty'.
    await page.locator('#desk-trace-open').click();
    await expect(panel).toHaveAttribute('data-state', 'empty');
    await expect(page.locator('#desk-trace-status')).toContainText('NO_POSTINGS_YET');
    await expect(page.locator('#desk-trace-totals [data-field="status"]')).toContainText('COMPUTED');
    await expect(page.locator('#desk-trace-diagnostics')).toContainText('NO_POSTINGS_YET');
    await expect(page.locator('#desk-trace-segments')).toContainText('NO_POSTINGS_YET');

    // Undrawn offered case -> NOT_APPLICABLE / NOT_DRAWN -> state='empty', zero numeric totals.
    await page.locator('#desk-case').selectOption('sim-trace-undrawn');
    await expect(panel).toHaveAttribute('data-state', 'empty');
    await expect(page.locator('#desk-trace-status')).toContainText('NOT_DRAWN');
    await expect(page.locator('#desk-trace-totals [data-field="status"]')).toHaveText('NOT_APPLICABLE');
    await expect(page.locator('#desk-trace-totals [data-field="reason"]')).toHaveText('NOT_DRAWN');

    // Request and strict fail-closed validation faults -> state='error', body hidden, then retry recovers.
    await page.locator('#desk-case').selectOption('sim-trace-repay');
    await expect(panel).toHaveAttribute('data-state', 'ready');

    const faults = ['http-503', 'abort', 'bad-fraction', 'smuggled-not-bound', 'overlay-cut-mismatch'];
    for (const fault of faults) {
      await page.route('**/api/cases/sim-trace-repay/interest-trace*', async route => {
        if (fault === 'http-503') return route.fulfill({status: 503, json: {error: 'SIMULATED_TRACE_503'}});
        if (fault === 'abort') return route.abort('failed');
        const res = await route.fetch();
        const body = await res.json();
        if (fault === 'bad-fraction') body.segments[0].components.contract.exact_increment = 'NaN';
        if (fault === 'smuggled-not-bound') body.totals = {status: 'NOT_BOUND', reason: 'terms not bound', posted_krw: {contract: 0}};
        if (fault === 'overlay-cut-mismatch') body.cut.overlay_state_digest = '0'.repeat(64);
        await route.fulfill({json: body});
      });
      await page.locator('#desk-trace-open').click();
      await expect(panel).toHaveAttribute('data-state', 'error');
      await expect(page.locator('#desk-trace-body')).toBeHidden();
      await expect(page.locator('#desk-trace-raw')).toBeEmpty();
      await page.unroute('**/api/cases/sim-trace-repay/interest-trace*');
    }

    // Retry succeeds cleanly.
    await page.locator('#desk-trace-open').click();
    await expect(panel).toHaveAttribute('data-state', 'ready');
    await expect(page.locator('#desk-trace-body')).toBeVisible();
    expect(seen.posts).toEqual([]);
    expect(seen.pageErrors).toEqual([]);
  });

  // 2. Unavailable terms (--terms-not-bound server) -> state='unavailable', zero numeric totals/components.
  await withServer(async base => {
    const seen = watch(page);
    await openDesk(page, base, 'sim-trace-repay', 'organizer');
    const panel = page.locator('#desk-interest-trace');
    await page.locator('#desk-trace-open').click();
    await expect(panel).toHaveAttribute('data-state', 'unavailable');
    await expect(page.locator('#desk-trace-status')).toContainText('NOT_BOUND');
    await expect(page.locator('#desk-trace-status')).toContainText('terms not bound');
    await expect(page.locator('#desk-trace-totals [data-field="status"]')).toHaveText('NOT_BOUND');
    await expect(page.locator('#desk-trace-totals [data-field="reason"]')).toHaveText('terms not bound');
    await expect(page.locator('#desk-trace-totals')).not.toContainText('KRW');
    await expect(page.locator('#desk-trace-segments tr').first()).toContainText('NOT_BOUND · terms not bound');
    expect(seen.posts).toEqual([]);
    expect(seen.pageErrors).toEqual([]);
    expect(seen.consoleErrors).toEqual([]);
  }, {termsNotBound: true});
});

test('unauthorized roles send zero trace requests (observer UI & agent HTTP 403) and keyboard walkthrough works at 375px', async ({page, request}) => {
  await withServer(async base => {
    // 1. Observer from first load sends zero interest-trace requests.
    await page.addInitScript(() => sessionStorage.setItem('kix-capital-role', 'observer'));
    const seenObserver = watch(page);
    await page.goto(`${base}/?case=sim-trace-repay#desk`);
    await expect(page.locator('#desk-forbidden')).toBeVisible();
    await expect(page.locator('#desk-body')).toBeHidden();
    expect(seenObserver.traceGets).toEqual([]);
    expect(seenObserver.posts).toEqual([]);
    expect(seenObserver.pageErrors).toEqual([]);
    expect(seenObserver.consoleErrors).toEqual([]);

    // 2. Agent role HTTP 403 verification.
    const st = await (await request.get(`${base}/api/state`)).json();
    const agentSession = await (await request.post(`${base}/api/session`, {
      headers: {'X-Capital-Token': st.local_token},
      data: {role: 'agent'},
    })).json();
    const agentRes = await request.get(`${base}/api/cases/sim-trace-repay/interest-trace?instance_id=${encodeURIComponent(st.instance_id)}`, {
      headers: {'X-Capital-Token': agentSession.local_token},
    });
    expect(agentRes.status()).toBe(403);
    const agentBody = await agentRes.json();
    expect(agentBody.error).toBe('ROLE_FORBIDDEN');
    expect(agentBody.permission).toBe('projection:read');

    // 3. Keyboard walkthrough on organizer at 375px + switch to observer clears trace without sending trace GETs.
    await page.setViewportSize({width: 375, height: 800});
    await page.locator('#role').selectOption('organizer');
    await expect(page.locator('#desk-body')).toBeVisible();
    await expect(page.locator('#desk-refresh')).toBeEnabled();
    const seenKb = watch(page);

    await page.locator('#desk-trace-open').focus();
    await page.keyboard.press('Enter');
    await expect(page.locator('#desk-interest-trace')).toHaveAttribute('data-state', 'ready');

    const segRegion = page.locator('#desk-trace-segments-region');
    await segRegion.focus();
    await page.keyboard.press('ArrowRight');
    await expect.poll(() => segRegion.evaluate(el => el.scrollLeft)).toBeGreaterThan(0);

    const firstRefBtn = page.locator('#desk-trace-segments button').first();
    await firstRefBtn.focus();
    await page.keyboard.press('Enter');
    await expect(page.locator('#desk-timeline-rows tr[data-evidence-selected="true"]')).toBeFocused();

    await page.locator('#desk-trace-close').focus();
    await page.keyboard.press('Space');
    await expect(page.locator('#desk-interest-trace')).toHaveAttribute('data-state', 'idle');
    await expect(page.locator('#desk-trace-body')).toBeHidden();
    await expect(page.locator('#desk-trace-open')).toBeFocused();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);

    // Re-open, then switch role to observer -> immediately clears trace and issues zero trace GETs after switch.
    await page.keyboard.press('Enter');
    await expect(page.locator('#desk-interest-trace')).toHaveAttribute('data-state', 'ready');
    const countBeforeObserver = seenKb.traceGets.length;
    await page.locator('#role').selectOption('observer');
    await expect(page.locator('#desk-forbidden')).toBeVisible();
    await expect(page.locator('#desk-interest-trace')).toHaveAttribute('data-state', 'forbidden');
    await expect(page.locator('#desk-trace-body')).toBeHidden();
    expect(seenKb.traceGets.length).toBe(countBeforeObserver);
    expect(seenKb.posts).toEqual([]);
    expect(seenKb.pageErrors).toEqual([]);
    expect(seenKb.consoleErrors).toEqual([]);
  });
});
