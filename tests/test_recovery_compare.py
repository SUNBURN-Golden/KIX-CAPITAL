"""Independent witnesses for the offline, disposable recovery-order rehearsal."""

from __future__ import annotations

import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from capital import overlay, recovery, recovery_compare as compare, slices, store
from capital.audit import audit_workspace_bytes
from capital.producer import PinnedFsmProducer
from capital.protocol import SettlementMachine
from capital.service import CapitalService
from scripts import seed_overlay_slices as slice_seed

ROOT = Path(__file__).resolve().parents[1]
VECTORS = ROOT / 'tests' / 'vectors' / 'recovery_compare'
A, B, OUTSIDE = 'sim-a', 'sim-b', 'sim-outside'
PRIMARY_A, PRIMARY_B, SHARED, FOREIGN, IMPAIRED = ('sim-primary-a', 'sim-primary-b', 'sim-shared',
                                                 'sim-foreign', 'sim-impaired')
HUMAN = [{'approver_label': 'sim-human-a'}]
TWO_HUMANS = HUMAN + [{'approver_label': 'sim-human-b'}]


def fixture_claim(fixtures, claim_id, cash, beneficiary='demo-org-alpha'):
    gross = 1_000_000_000
    book = SettlementMachine()
    book.initiate(claim_id, idempotency_key='init', trade_id='sim-trade-' + claim_id,
                  gross=gross, debtor_role='fixture-merchant',
                  policy={'kind': 'PRIMARY_FEE_BPS', 'fee_bps': 500,
                          'residual_payee': 'organizer', 'fee_payee': 'platform'})
    book.authorize(claim_id, idempotency_key='authorize')
    book.capture(claim_id, idempotency_key='capture')
    book.commit(claim_id, idempotency_key='commit', movement_id='sim-movement', gross=gross,
                amount=cash, fee=0, tax=0, held=gross - cash, adjustment=0)
    fixtures._store(claim_id, 'recovery-compare-v1', beneficiary, book)
    return book


def fixture_data(fixtures):
    return copy.deepcopy({'rows': fixtures.rows, 'profiles': fixtures.profiles,
                          'beneficiaries': fixtures.beneficiaries, 'projection_ids': sorted(fixtures.projection_ids)})


def cut(book, fixtures, claim_id):
    book.distribute(claim_id, idempotency_key='distribute', order=['organizer', 'platform'])
    fixtures.rows[claim_id] = book.view(claim_id)


def command(service, ref, op, suffix='', **args):
    receipt = service.execute({'instance_id': service.instance_id, 'operation_id': ref + '-' + op.replace('_', '-') + suffix,
                               'op': op, 'advance_id': ref, 'args': args})
    assert receipt['outcome'] == 'ACCEPTED', receipt
    return receipt


def draw(service, ref, claim, amount):
    command(service, ref, 'offer', fixture_id=claim, amount=amount)
    for op in ('approve', 'bind_settlement', 'draw'):
        command(service, ref, op)


def overlay_command(service, op, key, **args):
    return service.overlay_command({'instance_id': service.instance_id, 'operation_id': key, 'op': op, **args})


def tick(service, first, last, **fields):
    return overlay_command(service, 'advance_day', f'tick-{last}', from_sim_day=first, to_sim_day=last,
                           reason='SIMULATED recovery comparison fixture', **fields)


def post(service, ref, key, source, amount):
    state = overlay.fold(service.overlay_entries)
    subject, = service._overlay_subjects(service.overlay_entries, advance_id=ref)
    fixtures = service.fixtures
    quotes = recovery.source_quotes(state, subject,
                                    {k: v for k, v in fixtures.rows.items()
                                     if fixtures.beneficiary(k) == subject['case']['beneficiary_role']}, service.setoff)
    quote = next(item for item in quotes if item['source_ref']['claim_id'] == source)
    return overlay_command(service, 'post_recovery', key, advance_ref=ref, at_sim_day=state['sim_day'],
                           source_ref=quote['source_ref'], quote_ref=quote['quote_ref'],
                           amount_krw=amount, approvals=TWO_HUMANS)


def build_fixture(shared_cash=150_000, *, principal=80_000, primary_cash=0,
                  historical_use=30_000, holder=20_000, resolved=False, recourse=False,
                  accrue=False, writeoff=False, accelerate=False, includes_reconcile=False,
                  historical_selected_recovery=0):
    fixtures = compare.FixtureViews()
    fixtures.rows.clear()
    fixtures.profiles.clear()
    fixtures.beneficiaries.clear()
    fixtures.projection_ids = frozenset()
    books = {claim: fixture_claim(fixtures, claim, cash, beneficiary)
             for claim, cash, beneficiary in ((PRIMARY_A, max(1, primary_cash), 'demo-org-alpha'),
                                                (PRIMARY_B, 1, 'demo-org-alpha'),
                                                (SHARED, shared_cash, 'demo-org-alpha'),
                                                (FOREIGN, 40_000, 'demo-org-beta'))}
    if recourse:
        books[IMPAIRED] = fixture_claim(fixtures, IMPAIRED, 1)
    service = CapitalService(producer=PinnedFsmProducer(fixtures))
    service.instance_id = 'sim-recovery-comparison-fixture'
    if not accrue:
        tick(service, 0, 1)
    def build_advances():
        draw(service, A, PRIMARY_A, principal)
        draw(service, B, PRIMARY_B, 80_000)
        if historical_use:
            draw(service, OUTSIDE, SHARED, 80_000)

    if not recourse:
        build_advances()
    if accrue:
        # Cross standard maturity so both interest buckets have a posted amount.
        tick(service, 0, 75)
    day = overlay.fold(service.overlay_entries)['sim_day']
    if accelerate:
        overlay_command(service, 'record_acceleration', 'accelerate-a', advance_ref=A, at_sim_day=day,
                        event='BENEFICIARY_INSOLVENCY_NOTICE', approvals=TWO_HUMANS)
    for ref in service.case_fixtures:
        command(service, ref, 'default')
    if holder:
        slice_seed.register(service, 'sim-holder', holder, SHARED)
        slice_seed.open_slice(service, 'sim-holder')
    if recourse:
        slice_seed.register(service, 'sim-impaired-slice', 10_000, IMPAIRED)
        slice_seed.open_slice(service, 'sim-impaired-slice')
        book = books[IMPAIRED]
        line = next(row for row in fixtures.rows[IMPAIRED]['claim']['obligations'] if row['payee'] == 'organizer')
        book.bind_refund(IMPAIRED, idempotency_key='holder-refund', refund_id='sim-holder-refund',
                         amount=line['outstanding'], beneficiary_role='sim-buyer', reason='SIMULATED')
        fixtures.rows[IMPAIRED] = book.view(IMPAIRED)
        slice_seed.post(service, 'impair_slice', 'impair-holder', slice_id='sim-impaired-slice',
                        reason='REFUND_REDUCED_LINE')
    historical = fixture_data(fixtures)
    cut(books[SHARED], fixtures, SHARED)
    cut(books[FOREIGN], fixtures, FOREIGN)
    if primary_cash:
        cut(books[PRIMARY_A], fixtures, PRIMARY_A)
    if resolved:
        slice_seed.post(service, 'resolve_slice', 'resolve-holder', slice_id='sim-holder', resolution='SERVED_IN_FULL')
    if recourse:
        row = next(row for row in service.overlay_slices()['slices'] if row['slice_id'] == 'sim-impaired-slice')
        quote = next(q for q in row['quotes'] if q['source_ref']['claim_id'] == SHARED)
        slice_seed.post(service, 'post_slice_recourse', 'consume-for-slice', slice_id=row['slice_id'],
                        source_ref=quote['source_ref'], quote_ref=quote['quote_ref'], amount_krw=10_000)
        build_advances()
        for ref in service.case_fixtures:
            command(service, ref, 'default')
    if historical_use:
        post(service, OUTSIDE, 'outside-recovery', SHARED, historical_use)
    if historical_selected_recovery:
        post(service, A, 'recorded-a-recovery', SHARED, historical_selected_recovery)
    if writeoff:
        next_day = day + service.recovery_policy['writeoff_days_after_default']
        tick(service, day, next_day, writeoff={
            'operation_id': 'tick-writeoff-a', 'advance_ref': A, 'at_sim_day': next_day,
            'setoff_declined_reason': 'SIMULATED_DECLINED', 'approvals': TWO_HUMANS})
        day = next_day
    if includes_reconcile:
        command(service, A, 'reconcile')
    document = store.envelope(service.instance_id, {'receipts': service.receipts, 'journal': service.machine.export_journal(),
                                                   'case_fixtures': service.case_fixtures, 'state_digest': service.machine.state_digest()},
                              overlay.build_section(service.overlay_entries))
    document['saved_at'] = '2026-12-04T00:00:00.000000Z'
    return document, historical, fixture_data(fixtures), day


def source_spec(current, name, claim, payee='organizer'):
    return {'source_id': name, 'claim_id': claim, 'payee_label': payee,
            'source_cut': recovery.sha(current['rows'][claim]['claim'])}


def orders(current, day, *, a=80_000, b=80_000, extras=(), a_sources=(), b_sources=()):
    sources = [source_spec(current, 'S', SHARED), *extras]
    return {'contract': 'CAPITAL-RECOVERY-COMPETITION-V1', 'sim_day': day, 'sources': sources,
            'advances': [{'advance_id': A, 'attempts': [{'source_id': 'S', 'requested_ceiling_krw': a}, *a_sources]},
                         {'advance_id': B, 'attempts': [{'source_id': 'S', 'requested_ceiling_krw': b}, *b_sources]}],
            'scenarios': [{'scenario_id': 'a-first', 'order': [A, B]}, {'scenario_id': 'b-first', 'order': [B, A]}]}


def fixture_bytes(document, historical, current, day, spec, grants):
    raw = store.canonical_bytes(document) + b'\n'
    workspace_sha = hashlib.sha256(raw).hexdigest()
    sources = {row['source_id']: {key: row[key] for key in ('claim_id', 'payee_label', 'source_cut')}
               for row in spec['sources']}
    context = {'label': 'READ_ONLY_FIXTURE', 'workspace_sha256': workspace_sha, 'sim_day': day,
               'historical': historical, 'comparison': current, 'approvals': [
                   {'workspace_sha256': workspace_sha, 'sim_day': day, 'op': 'post_recovery', 'advance_id': ref,
                    **sources[source_id], 'amount_krw': amount, 'approvals': labels, 'role': role}
                   for ref, source_id, amount, labels, role in grants]}
    return raw, context


def write_inputs(directory, raw, context, spec):
    (directory / store.FILE_NAME).write_bytes(raw)
    (directory / compare.CONTEXT_NAME).write_bytes(store.canonical_bytes(context) + b'\n')
    (directory / 'orders.json').write_bytes(store.canonical_bytes(spec) + b'\n')


def grant(ref, source_id, amount, labels=HUMAN, role='organizer'):
    return ref, source_id, amount, labels, role


class RecoveryCompareTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def run_fixture(self, fixture, spec, grants=(), *, edit_context=None):
        raw, context = fixture_bytes(*fixture, spec, grants)
        if edit_context:
            edit_context(context)
        write_inputs(self.directory, raw, context, spec)
        return compare.compare_workspace(self.directory, self.directory / 'orders.json')

    def assert_complete(self, report):
        self.assertEqual(report['status'], 'COMPLETE', report['reason'])
        self.assertTrue(report['audit']['ok'])
        self.assertFalse(report['executionAuthorized'])
        self.assertFalse(report['persisted'])
        self.assertEqual(report['label'], 'SIMULATED_DISPOSABLE_COMPARISON')

    def assert_unsupported(self, report, reason):
        self.assertEqual((report['status'], report['reason']), ('UNSUPPORTED', reason))
        for key in ('scenarios', 'totals', 'pairwise_deltas'):
            self.assertIsNone(report[key])

    def test_independent_worked_vectors(self):
        for name in ('reversal', 'exhaustion'):
            with self.subTest(name=name):
                directory = VECTORS / name
                report = compare.compare_workspace(directory, directory / 'orders.json')
                self.assert_complete(report)
                expected = json.loads((directory / 'expected.json').read_bytes())
                self.assertEqual(report['totals'], expected['totals'])
                self.assertEqual(report['pairwise_deltas'], [expected['delta']])
                for scenario in report['scenarios']:
                    observed = [[row['advance_id'], row['source_id'], row['status'], row['reason'],
                                 row['recovery_krw'], row['closing']['source_available_krw'],
                                 row['closing']['claim_krw']] for row in scenario['attempts']]
                    self.assertEqual(observed, expected[scenario['scenario_id']])
                    self.assertEqual(scenario['exhausted_sources'], ['S'])
                    self.assertEqual(scenario['starting_f04_digest'], scenario['closing_f04_digest'])
                    self.assertEqual(scenario['refusals'], {} if name == 'reversal' else {'BENEFICIARY_MISMATCH': 1})
                    opening = scenario['sources']['S']['opening']
                    self.assertEqual({'O': opening['O_eligible_cash_krw'], 'C': opening['C_historical_consumption_krw'],
                                      'H': opening['H_holder_protected_krw'], 'available_krw': opening['available_krw']},
                                     expected['source_s_opening'])
                    self.assertEqual(opening['active_holder_krw'], 20_000 if name == 'reversal' else 0)
                    self.assertEqual(opening['retained_resolved_holder_krw'], 20_000 if name == 'exhaustion' else 0)
                    sum_r = 0
                    for row in scenario['sources'].values():
                        c = row['closing']
                        self.assertEqual(c['distributed_krw'] - c['recovery_due_krw'], c['O_eligible_cash_krw'])
                        self.assertEqual(c['available_krw'], max(0, c['O_eligible_cash_krw'] - c['C_historical_consumption_krw']
                                                               - c['H_holder_protected_krw'] - c['R_scenario_consumption_krw']))
                        self.assertLessEqual(c['R_scenario_consumption_krw'], row['opening']['available_krw'])
                        sum_r += c['R_scenario_consumption_krw']
                    self.assertEqual(sum_r, scenario['total_recovery_krw'])
                    recorded = {row['overlay_id'] for row in report['recorded_receipts']['overlay']}
                    self.assertIn('outside-recovery', recorded)
                    for receipt in scenario['scenario_receipts']:
                        self.assertEqual(receipt['label'], 'SIMULATED_SCENARIO_RECEIPT')
                        self.assertNotIn(receipt['operation_id'], recorded)
                        self.assertNotIn('instance_id', receipt)
                first, second = report['scenarios']
                self.assertEqual(first['starting_overlay_digest'], second['starting_overlay_digest'])
                self.assertNotEqual(first['closing_overlay_digest'], second['closing_overlay_digest'])
                self.assertEqual(first['attempts'][0]['quote']['state_digest'], first['starting_overlay_digest'])
                if name == 'reversal':
                    self.assertNotEqual(first['attempts'][0]['quote']['state_digest'],
                                        first['attempts'][1]['quote']['state_digest'])

    def test_capture_once_and_canonical_cli_under_workspace_lock(self):
        source = VECTORS / 'reversal'
        for filename in (store.FILE_NAME, compare.CONTEXT_NAME, 'orders.json'):
            (self.directory / filename).write_bytes((source / filename).read_bytes())
        with store.FileWorkspace.open(self.directory) as locked:
            self.assertEqual(locked.load()['saved_by_instance'], 'sim-recovery-comparison-fixture')
            files = {path.name: path.read_bytes() for path in self.directory.iterdir()}
            self.assertIn(store.LOCK_NAME, files)
            reads = []
            read = Path.read_bytes

            def tracked(path):
                reads.append(path)
                return read(path)

            capture = store.read_regular_bytes

            def tracked_capture(path):
                reads.append(path)
                return capture(path)

            with (patch.object(Path, 'read_bytes', tracked),
                  patch.object(store, 'read_regular_bytes', tracked_capture),
                  patch.object(store.FileWorkspace, 'save', side_effect=AssertionError('durable write')),
                  patch.object(store.FileWorkspace, 'open', side_effect=AssertionError('lock acquired')),
                  patch('socket.create_connection', side_effect=AssertionError('connection')),
                  patch('socket.socket', side_effect=AssertionError('socket'))):
                result = compare.compare_workspace(self.directory, self.directory / 'orders.json')
            self.assert_complete(result)
            self.assertEqual(reads.count(self.directory / store.FILE_NAME), 1)
            self.assertEqual(reads.count(self.directory / compare.CONTEXT_NAME), 1)

            args = [sys.executable, '-m', 'capital.recovery_compare', '--workspace', str(self.directory),
                    '--spec', str(self.directory / 'orders.json')]
            first = subprocess.run(args, cwd=ROOT, capture_output=True, check=True)
            second = subprocess.run(args, cwd=ROOT, capture_output=True, check=True)
            self.assertEqual(first.stdout, second.stdout)
            self.assertEqual(first.stdout, store.canonical_bytes(result) + b'\n')
            for key, filename in (('workspace_sha256', store.FILE_NAME), ('context_sha256', compare.CONTEXT_NAME),
                                  ('request_sha256', 'orders.json')):
                self.assertEqual(result['hashes'][key], hashlib.sha256(files[filename]).hexdigest())
            self.assertEqual(files, {path.name: path.read_bytes() for path in self.directory.iterdir()})
            document = json.loads(files[store.FILE_NAME])
            for key, contents in (('recorded_receipts_sha256', document['payload']['receipts']),
                                  ('f04_journal_sha256', document['payload']['journal']),
                                  ('overlay_journal_sha256', document['overlay']['journal'])):
                self.assertEqual(result['hashes'][key], hashlib.sha256(store.canonical_bytes(contents)).hexdigest())

    def test_bounds_duplicates_ceilings_overrides_and_day(self):
        directory = VECTORS / 'reversal'
        base = json.loads((directory / 'orders.json').read_bytes())
        cases = [
            ('BOUNDS_EXCEEDED', lambda spec: spec['advances'][0]['attempts'].__imul__(33)),
            ('DUPLICATE_SOURCE', lambda spec: spec['sources'].append({**spec['sources'][0], 'source_id': 'alias'})),
            ('DUPLICATE_ATTEMPT', lambda spec: spec['advances'][0]['attempts'].__imul__(2)),
            ('DUPLICATE_SCENARIO', lambda spec: spec['scenarios'][1].update(order=[A, B])),
            ('INVALID_SPEC', lambda spec: spec['scenarios'][1].update(approvals=TWO_HUMANS)),
            ('INVALID_SPEC', lambda spec: spec['advances'][0]['attempts'][0].update(requested_ceiling_krw=True)),
            ('INVALID_SPEC', lambda spec: spec['advances'][0]['attempts'][0].update(requested_ceiling_krw=0)),
            ('INVALID_SPEC', lambda spec: spec['advances'][0]['attempts'][0].update(source_id='missing')),
            ('SIM_CLOCK_STALE', lambda spec: spec.update(sim_day=2)),
            ('SOURCE_CUT_MISMATCH', lambda spec: spec['sources'][0].update(source_cut='0' * 64)),
        ]
        path = self.directory / 'orders.json'
        for reason, edit in cases:
            with self.subTest(reason=reason):
                spec = copy.deepcopy(base)
                edit(spec)
                path.write_bytes(store.canonical_bytes(spec))
                report = compare.compare_workspace(directory, path)
                self.assertEqual((report['status'], report['reason'], report['scenarios']), ('REFUSED', reason, None))
        path.write_bytes(b'{"sim_day":1,"sim_day":2}')
        cmd = [sys.executable, '-m', 'capital.recovery_compare', '--workspace', str(directory), '--spec', str(path)]
        result = subprocess.run(cmd, cwd=ROOT, capture_output=True)
        self.assertEqual((result.returncode, json.loads(result.stdout)['reason']), (1, 'INVALID_SPEC'))
        self.assertEqual(subprocess.run(cmd[:-2], cwd=ROOT, capture_output=True).returncode, 2)

    def test_published_vector_checks_context_pin_and_exact_workspace_binding(self):
        source = VECTORS / 'reversal'
        for filename in (store.FILE_NAME, compare.CONTEXT_NAME, 'orders.json'):
            (self.directory / filename).write_bytes((source / filename).read_bytes())
        spec_path = self.directory / 'orders.json'
        ctx_path = self.directory / compare.CONTEXT_NAME
        original = ctx_path.read_bytes()
        ctx_path.write_bytes(original + b' ')
        self.assert_unsupported(compare.compare_workspace(self.directory, spec_path), 'FIXTURE_CONTEXT_HASH_MISMATCH')
        ctx_path.write_bytes(original)
        ctx_path.unlink()
        self.assert_unsupported(compare.compare_workspace(self.directory, spec_path), 'FIXTURE_CONTEXT_UNREADABLE')
        ctx_path.write_bytes(original)
        path = self.directory / store.FILE_NAME
        path.write_bytes(path.read_bytes() + b' ')
        self.assert_unsupported(compare.compare_workspace(self.directory, spec_path), 'FIXTURE_CONTEXT_BINDING')

    def test_cli_audits_and_compares_caller_selected_snapshot(self):
        doc, historical, current, day = build_fixture(shared_cash=140_000)
        spec = orders(current, day)
        grants = [grant(ref, 'S', amount) for ref in (A, B) for amount in (80_000, 10_000)]
        raw, context = fixture_bytes(doc, historical, current, day, spec, grants)
        write_inputs(self.directory, raw, context, spec)
        args = [sys.executable, '-m', 'capital.recovery_compare', '--workspace', str(self.directory),
                '--spec', str(self.directory / 'orders.json')]
        output = subprocess.run(args, cwd=ROOT, capture_output=True, check=True)
        report = json.loads(output.stdout)
        self.assert_complete(report)
        self.assertEqual(report['hashes']['workspace_sha256'], hashlib.sha256(raw).hexdigest())
        self.assertEqual(report['hashes']['context_sha256'],
                         hashlib.sha256((self.directory / compare.CONTEXT_NAME).read_bytes()).hexdigest())
        for scenario, order in zip(report['scenarios'], ((A, B), (B, A)), strict=True):
            self.assertEqual([(row['advance_id'], row['recovery_krw']) for row in scenario['attempts']],
                             [(order[0], 80_000), (order[1], 10_000)])
            source = scenario['sources']['S']
            self.assertEqual((source['opening']['available_krw'], source['consumption_krw'], source['remainder_krw']),
                             (90_000, 90_000, 0))

        # Rebind the context to invalid workspace bytes. A matching raw hash
        # still requires the workspace itself to pass the audit.
        doc['payload_sha256'] = '0' * 64
        raw, context = fixture_bytes(doc, historical, current, day, spec, grants)
        write_inputs(self.directory, raw, context, spec)
        output = subprocess.run(args, cwd=ROOT, capture_output=True)
        self.assertEqual(output.returncode, 1)
        report = json.loads(output.stdout)
        self.assert_unsupported(report, 'WORKSPACE_AUDIT_FAILED')
        self.assertEqual(report['audit']['failed_check'], 'payload_sha256')

    def test_cli_rejects_contradictory_comparison_cash(self):
        doc, historical, current, day = build_fixture(shared_cash=140_000)
        args = [sys.executable, '-m', 'capital.recovery_compare', '--workspace', str(self.directory),
                '--spec', str(self.directory / 'orders.json')]
        cases = (
            ('inflated beneficiary line', 'organizer', {}, 30_000, False),
            ('inflated fee line', 'platform', {}, 10_000, False),
            ('overdrawn confirmed cash', 'organizer', {'distributed_cash': 160_000}, 30_000, False),
            # Internal line/quote totals can agree while confirmed cash plus
            # non-cash receipts exceeds the accounted gross: impossible.
            ('confirmed cash above accounted gross', 'organizer',
             {'distributed_cash': 160_000, 'confirmed_cash': 160_000}, 30_000, False),
            # Shifting non-cash receipts into confirmed cash cannot manufacture
            # new cash after the full gross was already accounted.
            ('reclassified non-cash in comparison', 'organizer',
             {'distributed_cash': 160_000, 'confirmed_cash': 160_000, 'non_cash_accounted': 999_840_000},
             30_000, False),
            # Reopening receivable_open on historical (keeping confirmed_cash so
            # audit passes) to fabricate cash in comparison still contradicts
            # the audited F04 offer face's non_cash_accounted and receivable_open.
            ('reopened receivable across both cuts', 'organizer',
             {'distributed_cash': 160_000, 'confirmed_cash': 160_000, 'non_cash_accounted': 999_840_000},
             30_000, True),
            ('unreconciled recovery due', None, {'recovery_due': 20_000}, 10_000, False),
            ('distribution order waterfall violation', None,
             {'distribution_order': ['platform', 'organizer']}, 10_000, False),
            ('partial distribution leaves prior cash undistributed', 'organizer',
             {'distributed_cash': 120_000, 'undistributed_cash': 20_000}, 10_000, False),
        )
        for name, payee, totals, second_amount, reopen_historical in cases:
            with self.subTest(name=name):
                prior = copy.deepcopy(historical)
                comparison = copy.deepcopy(current)
                if reopen_historical:
                    prior['rows'][SHARED]['claim'].update(
                        receivable_open=20_000, non_cash_accounted=999_840_000)
                claim = comparison['rows'][SHARED]['claim']
                if payee is not None:
                    line = next(row for row in claim['obligations'] if row['payee'] == payee)
                    delta = -20_000 if totals.get('distributed_cash') == 120_000 else 20_000
                    line['distributed'] += delta
                    line['outstanding'] -= delta
                claim.update(totals)
                # Recompute the source cut and bind the approvals to amounts
                # the inconsistent view would otherwise let the scenario post.
                spec = orders(comparison, day)
                grants = [grant(ref, 'S', amount) for ref in (A, B) for amount in (80_000, second_amount)]
                raw, context = fixture_bytes(doc, prior, comparison, day, spec, grants)
                write_inputs(self.directory, raw, context, spec)
                output = subprocess.run(args, cwd=ROOT, capture_output=True)
                report = json.loads(output.stdout)
                self.assertTrue(report['audit']['ok'])
                self.assertEqual(output.returncode, 1, report['totals'])
                self.assert_unsupported(report, 'SOURCE_CASH_MISMATCH')

    def test_cli_accepts_split_statement_progression_and_rejects_erased_reclass(self):
        # Legitimate second settlement statement against open receivable adds cash monotonically.
        fixtures = compare.FixtureViews()
        fixtures.rows.clear()
        fixtures.profiles.clear()
        fixtures.beneficiaries.clear()
        fixtures.projection_ids = frozenset()
        books = {claim: fixture_claim(fixtures, claim, cash, beneficiary)
                 for claim, cash, beneficiary in ((PRIMARY_A, 1, 'demo-org-alpha'),
                                                  (PRIMARY_B, 1, 'demo-org-alpha'),
                                                  (FOREIGN, 40_000, 'demo-org-beta'))}
        shared_book = SettlementMachine()
        shared_book.initiate(SHARED, idempotency_key='init', trade_id='sim-trade-' + SHARED,
                             gross=1_000_000_000, debtor_role='fixture-merchant',
                             policy={'kind': 'PRIMARY_FEE_BPS', 'fee_bps': 500,
                                     'residual_payee': 'organizer', 'fee_payee': 'platform'})
        shared_book.authorize(SHARED, idempotency_key='authorize')
        shared_book.capture(SHARED, idempotency_key='capture')
        shared_book.commit(SHARED, idempotency_key='commit', movement_id='sim-move-1',
                           gross=500_000_000, amount=100_000, fee=0, tax=0, held=499_900_000, adjustment=0)
        fixtures._store(SHARED, 'recovery-compare-v1', 'demo-org-alpha', shared_book)
        books[SHARED] = shared_book

        service = CapitalService(producer=PinnedFsmProducer(fixtures))
        service.instance_id = 'sim-recovery-comparison-fixture'
        tick(service, 0, 1)
        draw(service, A, PRIMARY_A, 80_000)
        draw(service, B, PRIMARY_B, 80_000)
        for ref in service.case_fixtures:
            command(service, ref, 'default')
        historical = fixture_data(fixtures)
        shared_book.observe_statement(SHARED, idempotency_key='stmt-2', movement_id='sim-move-2',
                                      gross=500_000_000, amount=40_000, fee=0, tax=0, held=499_960_000, adjustment=0)
        cut(shared_book, fixtures, SHARED)
        cut(books[FOREIGN], fixtures, FOREIGN)
        current = fixture_data(fixtures)
        document = store.envelope(service.instance_id, {'receipts': service.receipts, 'journal': service.machine.export_journal(),
                                                        'case_fixtures': service.case_fixtures, 'state_digest': service.machine.state_digest()},
                                  overlay.build_section(service.overlay_entries))
        document['saved_at'] = '2026-12-04T00:00:00.000000Z'
        spec = orders(current, 1)
        grants = [grant(ref, 'S', amount) for ref in (A, B) for amount in (80_000, 60_000)]
        report = self.run_fixture((document, historical, current, 1), spec, grants)
        self.assert_complete(report)
        self.assertEqual(report['totals'], {'a-first': 140_000, 'b-first': 140_000})

        # Erasing a full-gross reclassification between historical and comparison is rejected.
        reclass_book = copy.deepcopy(shared_book)
        reclass_book.bind_refund(SHARED, idempotency_key='full-refund', refund_id='sim-full-refund',
                                 amount=1_000_000_000, beneficiary_role='sim-buyer', reason='SIMULATED')
        prior = copy.deepcopy(historical)
        prior['rows'][SHARED] = reclass_book.view(SHARED)
        report = self.run_fixture((document, prior, current, 1), spec, grants)
        self.assert_unsupported(report, 'SOURCE_CASH_MISMATCH')

    def test_unlisted_funded_capped_refused_and_missing_primaries(self):
        fixture = build_fixture(primary_cash=30_000)
        _, _, current, day = fixture
        for listed, labels in ((False, HUMAN), (True, HUMAN), (True, [])):
            with self.subTest(listed=listed, labels=labels):
                extras = [source_spec(current, 'P', PRIMARY_A)] if listed else []
                attempts = [{'source_id': 'P', 'requested_ceiling_krw': 10_000}] if listed else []
                spec = orders(current, day, extras=extras, a_sources=attempts)
                report = self.run_fixture(fixture, spec, [grant(B, 'S', 80_000)]
                                          + ([grant(A, 'P', 10_000, labels)] if listed else []))
                self.assert_complete(report)
                steps = report['scenarios'][0]['attempts']
                if listed:
                    self.assertEqual([row['source_id'] for row in steps[:2]], ['P', 'S'])
                    self.assertEqual(steps[0]['recovery_krw'], 10_000 if labels else 0)
                    if not labels:
                        self.assertEqual(steps[0]['reason'], 'APPROVAL_LABELS_INVALID')
                blocked = steps[int(listed)]
                self.assertEqual((blocked['status'], blocked['reason']), ('REFUSED', 'RECOVERY_WATERFALL_ORDER'))
                self.assertEqual(blocked['primary_witnesses'][0]['available_krw'], 20_000 if listed and labels else 30_000)
        spec = orders(current, day)
        report = self.run_fixture(fixture, spec, edit_context=lambda obj: obj['comparison']['rows'][PRIMARY_A]['claim'][
            'obligations'].pop(0))
        self.assert_unsupported(report, 'SOURCE_LINES_INCOMPLETE')

        def omit_from_both(context):
            for cut_name in ('historical', 'comparison'):
                context[cut_name]['rows'][PRIMARY_A]['claim']['obligations'].pop(0)

        report = self.run_fixture(fixture, spec, edit_context=omit_from_both)
        self.assert_unsupported(report, 'WORKSPACE_AUDIT_FAILED')

    def test_cross_threshold_exact_amount_and_label_binding(self):
        fixture = build_fixture(25_000_000, principal=40_000_000, holder=0, historical_use=0)
        _, _, current, day = fixture
        cases = [
            (20_000_000, None, 'organizer', None, 'TWO_PERSON_REQUIRED', 60_000_000, 0),
            (20_000_000, HUMAN, 'organizer', None, 'TWO_PERSON_REQUIRED', 60_000_000, 0),
            (20_000_000, list(reversed(TWO_HUMANS)), 'organizer', None, None, 60_000_000, 20_000_000),
            (10_000_000, HUMAN, 'organizer', None, None, 50_000_000, 10_000_000),
            (20_000_000, [], 'organizer', None, 'APPROVAL_LABELS_INVALID', 60_000_000, 0),
            (20_000_000, HUMAN * 2, 'organizer', None, 'APPROVAL_LABELS_INVALID', 60_000_000, 0),
            (20_000_000, [{'approver_label': f'sim-{i}'} for i in range(5)], 'organizer', None,
             'APPROVAL_LABELS_INVALID', 60_000_000, 0),
            (20_000_000, [{'approver_label': 'Not-lowercase'}], 'organizer', None, 'APPROVAL_LABELS_INVALID', 60_000_000, 0),
            (20_000_000, TWO_HUMANS, 'agent', None, 'ROLE_FORBIDDEN', 60_000_000, 0),
            (20_000_000, TWO_HUMANS, 'organizer', 'platform', 'TWO_PERSON_REQUIRED', 60_000_000, 0),
        ]
        for ceiling, labels, role, wrong_payee, reason, tested, amount in cases:
            with self.subTest(ceiling=ceiling, labels=labels, role=role, wrong_payee=wrong_payee):
                spec = orders(current, day, a=ceiling)
                grants = [grant(B, 'S', 80_000)]
                if labels is not None:
                    grants.insert(0, grant(A, 'S', ceiling, labels, role))

                def edit(context):
                    if wrong_payee:
                        context['approvals'][0]['payee_label'] = wrong_payee

                report = self.run_fixture(fixture, spec, grants, edit_context=edit)
                self.assert_complete(report)
                self.assertEqual(report['approval_history']['advances'][A]['accepted_total_krw'], 40_000_000)
                first = report['scenarios'][0]['attempts'][0]
                self.assertEqual((first['candidate_krw'], first['reason'], first['recovery_krw']),
                                 (ceiling, reason, amount))
                self.assertEqual(first['approval']['tested_krw'], tested)
                self.assertEqual(first['closing']['source_available_krw'], 25_000_000 - amount)
                self.assertEqual(first['closing']['claim_krw'], 40_000_000 - amount)

    def test_history_covers_acceleration_and_recovery_once_and_reconcile_is_read_only(self):
        fixture = build_fixture(accelerate=True, includes_reconcile=True, historical_selected_recovery=3_000)
        doc, _, current, day = fixture
        entries = doc['overlay']['journal']
        doc['overlay'] = overlay.build_section(entries + [copy.deepcopy(entries[-1])])
        report = self.run_fixture(fixture, orders(current, day),
                                  [grant(A, 'S', 77_000), grant(B, 'S', 80_000),
                                   grant(A, 'S', 17_000), grant(B, 'S', 20_000)])
        self.assert_complete(report)
        history = report['approval_history']['advances'][A]
        self.assertEqual([row['command'] for row in history['commands']], ['record_acceleration', 'default', 'post_recovery'])
        self.assertEqual(history['accepted_total_krw'], 163_000)
        self.assertEqual(report['scenarios'][0]['attempts'][0]['approval']['tested_krw'], 240_000)
        self.assertEqual(report['scenarios'][1]['attempts'][1]['approval']['prior_accepted_krw'], 163_000)
        self.assertIn('sim-a-reconcile', [row['operation_id'] for row in report['recorded_receipts']['f04']])

    def test_earlier_scenario_success_counts_in_the_same_advance_bucket(self):
        fixture = build_fixture(25_000_000, principal=40_000_000, primary_cash=10_000_000,
                                holder=0, historical_use=0)
        _, _, current, day = fixture
        spec = orders(current, day, a=5_000_000, extras=[source_spec(current, 'P', PRIMARY_A)],
                      a_sources=[{'source_id': 'P', 'requested_ceiling_krw': 10_000_000}])
        report = self.run_fixture(fixture, spec, [grant(A, 'P', 10_000_000), grant(A, 'S', 5_000_000),
                                                  grant(B, 'S', 80_000)])
        self.assert_complete(report)
        for scenario in report['scenarios']:
            primary, secondary = [row for row in scenario['attempts'] if row['advance_id'] == A]
            self.assertEqual(primary['approval']['tested_krw'], 50_000_000)
            self.assertEqual(primary['recovery_krw'], 10_000_000)
            self.assertEqual(secondary['candidate_krw'], 5_000_000)
            self.assertEqual(secondary['approval']['scenario_accepted_krw'], 10_000_000)
            self.assertEqual(secondary['approval']['tested_krw'], 55_000_000)
            self.assertEqual((secondary['reason'], secondary['recovery_krw']), ('TWO_PERSON_REQUIRED', 0))

    def test_known_prohibitions_precede_zero_claim_and_missing_quote_is_unsupported(self):
        fixture = build_fixture(primary_cash=80_000)
        _, _, current, day = fixture
        extras = [source_spec(current, 'P', PRIMARY_A), source_spec(current, 'T', FOREIGN),
                  source_spec(current, 'fee', SHARED, 'platform')]
        spec = orders(current, day, extras=extras,
                      a_sources=[{'source_id': source_id, 'requested_ceiling_krw': 80_000}
                                 for source_id in ('P', 'T', 'fee')])
        report = self.run_fixture(fixture, spec, [grant(A, 'P', 80_000), grant(B, 'S', 80_000)])
        self.assert_complete(report)
        outcomes = [(row['source_id'], row['reason']) for row in report['scenarios'][0]['attempts']]
        self.assertEqual(outcomes, [('P', None), ('S', 'CLAIM_SATISFIED'), ('T', 'BENEFICIARY_MISMATCH'),
                                    ('fee', 'SOURCE_CLASSIFICATION_INELIGIBLE'), ('S', None)])
        with patch.object(recovery, 'source_quotes', return_value=[]):
            self.assert_unsupported(self.run_fixture(fixture, spec), 'PRIMARY_QUOTE_UNAVAILABLE')

    def test_incomplete_anchor_receipt_and_policy_are_unsupported(self):
        doc, historical, current, day = build_fixture(20_000, historical_use=0)
        for change in ('missing anchor', 'receipt authority', 'policy drift'):
            with self.subTest(change=change):
                edit = copy.deepcopy(doc)
                entries = edit['overlay']['journal']
                if change == 'missing anchor':
                    # Both selected attempts would yield zero. History is
                    # mandatory even when no potential posting reaches approval.
                    entries = [row for row in entries if row['overlay_id'] != 'sim-a-default:default']
                    reason = 'APPROVAL_HISTORY_DEFAULT_LINK'
                elif change == 'receipt authority':
                    edit['payload']['receipts']['sim-a-default']['receipt']['recovery_authority']['principal_krw'] += 1
                    edit['payload_sha256'] = recovery.sha(edit['payload'])
                    reason = 'APPROVAL_HISTORY_DEFAULT_MISMATCH'
                else:
                    anchor = next(row for row in entries if row['overlay_id'] == 'sim-a-default:default')
                    anchor['payload']['policy']['two_person_threshold_krw'] += 1
                    reason = 'RECOVERY_POLICY_MISMATCH'
                edit['overlay'] = overlay.build_section(entries)
                audit = audit_workspace_bytes(store.canonical_bytes(edit), workspace=store.FILE_NAME,
                                             fixtures=compare.fixture_set(historical))
                self.assertTrue(audit['ok'], audit)
                report = self.run_fixture((edit, historical, current, day), orders(current, day))
                self.assert_unsupported(report, reason)
                self.assertTrue(report['audit']['ok'])

    def test_recourse_consumption_and_resolved_holder_are_preserved(self):
        fixture = build_fixture(historical_use=20_000, recourse=True, resolved=True)
        _, _, current, day = fixture
        report = self.run_fixture(fixture, orders(current, day),
                                  [grant(ref, 'S', amount) for ref in (A, B) for amount in (20_000, 80_000)])
        self.assert_complete(report)
        source = report['scenarios'][0]['sources']['S']['opening']
        self.assertEqual((source['historical_advance_recovery_krw'], source['historical_slice_recourse_krw'],
                          source['H_holder_protected_krw'], source['available_krw']), (20_000, 10_000, 20_000, 100_000))
        history = report['approval_history']
        self.assertEqual(history['advances'][A]['accepted_total_krw'], 80_000)
        shared, = [row for row in history['standalone_slice_buckets'] if row['claim_id'] == SHARED]
        self.assertEqual(shared['accepted_total_krw'], 60_000)

    def test_interest_first_and_tick_attached_post_writeoff(self):
        for written_off in (False, True):
            with self.subTest(written_off=written_off):
                fixture = build_fixture(accrue=True, writeoff=written_off)
                _, _, current, day = fixture
                report = self.run_fixture(fixture, orders(current, day, a=5_000),
                                          [grant(A, 'S', 5_000), grant(B, 'S', 80_000)])
                self.assert_complete(report)
                scenario = report['scenarios'][0]
                first = scenario['attempts'][0]
                self.assertEqual(first['recovery_krw'], 5_000)
                self.assertEqual(first['opening']['claim_krw'] - first['closing']['claim_krw'], 5_000)
                self.assertEqual(scenario['advances'][A]['f04_phase'], 'DEFAULTED')
                self.assertEqual(scenario['starting_f04_digest'], scenario['closing_f04_digest'])
                if written_off:
                    self.assertEqual(first['phase'], 'POST_WRITEOFF')
                    self.assertIsNone(first['allocation'])
                    self.assertEqual(first['approval']['historical_accepted_krw'], 80_000)
                    commands = report['approval_history']['advances'][A]['commands']
                    self.assertEqual(commands, [{'overlay_id': 'tick-writeoff-a', 'command': 'post_writeoff',
                                                 'amount_krw': 80_000}])
                else:
                    self.assertEqual(first['phase'], 'POST_DEFAULT')
                    # Independent calculation against the drawn amount,
                    # 60 standard days and 15 overdue days from the fixture.
                    interest = 80_000 * 700 * 60 // 3_650_000
                    default = 80_000 * 1_000 * 15 // 3_650_000
                    self.assertEqual(first['allocation'], {'default_interest_krw': default, 'interest_krw': interest,
                                                          'principal_krw': 5_000 - default - interest})


if __name__ == '__main__':
    unittest.main()
