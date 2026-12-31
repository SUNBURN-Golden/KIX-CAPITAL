"""Process-local metrics, health, and the opt-in JSONL event log."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from http.client import HTTPConnection
from pathlib import Path

from capital import margin
from capital.auth import OP_ORDER
from capital.export import SECTION_IDS
from capital.observability import (
    EVENT_LOG_KEYS, EVENT_LOG_MAX_BYTES, LATENCY_MS, Observability,
)
from capital.producer import PinnedFsmProducer
from capital.server import make_server, route_label, route_labels
from capital.service import digest
from capital.store import WorkspaceError
from scripts.seed_overlay_recovery import distribute
from scripts.seed_overlay_slices import APPROVALS
from tests.test_overlay import draw_book
from tests.test_provider_capture_recon import command as fact_command, payload as fact_payload
from tests.test_repayment_posting import body as repayment_body

ROOT = Path(__file__).resolve().parents[1]
BUCKETS = ('le_5', 'le_25', 'le_100', 'le_500', 'le_2500', 'gt_2500')
OVERLAY_ROUTE = '/api/overlay/commands'
OVERLAY_OPERATIONS = (
    'advance_day', 'post_repayment', 'post_recovery', 'post_writeoff',
    'record_acceleration', 'register_slice', 'open_slice', 'impair_slice',
    'post_slice_recourse', 'resolve_slice', 'void_slice', 'record_external_fact', 'extend_maturity', 'other',
)
OVERLAY_OUTCOMES = (
    'NEW_SUCCESS', 'REPLAY', 'CONFLICT', 'REFUSAL', 'CAPACITY', 'PERSISTENCE_FAILURE',
)


def _http_zeros():
    labels = tuple(route_labels()) + ('other',)
    return {label: {'2xx': 0, '4xx': 0, '5xx': 0} for label in labels}


def _overlay_zeros():
    return {operation: dict.fromkeys(OVERLAY_OUTCOMES, 0) for operation in OVERLAY_OPERATIONS}


class ObservabilityUnitTests(unittest.TestCase):
    def test_overlay_snapshot_detaches_every_row(self):
        obs = Observability()
        snapshot = obs.snapshot()['counters']['overlay_commands']
        self.assertEqual(snapshot, _overlay_zeros())
        obs.record_overlay_command('advance_day', 'NEW_SUCCESS')
        self.assertEqual(snapshot, _overlay_zeros())
        for row in snapshot.values():
            row['REFUSAL'] += 1
        expected = _overlay_zeros()
        expected['advance_day']['NEW_SUCCESS'] = 1
        self.assertEqual(obs.snapshot()['counters']['overlay_commands'], expected)

    def test_latency_buckets_are_fixed_and_exclusive(self):
        self.assertEqual(LATENCY_MS, (5, 25, 100, 500, 2500))
        self.assertEqual(tuple(f'le_{bound}' for bound in LATENCY_MS) + ('gt_2500',), BUCKETS)
        obs = Observability(routes=('/api/commands',))
        samples = (0, 5, 6, 25, 26, 100, 101, 500, 501, 2500, 2501)
        for elapsed in samples:
            obs.record_http('/api/commands', 200, None, None, elapsed)
        hist = obs.snapshot()['latency_ms']['/api/commands']
        self.assertEqual(set(hist), set(BUCKETS) | {'count', 'max_ms'})
        self.assertEqual(hist['le_5'], 2)
        self.assertEqual(hist['le_25'], 2)
        self.assertEqual(hist['le_100'], 2)
        self.assertEqual(hist['le_500'], 2)
        self.assertEqual(hist['le_2500'], 2)
        self.assertEqual(hist['gt_2500'], 1)
        self.assertEqual(hist['count'], len(samples))
        self.assertEqual(hist['count'], sum(hist[key] for key in BUCKETS))
        self.assertEqual(hist['max_ms'], 2501)
        obs.close()

    def test_unknown_op_and_route_collapse_and_unsafe_codes_do_not(self):
        obs = Observability(routes=('/api/commands',))
        obs.record_command('not-a-real-op', 'REJECTED', 'UNSUPPORTED_OPERATION')
        obs.record_command('offer', 'REJECTED', 'token-looking-value')
        obs.record_http('/api/not-a-route', 404, 'NOT_FOUND', None, 1)
        snap = obs.snapshot()
        self.assertEqual(set(snap['counters']['commands']), set(OP_ORDER) | {'other'})
        self.assertEqual(snap['counters']['commands']['other']['REJECTED'], 1)
        self.assertNotIn('not-a-real-op', snap['counters']['commands'])
        self.assertEqual(snap['counters']['rejections']['UNSUPPORTED_OPERATION'], 1)
        self.assertEqual(snap['counters']['rejections']['other'], 1)
        self.assertNotIn('token-looking-value', json.dumps(snap))
        self.assertNotIn('/api/not-a-route', snap['counters']['http_requests'])
        self.assertEqual(snap['counters']['http_requests']['other']['4xx'], 1)
        self.assertFalse(snap['counters']['event_log']['enabled'])
        self.assertEqual(snap['counters']['event_log']['max_bytes'], EVENT_LOG_MAX_BYTES)
        obs.close()
        obs.close()

    def test_event_log_lines_have_the_fixed_keys_and_drop_at_the_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'events.jsonl')
            obs = Observability(path, routes=('/api/commands',))
            obs.record_http('/api/commands', 200, None, 'obs-offer', 3)
            obs.max_bytes = os.path.getsize(path)
            obs.record_http('/api/commands', 404, 'NOT_FOUND', 'obs-miss', 4)
            snap = obs.snapshot()
            self.assertEqual(snap['counters']['event_log']['written'], 1)
            self.assertEqual(snap['counters']['event_log']['dropped'], 1)
            self.assertEqual(snap['counters']['event_log']['errors'], 0)
            obs.close()
            lines = Path(path).read_text(encoding='utf-8').splitlines()
            self.assertEqual(len(lines), 1)
            row = json.loads(lines[0])
            self.assertEqual(EVENT_LOG_KEYS, ('time', 'route', 'status', 'code', 'operation_id'))
            self.assertEqual(set(row), set(EVENT_LOG_KEYS))
            self.assertEqual(list(row), list(EVENT_LOG_KEYS))
            self.assertRegex(row['time'], r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z\Z')
            self.assertEqual(row['route'], '/api/commands')
            self.assertEqual(row['status'], 200)
            self.assertIsNone(row['code'])
            self.assertEqual(row['operation_id'], 'obs-offer')

    def test_unwritable_event_log_increments_errors_and_does_not_raise(self):
        obs = Observability('/nonexistent-dir/x.jsonl', routes=('/api/commands',))
        obs.record_http('/api/commands', 200, None, 'obs-offer', 1)
        snap = obs.snapshot()
        self.assertTrue(snap['counters']['event_log']['enabled'])
        self.assertGreaterEqual(snap['counters']['event_log']['errors'], 1)
        self.assertEqual(snap['counters']['event_log']['written'], 0)
        self.assertEqual(snap['counters']['http_requests']['/api/commands']['2xx'], 1)
        obs.close()

    def test_route_label_keeps_a_closed_set(self):
        self.assertEqual(route_label('/api/metrics'), '/api/metrics')
        self.assertEqual(route_label('/api/health'), '/api/health')
        self.assertEqual(route_label('/api/operations/obs-offer'), '/api/operations/')
        self.assertEqual(route_label('/api/export/manifest'), '/api/export/manifest')
        self.assertEqual(route_label('/api/commands'), '/api/commands')
        self.assertEqual(route_label('/api/nope'), 'other')
        self.assertEqual(route_label('/api/metrics/extra'), 'other')
        self.assertEqual(route_label('/'), 'other')
        self.assertNotIn('/api/nope', route_labels())

    def test_event_log_flag_is_optional(self):
        proc = subprocess.run(
            [sys.executable, '-m', 'capital.server', '--help'],
            cwd=ROOT, capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('--event-log', proc.stdout)


class ObservabilityHttpTests(unittest.TestCase):
    def start(self, event_log=None, **server_options):
        self.server = make_server(0, event_log=event_log, **server_options)
        self.port = self.server.server_port
        self.worker = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.worker.start()

    def stop(self):
        server = getattr(self, 'server', None)
        if server is None:
            return
        server.shutdown()
        server.server_close()
        self.worker.join(timeout=2)
        self.server = None

    def tearDown(self):
        self.stop()

    def request(self, method, path, body=None, headers=None):
        client = HTTPConnection('127.0.0.1', self.port, timeout=5)
        client.request(method, path, body=body, headers=headers or {})
        response = client.getresponse()
        raw, status = response.read(), response.status
        client.close()
        return status, raw

    def state(self):
        status, raw = self.request('GET', '/api/state')
        self.assertEqual(status, 200, raw)
        return json.loads(raw)

    def command(self, instance, token, op, args, key, advance):
        body = {
            'instance_id': instance, 'operation_id': key, 'op': op,
            'advance_id': advance, 'args': args,
        }
        status, raw = self.request('POST', '/api/commands', json.dumps(body), {
            'Content-Type': 'application/json', 'X-Capital-Token': token,
        })
        self.assertEqual(status, 200, raw)
        return json.loads(raw)

    def metrics(self):
        status, raw = self.request('GET', '/api/metrics')
        self.assertEqual(status, 200, raw)
        return json.loads(raw)

    def overlay_attempt(self, body, cell, *, status=200, error=None, token=None):
        expected = self.metrics()['counters']['overlay_commands']
        payload = body if type(body) is bytes else json.dumps(body)
        headers = {
            'Content-Type': 'application/json',
            'X-Capital-Token': token or self.server.authorizer.token_for('organizer'),
        }
        actual, raw = self.request('POST', OVERLAY_ROUTE, payload, headers)
        self.assertEqual(actual, status, raw)
        if cell:
            operation, outcome = cell
            expected[operation][outcome] += 1
        self.assertEqual(self.metrics()['counters']['overlay_commands'], expected)
        result = json.loads(raw)
        if status == 200:
            self.assertIs(result['transport_duplicate'], cell[1] == 'REPLAY')
        else:
            self.assertEqual(result['error'], error)
        return result

    def clock_body(self, key, start, end, **extra):
        return {'op': 'advance_day', 'instance_id': self.server.service.instance_id,
                'operation_id': key, 'from_sim_day': start, 'to_sim_day': end,
                'reason': 'SIMULATED-obs-clock-marker', **extra}

    def slice_registration(self):
        claim, payee, days = 'demo-delta-small', 'organizer', 60
        service = self.server.service
        quote = service.overlay_slices(claim, payee, days)['quote']
        return {'instance_id': service.instance_id, 'operation_id': 'slice-a', 'op': 'register_slice',
                'at_sim_day': 0, 'claim_id': claim, 'payee_label': payee,
                'slice_face_krw': service.slice_policy['threshold'] // 5,
                'holder_role': 'KIX_CAPITAL_LENDER', 'expected_days': days,
                'quote_ref': quote['result_digest'], 'approvals': APPROVALS}

    def settle(self):
        previous = None
        stable = 0
        deadline = time.monotonic() + 2
        snap = None
        while time.monotonic() < deadline:
            snap = self.server.service.observability.snapshot()
            token = json.dumps(snap['counters'], sort_keys=True)
            if token == previous:
                stable += 1
                if stable >= 2:
                    return snap
            else:
                stable = 0
                previous = token
            time.sleep(0.02)
        self.fail('observability counters did not settle')

    def assert_histogram(self, hist, expected_count):
        self.assertEqual(set(hist), set(BUCKETS) | {'count', 'max_ms'})
        self.assertEqual(hist['count'], sum(hist[key] for key in BUCKETS))
        self.assertEqual(hist['count'], expected_count)
        self.assertGreaterEqual(hist['max_ms'], 0)

    def test_http_counter_is_visible_before_response_headers(self):
        self.start()
        handler = self.server.RequestHandlerClass
        original_end_headers = handler.end_headers
        counters_at_headers = []

        def capture_headers(request):
            counters_at_headers.append(
                self.server.observability.snapshot()['counters']['http_requests'])
            return original_end_headers(request)

        with patch.object(handler, 'end_headers', capture_headers):
            self.assertEqual(self.request('GET', '/api/decisions')[0], 200)
            status, raw = self.request('GET', '/api/metrics')

        self.assertEqual(status, 200)
        self.assertEqual(counters_at_headers[0]['/api/decisions']['2xx'], 1)
        self.assertEqual(counters_at_headers[1]['/api/metrics']['2xx'], 1)
        metrics = json.loads(raw)['counters']['http_requests']
        self.assertEqual(metrics['/api/decisions']['2xx'], 1)
        self.assertEqual(metrics['/api/metrics']['2xx'], 0)

    def test_clock_outcomes_and_pre_dispatch_refusals(self):
        events = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'events.jsonl'
        self.start(event_log=events)
        self.assertEqual(self.metrics()['counters']['overlay_commands'], _overlay_zeros())
        tick = self.clock_body('obs-tick', 0, 1)
        self.overlay_attempt(tick, ('advance_day', 'NEW_SUCCESS'))
        self.overlay_attempt(tick, ('advance_day', 'REPLAY'))
        self.overlay_attempt({**tick, 'to_sim_day': 2}, ('advance_day', 'CONFLICT'),
                             status=409, error='IDEMPOTENCY_CONFLICT')
        self.overlay_attempt({**tick, 'operation_id': 'obs-stale'}, ('advance_day', 'REFUSAL'),
                             status=409, error='SIM_CLOCK_STALE')
        self.overlay_attempt(b'{', None, status=400, error='INVALID_JSON')
        observer = self.server.authorizer.bind_role('observer')
        self.overlay_attempt(tick, None, status=403, error='ROLE_FORBIDDEN', token=observer)
        missing = {key: value for key, value in tick.items() if key != 'op'}
        for body, code in (
            (missing, 'INVALID_COMMAND'),
            ({**tick, 'op': ['SIMULATED-unknown-marker']}, 'UNSUPPORTED_OPERATION'),
            ({**tick, 'op': 'SIMULATED-unknown-marker'}, 'UNSUPPORTED_OPERATION'),
        ):
            with self.subTest(body=body):
                self.overlay_attempt(body, ('other', 'REFUSAL'), status=400, error=code)
        metrics = self.metrics()
        self.assertEqual(metrics['counters']['http_requests'][OVERLAY_ROUTE], {
            '2xx': 2, '4xx': 7, '5xx': 0,
        })
        self.assertNotIn('SIMULATED-unknown-marker', json.dumps(metrics))
        rows = [json.loads(line) for line in events.read_text().splitlines()]
        for row in rows:
            self.assertEqual(set(row), {'time', 'route', 'status', 'code', 'operation_id'})
        self.assertEqual([(row['status'], row['code']) for row in rows if row['route'] == OVERLAY_ROUTE], [
            (200, None), (200, None), (409, 'IDEMPOTENCY_CONFLICT'), (409, 'SIM_CLOCK_STALE'),
            (400, 'INVALID_JSON'), (403, 'ROLE_FORBIDDEN'), (400, 'INVALID_COMMAND'),
            (400, 'UNSUPPORTED_OPERATION'), (400, 'UNSUPPORTED_OPERATION'),
        ])

    def test_recovery_and_tick_with_nested_writeoff(self):
        source = margin.ScenarioReplaySource()
        self.start(producer=PinnedFsmProducer(fixtures=source))
        service = self.server.service
        draw_book(service)
        self.overlay_attempt(self.clock_body('obs-recovery-day10', 0, 10), ('advance_day', 'NEW_SUCCESS'))
        token = self.server.authorizer.token_for('organizer')
        result = self.command(service.instance_id, token, 'default', {}, 'obs-default', 'sim-a')
        self.assertEqual(result['outcome'], 'ACCEPTED')
        distribute(source, 'sim-committed')
        status, raw = self.request('GET', '/api/overlay')
        self.assertEqual(status, 200, raw)
        row = json.loads(raw)['recovery']['advances'][0]
        quote = next(q for q in row['quotes'] if q['source_ref']['claim_id'] == 'sim-committed')
        recovery = {'instance_id': service.instance_id, 'op': 'post_recovery',
                    'operation_id': 'obs-recovery', 'at_sim_day': 10, 'advance_ref': 'sim-a',
                    'amount_krw': 1000, 'source_ref': quote['source_ref'], 'quote_ref': quote['quote_ref']}
        first = self.overlay_attempt(recovery, ('post_recovery', 'NEW_SUCCESS'))
        replay = self.overlay_attempt(recovery, ('post_recovery', 'REPLAY'))
        self.assertEqual(replay['entry'], first['entry'])
        self.overlay_attempt({**recovery, 'amount_krw': 1001}, ('post_recovery', 'CONFLICT'),
                             status=409, error='IDEMPOTENCY_CONFLICT')
        stop = row['writeoff_sim_day']
        writeoff = {'operation_id': 'obs-writeoff', 'advance_ref': 'sim-a', 'at_sim_day': stop,
                    'setoff_declined_reason': 'SIMULATED_DECLINED'}
        tick = self.clock_body('obs-writeoff-tick', 10, stop, writeoff=writeoff)
        self.overlay_attempt(tick, ('advance_day', 'NEW_SUCCESS'))
        self.overlay_attempt(tick, ('advance_day', 'REPLAY'))
        self.assertEqual(service.overlay_state('obs-writeoff')['operation']['op'], 'post_writeoff')
        self.overlay_attempt({**recovery, 'operation_id': 'obs-stale-recovery'}, ('post_recovery', 'REFUSAL'),
                             status=409, error='SIM_CLOCK_STALE')

    def test_slice_registration_open_and_registry_cas(self):
        self.start(producer=PinnedFsmProducer(fixtures=margin.ScenarioReplaySource()))
        register = self.slice_registration()
        first = self.overlay_attempt(register, ('register_slice', 'NEW_SUCCESS'))
        replay = self.overlay_attempt(register, ('register_slice', 'REPLAY'))
        self.assertEqual(replay['entry'], first['entry'])
        self.overlay_attempt({**register, 'slice_face_krw': register['slice_face_krw'] + 1},
                             ('register_slice', 'CONFLICT'), status=409, error='IDEMPOTENCY_CONFLICT')
        opening = {'instance_id': register['instance_id'], 'operation_id': 'obs-open-slice', 'op': 'open_slice',
                   'at_sim_day': 0, 'slice_id': 'slice-a', 'approvals': APPROVALS,
                   'expected_after_journal_index': 1}
        self.overlay_attempt(opening, ('open_slice', 'REFUSAL'), status=409, error='REGISTRY_STALE_CAS')
        opening['expected_after_journal_index'] = 0
        first = self.overlay_attempt(opening, ('open_slice', 'NEW_SUCCESS'))
        replay = self.overlay_attempt(opening, ('open_slice', 'REPLAY'))
        self.assertEqual(replay['entry'], first['entry'])
        metrics = json.dumps(self.metrics())
        for marker in (register['claim_id'], str(register['slice_face_krw']), 'slice-a',
                       'approver_label', *(entry['approver_label'] for entry in APPROVALS)):
            self.assertNotIn(marker, metrics)

    def test_generated_overlay_id_collisions_are_conflicts(self):
        self.start(producer=PinnedFsmProducer(fixtures=margin.ScenarioReplaySource()))
        service = self.server.service
        fact = fact_payload(sim_day=0, effective_sim_day=0, captured_sim_day=0)
        for operation_id in ('slice-a', 'obs-tick'):
            self.overlay_attempt(fact_command(service, f'{operation_id}:terms', fact, at_sim_day=0),
                                 ('record_external_fact', 'NEW_SUCCESS'))
        workspace = service.storage.load()
        entries = json.dumps(service.overlay_entries)
        for body in (self.slice_registration(), self.clock_body('obs-tick', 0, 1)):
            with self.subTest(op=body['op']):
                self.overlay_attempt(body, (body['op'], 'CONFLICT'), status=409, error='IDEMPOTENCY_CONFLICT')
                self.assertEqual(service.storage.load(), workspace)
                self.assertEqual(json.dumps(service.overlay_entries), entries)

    def test_clock_receipts_ignore_external_facts_with_interest_prefix(self):
        for fact_day in (0, 7):
            with self.subTest(fact_day=fact_day):
                self.start()
                try:
                    service = self.server.service
                    draw_book(service)
                    operation_id = 'obs-interest-prefix'
                    tick = self.clock_body(operation_id, 0, 7)
                    fact = fact_command(
                        service, f'{operation_id}:interest:sim-fact-only',
                        fact_payload(sim_day=fact_day, effective_sim_day=fact_day, captured_sim_day=fact_day),
                        at_sim_day=fact_day)
                    if fact_day == 0:
                        self.overlay_attempt(fact, ('record_external_fact', 'NEW_SUCCESS'))
                    first = self.overlay_attempt(tick, ('advance_day', 'NEW_SUCCESS'))
                    self.assertEqual([posting['advance_id'] for posting in first['postings']], ['sim-a'])
                    if fact_day == 7:
                        self.overlay_attempt(fact, ('record_external_fact', 'NEW_SUCCESS'))

                    workspace = service.storage.load()
                    replay = self.overlay_attempt(tick, ('advance_day', 'REPLAY'))
                    self.assertEqual(replay['postings'], first['postings'])
                    status, raw = self.request('GET', f'/api/overlay?operation_id={operation_id}')
                    self.assertEqual(status, 200, raw)
                    self.assertEqual(json.loads(raw)['operation']['postings'], first['postings'])
                    self.assertEqual(service.storage.load(), workspace)
                finally:
                    self.stop()

    def test_clock_receipts_ignore_external_facts_with_terms_id(self):
        for fact_day in (1, 2):
            with self.subTest(fact_day=fact_day):
                self.start()
                try:
                    service = self.server.service
                    bind_tick = self.clock_body('obs-bind-tick', 0, 1)
                    first = self.overlay_attempt(bind_tick, ('advance_day', 'NEW_SUCCESS'))
                    self.assertIs(first['terms_bound_by_this_command'], True)
                    later_id = 'obs-later-tick'
                    later = self.clock_body(later_id, 1, 2)
                    fact = fact_command(
                        service, f'{later_id}:terms',
                        fact_payload(sim_day=fact_day, effective_sim_day=fact_day, captured_sim_day=fact_day),
                        at_sim_day=fact_day)
                    if fact_day == 1:
                        self.overlay_attempt(fact, ('record_external_fact', 'NEW_SUCCESS'))
                    second = self.overlay_attempt(later, ('advance_day', 'NEW_SUCCESS'))
                    self.assertIs(second['terms_bound_by_this_command'], False)
                    if fact_day == 2:
                        self.overlay_attempt(fact, ('record_external_fact', 'NEW_SUCCESS'))

                    workspace = service.storage.load()
                    replay = self.overlay_attempt(later, ('advance_day', 'REPLAY'))
                    self.assertIs(replay['terms_bound_by_this_command'], False)
                    self.assertEqual(replay['postings'], second['postings'])
                    status, raw = self.request('GET', f'/api/overlay?operation_id={later_id}')
                    self.assertEqual(status, 200, raw)
                    lookup = json.loads(raw)['operation']
                    self.assertIs(lookup['terms_bound_by_this_command'], False)
                    self.assertEqual(lookup['postings'], second['postings'])
                    status, raw = self.request('GET', f'/api/overlay?operation_id={later_id}:terms')
                    self.assertEqual(status, 200, raw)
                    self.assertEqual(json.loads(raw)['operation']['op'], 'record_external_fact')
                    first_replay = self.overlay_attempt(bind_tick, ('advance_day', 'REPLAY'))
                    self.assertIs(first_replay['terms_bound_by_this_command'], True)
                    status, raw = self.request('GET', '/api/overlay?operation_id=obs-bind-tick')
                    self.assertEqual(status, 200, raw)
                    self.assertIs(json.loads(raw)['operation']['terms_bound_by_this_command'], True)
                    self.assertEqual(service.storage.load(), workspace)
                finally:
                    self.stop()

    def test_external_fact_replay_and_conflict_after_tick(self):
        self.start()
        service = self.server.service
        self.overlay_attempt(self.clock_body('obs-fact-day7', 0, 7), ('advance_day', 'NEW_SUCCESS'))
        body = fact_command(service, 'obs-fact')
        first = self.overlay_attempt(body, ('record_external_fact', 'NEW_SUCCESS'))
        self.overlay_attempt(self.clock_body('obs-fact-day8', 7, 8), ('advance_day', 'NEW_SUCCESS'))
        before = json.dumps(service.overlay_entries)
        replay = self.overlay_attempt(body, ('record_external_fact', 'REPLAY'))
        self.assertEqual(replay['entry'], first['entry'])
        self.overlay_attempt({**body, 'payload': fact_payload(amount_krw=1)},
                             ('record_external_fact', 'CONFLICT'), status=409, error='FACT_IDEMPOTENCY_CONFLICT')
        self.assertEqual(json.dumps(service.overlay_entries), before)

    def test_principal_repayment_replay_restart_and_direct_f04_counts(self):
        workspace = self.enterContext(tempfile.TemporaryDirectory())
        self.start(workspace=workspace)
        service = self.server.service
        advance, amount = 'sim-obs-principal', 5234
        draw_book(service, advance=advance)
        self.overlay_attempt(self.clock_body('obs-repay-day1', 0, 1), ('advance_day', 'NEW_SUCCESS'))
        body = repayment_body(service, 'obs-principal', amount, advance=advance, evidence_ref='sim-obs-body-marker')
        legacy = self.metrics()['counters']['commands']
        journal_len, receipt_ids = len(service.machine.export_journal()), set(service.receipts)
        first = self.overlay_attempt(body, ('post_repayment', 'NEW_SUCCESS'))
        self.assertGreater(first['allocation']['principal_krw'], 0)
        self.assertIs(first['f04_journal_written'], True)
        f04_id = first['f04']['operation_id']
        journal = service.machine.export_journal()
        self.assertEqual(len(journal), journal_len + 1)
        self.assertEqual((journal[-1]['op'], journal[-1]['idempotency_key']), ('repay', f04_id))
        self.assertEqual(set(service.receipts) - receipt_ids, {f04_id})
        self.assertEqual(self.metrics()['counters']['commands'], legacy)

        def book_state():
            current = self.server.service
            return (current.storage.path.read_bytes(), current.machine.export_journal(),
                    {key: entry['fingerprint'] for key, entry in current.receipts.items()},
                    current.machine.state_digest(), current.overlay_state()['overlay_state_digest'],
                    current.export_manifest()['content_digest'])

        saved = book_state()
        metrics = json.dumps(self.metrics())
        for marker in (advance, 'sim-committed', str(amount), body['operation_id'], f04_id,
                       body['evidence_ref'], self.server.authorizer.token_for('organizer')):
            self.assertNotIn(marker, metrics)
        self.assertEqual(book_state(), saved)
        replay = self.overlay_attempt(body, ('post_repayment', 'REPLAY'))
        self.assertEqual(replay['f04'], first['f04'])
        self.assertEqual(replay['allocation'], first['allocation'])
        self.overlay_attempt({**body, 'amount_krw': amount + 1}, ('post_repayment', 'CONFLICT'),
                             status=409, error='IDEMPOTENCY_CONFLICT')
        self.assertEqual(self.metrics()['counters']['commands'], legacy)
        self.assertEqual(book_state(), saved)

        self.stop()
        self.start(workspace=workspace)
        service = self.server.service
        self.assertNotEqual(service.instance_id, body['instance_id'])
        self.assertEqual(self.metrics()['counters']['overlay_commands'], _overlay_zeros())
        replay = self.overlay_attempt({**body, 'instance_id': service.instance_id}, ('post_repayment', 'REPLAY'))
        self.assertEqual(replay['f04'], first['f04'])
        self.assertEqual(replay['allocation'], first['allocation'])
        self.assertEqual(book_state(), saved)

        counters = self.metrics()['counters']
        expected_legacy = counters['commands']
        token = self.server.authorizer.token_for('organizer')
        for duplicate in (False, True):
            direct = self.command(service.instance_id, token, 'repay', {'amount': 25, 'sequence': 2},
                                  'obs-direct-f04', advance)
            self.assertEqual(direct['outcome'], 'ACCEPTED')
            self.assertIs(direct['transport_duplicate'], duplicate)
            expected_legacy['repay']['ACCEPTED'] += 1
            current = self.metrics()['counters']
            self.assertEqual(current['commands'], expected_legacy)
            self.assertEqual(current['overlay_commands'], counters['overlay_commands'])

    def test_capacity_and_repayment_business_limit(self):
        self.start()
        service = self.server.service
        draw_book(service)
        self.overlay_attempt(self.clock_body('obs-fill-clock', 0, 1), ('advance_day', 'NEW_SUCCESS'))
        before = json.dumps(service.overlay_entries)
        with patch.dict(service.overlay_bounds, {'OVERLAY_MAX_ENTRIES': len(service.overlay_entries)}):
            self.overlay_attempt(self.clock_body('obs-over-capacity', 1, 2), ('advance_day', 'CAPACITY'),
                                 status=409, error='SIMULATION_CAPACITY')
        due = service.overlay_state()['advances'][0]['interest_due_krw']
        amount = due + 90000 + service.repayment_bounds['unapplied_max_krw_per_advance'] + 1
        self.overlay_attempt(repayment_body(service, 'obs-business-limit', amount), ('post_repayment', 'REFUSAL'),
                             status=409, error='REPAYMENT_UNAPPLIED_CAP')
        self.assertEqual(json.dumps(service.overlay_entries), before)

    def test_save_failures_and_degraded_workspace_attempt(self):
        for op in ('advance_day', 'post_repayment'):
            with self.subTest(op=op):
                self.start(workspace=self.enterContext(tempfile.TemporaryDirectory()))
                service = self.server.service
                draw_book(service)
                self.overlay_attempt(self.clock_body('obs-day1', 0, 1), ('advance_day', 'NEW_SUCCESS'))
                body = (self.clock_body('obs-failed-tick', 1, 2) if op == 'advance_day'
                        else repayment_body(service, 'obs-failed-repay', 5000))
                journal, receipts, entries = (
                    service.machine.export_journal(), json.dumps(service.receipts), json.dumps(service.overlay_entries))
                data = service.storage.path.read_bytes()
                legacy = self.metrics()['counters']['commands']
                real_unlink = os.unlink

                def fail_replace(source, target):
                    self.assertEqual(target, service.storage.path)
                    payload = json.loads(source.read_bytes())['payload']
                    if op == 'post_repayment':
                        self.assertEqual(len(payload['journal']), len(journal) + 1)
                        self.assertEqual(payload['journal'][-1]['op'], 'repay')
                        self.assertIn(payload['journal'][-1]['idempotency_key'], payload['receipts'])
                    raise PermissionError('SIMULATED workspace replace failure')

                def fail_cleanup(path):
                    if replace.called and path == replace.call_args.args[0]:
                        raise PermissionError('SIMULATED workspace cleanup failure')
                    return real_unlink(path)

                with (patch('capital.store.os.replace', side_effect=fail_replace) as replace,
                      patch('capital.store.os.unlink', side_effect=fail_cleanup) as unlink):
                    self.overlay_attempt(body, (op, 'PERSISTENCE_FAILURE'), status=503, error='WORKSPACE_WRITE_FAILED')
                    self.overlay_attempt(body, (op, 'REFUSAL'), status=503, error='WORKSPACE_WRITE_FAILED')
                replace.assert_called_once()
                self.assertEqual(unlink.call_count, 2)
                unlink.assert_called_with(replace.call_args.args[0])
                self.assertEqual(service.machine.export_journal(), journal)
                self.assertEqual(json.dumps(service.receipts), receipts)
                self.assertEqual(json.dumps(service.overlay_entries), entries)
                self.assertEqual(service.storage.path.read_bytes(), data)
                counters = self.metrics()['counters']
                self.assertEqual(counters['commands'], legacy)
                self.assertEqual(counters['http_requests'][OVERLAY_ROUTE], {'2xx': 1, '4xx': 0, '5xx': 2})
                self.stop()

    def test_scripted_journey_counters_match_and_do_not_touch_the_book(self):
        self.start()
        view = self.state()
        instance, token = view['instance_id'], view['local_token']
        advance = 'sim-obs-journey'
        offer = self.command(instance, token, 'offer', {'fixture_id': 'sim-committed', 'amount': 60000}, 'obs-offer', advance)
        self.assertEqual(offer['outcome'], 'ACCEPTED')
        self.command(instance, token, 'approve', {}, 'obs-approve', advance)
        self.command(instance, token, 'bind_settlement', {}, 'obs-bind', advance)
        self.command(instance, token, 'draw', {}, 'obs-draw', advance)
        refused = self.command(instance, token, 'close', {}, 'obs-close', advance)
        self.assertEqual((refused['outcome'], refused['error']), ('REJECTED', 'OUTSTANDING_REMAINS'))
        self.command(instance, token, 'repay', {'amount': 60000, 'sequence': 1}, 'obs-repay', advance)
        closed = self.command(instance, token, 'close', {}, 'obs-close-2', advance)
        self.assertEqual(closed['result']['credit']['phase'], 'CLOSED')
        status, raw = self.request('GET', f'/api/operations/obs-absent?instance_id={instance}')
        self.assertEqual(status, 200, raw)
        self.assertEqual(json.loads(raw)['outcome'], 'UNKNOWN')
        observer = self.server.authorizer.bind_role('observer')
        auditor = self.server.authorizer.bind_role('auditor')
        status, raw = self.request('GET', '/api/health', headers={'X-Capital-Token': observer})
        self.assertEqual(status, 200, raw)
        health = json.loads(raw)
        self.assertEqual(set(health), {'status', 'uptime_seconds', 'workspace_status', 'mode'})
        self.assertEqual(health['status'], 'ok')
        self.assertEqual(health['workspace_status'], 'ACTIVE')
        self.assertEqual(health['mode'], 'LOCAL_OBSERVABILITY')
        status, raw = self.request('GET', '/api/metrics', headers={'X-Capital-Token': observer})
        denied = json.loads(raw)
        self.assertEqual(status, 403, denied)
        self.assertEqual(denied['error'], 'ROLE_FORBIDDEN')
        self.assertEqual(denied['permission'], 'metrics:read')
        self.assertEqual(denied['role'], 'observer')
        status, raw = self.request('GET', '/api/nope')
        self.assertEqual((status, json.loads(raw)['error']), (404, 'NOT_FOUND'))
        self.settle()
        service = self.server.service
        digest_before = service.machine.state_digest()
        count_before = len(service.receipts)
        manifest_before = service.export_manifest()
        status, raw = self.request('GET', '/api/metrics', headers={'X-Capital-Token': token})
        self.assertEqual(status, 200, raw)
        metrics = json.loads(raw)
        self.assertEqual(metrics['mode'], 'LOCAL_OBSERVABILITY')
        self.assertEqual(metrics['label'], 'SIMULATED')
        self.assertEqual(metrics['instance_id'], instance)
        self.assertIs(metrics['funds_executed'], False)
        for field in ('external_exporters', 'tracing', 'alerting', 'network_sinks'):
            self.assertEqual(metrics[field], 'NOT_BOUND', field)
        self.assertEqual(set(metrics['workspace']), {'kind', 'status'})
        self.assertEqual(metrics['workspace'], {'kind': 'MEMORY', 'status': 'ACTIVE'})
        expected_commands = {op: {'ACCEPTED': 0, 'REJECTED': 0} for op in (*OP_ORDER, 'other')}
        for op in ('offer', 'approve', 'bind_settlement', 'draw', 'repay'):
            expected_commands[op]['ACCEPTED'] = 1
        expected_commands['close']['ACCEPTED'] = 1
        expected_commands['close']['REJECTED'] = 1
        self.assertEqual(metrics['counters']['commands'], expected_commands)
        self.assertEqual(metrics['counters']['rejections'], {
            'OUTSTANDING_REMAINS': 1,
            'ROLE_FORBIDDEN': 1,
            'NOT_FOUND': 1,
        })
        self.assertEqual(metrics['counters']['operation_lookups'], {'KNOWN': 0, 'UNKNOWN': 1})
        expected_http = _http_zeros()
        expected_http['/api/state']['2xx'] = 1
        expected_http['/api/commands']['2xx'] = 7
        expected_http['/api/operations/']['2xx'] = 1
        expected_http['/api/health']['2xx'] = 1
        expected_http['/api/metrics']['4xx'] = 1
        expected_http['other']['4xx'] = 1
        self.assertEqual(metrics['counters']['http_requests'], expected_http)
        self.assertEqual(metrics['counters']['http_requests']['/api/metrics']['2xx'], 0)
        for route, classes in expected_http.items():
            self.assert_histogram(
                metrics['latency_ms'][route], classes['2xx'] + classes['4xx'] + classes['5xx'])
        self.assertEqual(metrics['counters']['event_log'], {
            'enabled': False, 'written': 0, 'errors': 0, 'dropped': 0,
            'max_bytes': EVENT_LOG_MAX_BYTES,
        })
        blob = json.dumps(metrics)
        health_blob = json.dumps(health)
        for secret in (
            token, observer, auditor, advance, 'sim-committed', '60000',
            'obs-offer', 'obs-approve', 'obs-bind', 'obs-draw', 'obs-close',
            'obs-repay', 'obs-close-2', 'obs-absent',
        ):
            self.assertNotIn(secret, blob, secret)
            self.assertNotIn(secret, health_blob, secret)
        self.assertNotIn(instance, health_blob)
        self.assertEqual(service.machine.state_digest(), digest_before)
        self.assertEqual(len(service.receipts), count_before)
        self.assertNotIn('metrics', manifest_before['sections'])
        self.assertNotIn('health', manifest_before['sections'])
        self.assertEqual(set(manifest_before['sections']), set(SECTION_IDS))
        self.settle()
        status, raw = self.request('GET', '/api/metrics', headers={'X-Capital-Token': auditor})
        self.assertEqual(status, 200, raw)
        again = json.loads(raw)
        self.assertEqual(again['counters']['http_requests']['/api/metrics']['2xx'], 1)
        self.assertEqual(service.machine.state_digest(), digest_before)
        self.assertEqual(len(service.receipts), count_before)
        self.assertEqual(service.export_manifest()['content_digest'], manifest_before['content_digest'])
        status, raw = self.request('GET', '/api/state')
        self.assertEqual(status, 200, raw)
        after = json.loads(raw)
        self.assertEqual(after['state_digest'], digest_before)
        self.assertEqual(after['operation_count'], count_before)

    def test_unknown_command_lands_under_other(self):
        self.start()
        view = self.state()
        body = {
            'instance_id': view['instance_id'], 'operation_id': 'obs-unknown-op',
            'op': 'not-a-real-op', 'advance_id': 'sim-obs-other', 'args': {},
        }
        status, raw = self.request('POST', '/api/commands', json.dumps(body), {
            'Content-Type': 'application/json', 'X-Capital-Token': view['local_token'],
        })
        self.assertEqual((status, json.loads(raw)['error']), (400, 'UNSUPPORTED_OPERATION'))
        status, raw = self.request('GET', '/api/not-a-route')
        self.assertEqual(status, 404, raw)
        self.settle()
        snap = self.server.service.observability.snapshot()
        self.assertEqual(snap['counters']['commands']['other']['REJECTED'], 1)
        self.assertNotIn('not-a-real-op', snap['counters']['commands'])
        self.assertEqual(snap['counters']['rejections']['UNSUPPORTED_OPERATION'], 1)
        self.assertEqual(snap['counters']['rejections']['NOT_FOUND'], 1)
        self.assertNotIn('/api/not-a-route', snap['counters']['http_requests'])
        self.assertGreaterEqual(snap['counters']['http_requests']['other']['4xx'], 1)
        self.assertEqual(len(self.server.service.receipts), 0)

    def test_agent_cannot_read_metrics_or_health(self):
        self.start()
        agent = self.server.authorizer.bind_role('agent')
        for path, permission in (('/api/metrics', 'metrics:read'), ('/api/health', 'health:read')):
            status, raw = self.request('GET', path, headers={'X-Capital-Token': agent})
            body = json.loads(raw)
            self.assertEqual(status, 403, (path, body))
            self.assertEqual(body['error'], 'ROLE_FORBIDDEN')
            self.assertEqual(body['role'], 'agent')
            self.assertEqual(body['permission'], permission)

    def test_counters_stay_out_of_the_fingerprint_and_the_digest(self):
        self.start()
        view = self.state()
        advance = 'sim-obs-fp'
        args = {'fixture_id': 'sim-committed', 'amount': 1000}
        receipt = self.command(view['instance_id'], view['local_token'], 'offer', args, 'obs-fp', advance)
        self.assertEqual(receipt['outcome'], 'ACCEPTED')
        service = self.server.service
        fingerprint = service.receipts['obs-fp']['fingerprint']
        self.assertEqual(fingerprint, digest({
            'operation_id': 'obs-fp', 'op': 'offer', 'advance_id': advance, 'args': args,
        }))
        digest_before = service.machine.state_digest()
        for _ in range(3):
            self.request('GET', '/api/metrics')
            self.request('GET', '/api/health')
        self.settle()
        self.assertEqual(service.machine.state_digest(), digest_before)
        self.assertEqual(len(service.receipts), 1)
        self.assertEqual(service.receipts['obs-fp']['fingerprint'], fingerprint)
        self.assertEqual(service.observability.snapshot()['counters']['commands']['offer']['ACCEPTED'], 1)
        again = self.command(view['instance_id'], view['local_token'], 'offer', args, 'obs-fp', advance)
        self.assertIs(again['transport_duplicate'], True)
        self.settle()
        self.assertEqual(service.receipts['obs-fp']['fingerprint'], fingerprint)
        self.assertEqual(service.machine.state_digest(), digest_before)
        self.assertEqual(len(service.receipts), 1)
        self.assertEqual(service.observability.snapshot()['counters']['commands']['offer']['ACCEPTED'], 2)

    def test_persist_failure_is_not_a_command_outcome(self):
        self.start()
        view = self.state()

        def boom(_document):
            raise WorkspaceError('WORKSPACE_WRITE_FAILED')

        self.server.service.storage.save = boom
        body = {
            'instance_id': view['instance_id'], 'operation_id': 'obs-boom', 'op': 'offer',
            'advance_id': 'sim-obs-boom', 'args': {'fixture_id': 'sim-committed', 'amount': 1000},
        }
        status, raw = self.request('POST', '/api/commands', json.dumps(body), {
            'Content-Type': 'application/json', 'X-Capital-Token': view['local_token'],
        })
        self.assertEqual((status, json.loads(raw)['error']), (503, 'WORKSPACE_WRITE_FAILED'))
        self.settle()
        snap = self.server.service.observability.snapshot()
        self.assertEqual(snap['counters']['commands']['offer']['ACCEPTED'], 0)
        self.assertEqual(snap['counters']['commands']['offer']['REJECTED'], 0)
        self.assertEqual(snap['counters']['rejections']['WORKSPACE_WRITE_FAILED'], 1)
        status, raw = self.request('GET', '/api/health')
        self.assertEqual(status, 200, raw)
        health = json.loads(raw)
        self.assertEqual(health['status'], 'degraded')
        self.assertEqual(health['workspace_status'], 'WORKSPACE_WRITE_FAILED')

    def test_event_log_omits_bodies_and_a_bad_path_does_not_fail_the_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'pathleak7f3c9a.jsonl')
            self.start(event_log=path)
            view = self.state()
            advance = 'sim-argleak7f3c'
            receipt = self.command(
                view['instance_id'], view['local_token'], 'offer',
                {'fixture_id': 'sim-committed', 'amount': 424242}, 'opleak7f3c', advance)
            self.assertEqual(receipt['outcome'], 'ACCEPTED')
            status, raw = self.request('GET', '/api/nope')
            self.assertEqual(status, 404, raw)
            self.settle()
            text = Path(path).read_text(encoding='utf-8')
            lines = [line for line in text.splitlines() if line]
            self.assertGreaterEqual(len(lines), 2)
            for line in lines:
                row = json.loads(line)
                self.assertEqual(set(row), set(EVENT_LOG_KEYS))
                self.assertNotIn(view['local_token'], line)
                self.assertNotIn('sim-committed', line)
                self.assertNotIn(advance, line)
                self.assertNotIn('424242', line)
                self.assertNotIn('fixture_id', line)
                self.assertNotIn('args', line)
                self.assertNotIn('local_token', line)
                self.assertNotIn('pathleak7f3c9a', line)
            commands = [json.loads(line) for line in lines if json.loads(line)['route'] == '/api/commands']
            self.assertTrue(any(
                row['operation_id'] == 'opleak7f3c' and row['status'] == 200 and row['code'] is None
                for row in commands))
            missing = [json.loads(line) for line in lines if json.loads(line)['route'] == 'other']
            self.assertTrue(any(row['status'] == 404 and row['code'] == 'NOT_FOUND' and row['operation_id'] is None for row in missing))
            status, raw = self.request('GET', '/api/metrics')
            self.assertEqual(status, 200, raw)
            metrics = json.loads(raw)
            blob = json.dumps(metrics) + json.dumps(json.loads(self.request('GET', '/api/health')[1]))
            for secret in (view['local_token'], advance, 'opleak7f3c', 'pathleak7f3c9a', '424242', 'sim-committed'):
                self.assertNotIn(secret, blob, secret)
            event = metrics['counters']['event_log']
            self.assertTrue(event['enabled'])
            self.assertGreaterEqual(event['written'], 2)
            self.assertEqual(event['errors'], 0)
        self.stop()
        self.start(event_log='/nonexistent-dir/x.jsonl')
        view = self.state()
        receipt = self.command(
            view['instance_id'], view['local_token'], 'offer',
            {'fixture_id': 'sim-committed', 'amount': 1000}, 'obs-unwritable', 'sim-obs-unwritable')
        self.assertEqual(receipt['outcome'], 'ACCEPTED')
        self.settle()
        event = self.server.service.observability.snapshot()['counters']['event_log']
        self.assertTrue(event['enabled'])
        self.assertGreaterEqual(event['errors'], 1)
        self.assertEqual(event['written'], 0)

    def test_event_log_drop_is_visible_and_the_command_still_succeeds(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'tiny.jsonl')
            self.start(event_log=path)
            self.server.service.observability.max_bytes = 1
            view = self.state()
            receipt = self.command(
                view['instance_id'], view['local_token'], 'offer',
                {'fixture_id': 'sim-committed', 'amount': 1000}, 'obs-drop', 'sim-obs-drop')
            self.assertEqual(receipt['outcome'], 'ACCEPTED')
            self.settle()
            event = self.server.service.observability.snapshot()['counters']['event_log']
            self.assertGreaterEqual(event['dropped'], 1)
            self.assertEqual(event['errors'], 0)
            self.assertEqual(event['written'], 0)
            self.assertEqual(Path(path).read_bytes(), b'')


if __name__ == '__main__':
    unittest.main()
