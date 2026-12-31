"""SIMULATED read-cut conformance, hostile wire checks and deterministic command barriers."""
import copy
import socket
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from capital import read_cut
from capital.gate_producer import GateHttpProducer, load_fake_gate
from capital.producer import CreditError, FixtureViews, PinnedFsmProducer
from capital.read_cut import ReadCutError, ReadCutProducer, canonical, digest
from capital.service import ApiError, CapitalService
from capital.store import FileWorkspace
from capital.strict_json import loads
from capital.terms import read_decision_block

CORPUS = Path(__file__).parent / 'vectors' / 'gate_read_cut.json'
GATE = load_fake_gate()


def command(port, op, key=None, **args):
    return port.apply(op, 'sim-a', idempotency_key=key or op.replace('_', '-'), args=args,
                      bound_settlement_id='sim-committed' if op == 'bind_settlement' else None)


def offer(port):
    return command(port, 'offer', amount=1000, fixture_id='sim-committed')


def seal(cut):
    cut['cut_id'] = read_cut.cut_id(cut)
    cut.pop('payload_digest', None)
    cut['payload_digest'] = digest(cut)
    return canonical(cut)


def run_read_cut_vectors(factory):
    """A fresh ProducerPort factory must supply one detached, reproducible terminal history."""
    port = factory()
    check = unittest.TestCase()
    try:
        check.assertIsInstance(port, ReadCutProducer)
        zero = port.read_cut()
        check.assertEqual((zero['revision'], zero['journal']), (0, []))
        check.assertEqual(zero['state'], {'cases': [], 'journal': []})
        offer(port)
        for op in ('approve', 'bind_settlement', 'draw', 'reconcile'):
            command(port, op)
        with check.assertRaisesRegex(CreditError, 'DUPLICATE_DRAW'):
            command(port, 'draw', 'refusal')
        before = (port.canonical_state(), port.export_journal(), port.state_digest())
        cut = port.read_cut()
        check.assertEqual(cut['revision'], 6)
        check.assertEqual(cut['incarnation_id'], zero['incarnation_id'])
        check.assertEqual(cut['fixture_digest'], zero['fixture_digest'])
        check.assertEqual(cut['schema'], 'CAPITAL_LOCAL_FAKE_READ_CUT_V1')
        check.assertEqual(set(cut), {'schema', 'revision', 'incarnation_id', 'fixtures', 'state',
                                     'journal', 'cut_id', 'fixture_digest', 'payload_digest'})
        check.assertEqual([r['revision'] for r in cut['journal']], list(range(1, 7)))
        check.assertEqual([r['action'] for r in cut['journal']],
                          ['offer', 'approve', 'bind_settlement', 'draw', 'reconcile', 'draw'])
        check.assertEqual(cut['journal'][-1]['error'], 'DUPLICATE_DRAW')
        check.assertEqual(cut['journal'][-1]['outcome'], 'REJECTED')
        check.assertEqual(canonical(cut['state']).decode(), before[0])
        check.assertEqual(cut['state']['journal'], before[1])
        check.assertEqual(len(before[1]), 4)
        check.assertEqual(digest(cut['state']), before[2])
        check.assertEqual(digest(cut['fixtures']), cut['fixture_digest'])
        for name, item in cut['fixtures'].items():
            check.assertEqual(digest(item['input']), item['sha256'])
            check.assertEqual(item['input']['row'], port.fixtures.view(name))
        identity = {k: cut[k] for k in ('schema', 'incarnation_id', 'revision', 'fixture_digest')}
        check.assertEqual(digest(dict(identity, state_digest=before[2], journal_digest=digest(cut['journal']))),
                          cut['cut_id'])
        check.assertEqual(digest({k: v for k, v in cut.items() if k != 'payload_digest'}), cut['payload_digest'])
        original = copy.deepcopy(cut)
        cut['fixtures']['sim-committed']['input']['row'].clear()
        cut['journal'][0]['body']['args'].clear()
        cut['state']['cases'][0].clear()
        check.assertEqual(port.read_cut(), original)
        check.assertEqual((port.canonical_state(), port.export_journal(), port.state_digest()), before)
        check.assertTrue(offer(port)['duplicate'])
        with check.assertRaisesRegex(CreditError, 'DUPLICATE_DRAW'):
            command(port, 'draw', 'refusal')
        with check.assertRaisesRegex(CreditError, 'IDEMPOTENCY_CONFLICT'):
            command(port, 'offer', fixture_id='sim-committed', amount=2)
        check.assertEqual(port.read_cut(), original)
        return original
    finally:
        if hasattr(port, 'close'):
            port.close()


class ReadCutTests(unittest.TestCase):
    def gate(self, **options):
        producer = GateHttpProducer(**options)
        self.addCleanup(producer.close)
        return producer

    def test_shared_factory_vectors_and_transport_identity(self):
        pinned = run_read_cut_vectors(PinnedFsmProducer)
        remote = run_read_cut_vectors(GateHttpProducer)
        for key in ('incarnation_id', 'cut_id', 'payload_digest'):
            self.assertNotEqual(pinned.pop(key), remote.pop(key))
        self.assertEqual(pinned, remote)

    def test_one_get_no_getters_no_dns_no_storage_or_receipt_changes(self):
        for factory in (PinnedFsmProducer, GateHttpProducer):
            with self.subTest(factory=factory), tempfile.TemporaryDirectory() as path, FileWorkspace.open(path) as store:
                producer = self.gate(actor='sim.agent') if factory is GateHttpProducer else factory()
                service = CapitalService(store, producer=producer)
                self.addCleanup(service.observability.close)
                request = dict(op='offer', operation_id='one', advance_id='sim-a', instance_id=service.instance_id,
                               args={'fixture_id': 'sim-committed', 'amount': 1000})
                service.execute(request)
                before = (store.path.read_bytes(), service._frozen(), copy.deepcopy(service.case_fixtures))
                if factory is GateHttpProducer:
                    receipt = producer.lookup('one')
                    with patch.object(producer.gate, 'read_cut', wraps=producer.gate.read_cut) as calls, \
                            patch.object(producer, '_request', side_effect=AssertionError('live getter')), \
                            patch.object(socket, 'getaddrinfo', side_effect=AssertionError('DNS')), \
                            patch.object(store, 'save', side_effect=AssertionError('save')):
                        cut = producer.read_cut()
                    calls.assert_called_once_with()
                    self.assertEqual(cut['journal'][0]['actor'], 'sim.agent')
                    self.assertEqual(producer.lookup('one'), receipt)
                    self.assertEqual(producer.post_count('one'), 1)
                    self.assertEqual(service.portfolio_snapshot(service.instance_id)['completeness']['reasons'],
                                     ['GATE_FAKE_UNSUPPORTED'])
                else:
                    cut = producer.read_cut()
                self.assertEqual(cut['revision'], 1)
                self.assertEqual(before, (store.path.read_bytes(), service._frozen(), service.case_fixtures))

    def test_unsupported_endpoints_mutable_inputs_and_missing_policy(self):
        port = self.gate()
        unowned = self.gate(base_url=port.base_url)
        with patch.object(socket, 'socket', side_effect=AssertionError('network')):
            with self.assertRaisesRegex(ReadCutError, 'SNAPSHOT_UNSUPPORTED'):
                unowned.read_cut()
        views = FixtureViews()
        views.settlement_views_mutable = True
        with self.assertRaisesRegex(ReadCutError, 'SNAPSHOT_UNSUPPORTED'):
            PinnedFsmProducer(views).read_cut()
        block = read_decision_block(read_cut.note_path(read_cut.NOTE))
        for key in ('snapshot_payload_scope', 'atomic_capture_boundary', 'producer_incarnation_binding',
                    'response_validation_and_bounds', 'failure_and_retry_semantics'):
            broken = copy.deepcopy(block)
            broken['entries'][key]['status'] = 'DEFERRED'
            with self.subTest(key=key), patch.object(read_cut, 'read_decision_block', return_value=broken):
                with self.assertRaisesRegex(ReadCutError, 'POLICY_UNAVAILABLE'):
                    PinnedFsmProducer().read_cut()

    def test_restored_accepted_only_history_does_not_invent_a_terminal_baseline(self):
        pinned = PinnedFsmProducer()
        offer(pinned)
        with self.assertRaises(CreditError):
            command(pinned, 'close')
        cut = pinned.read_cut()
        self.assertEqual(cut['revision'], 2)
        journal = pinned.export_journal()
        self.assertEqual(len(journal), 1)
        with self.assertRaisesRegex(ReadCutError, 'SNAPSHOT_UNSUPPORTED'):
            pinned.restored(journal).read_cut()
        remote = self.gate().restored(journal)
        self.addCleanup(remote.close)
        with self.assertRaisesRegex(ReadCutError, 'INCARNATION_MISMATCH'):
            remote.read_cut()
        self.assertEqual(remote.export_journal(), journal)
        self.assertEqual(remote.gate.post_log, [])

    def test_fixture_replacement_and_reset_invalidate_the_launch_anchor(self):
        for change in ('fixture', 'reset'):
            with self.subTest(change=change):
                port = self.gate()
                first = port.read_cut()
                if change == 'fixture':
                    with port.gate.lock:
                        port.gate.producer.fixtures.profiles['sim-committed'] = 'changed'
                    with self.assertRaisesRegex(ReadCutError, 'INCARNATION_MISMATCH'):
                        port.gate.read_cut()
                else:
                    port.reset()
                    self.assertNotEqual(port.gate.producer.read_cut()['incarnation_id'], first['incarnation_id'])
                with self.assertRaisesRegex(ReadCutError, 'INCARNATION_MISMATCH'):
                    port.read_cut()

    def test_staged_capacity_refusal_publishes_no_terminal_record(self):
        service = CapitalService()
        self.addCleanup(service.observability.close)
        request = dict(op='offer', advance_id='sim-a', operation_id='one', instance_id=service.instance_id,
                       args={'amount': 1000, 'fixture_id': 'sim-committed'})
        before = service.producer.read_cut()
        with patch.dict(service.overlay_bounds, ENVELOPE_MAX_BYTES=1):
            with self.assertRaisesRegex(ApiError, 'SIMULATION_CAPACITY'):
                service.execute(request)
        self.assertEqual(service.producer.read_cut(), before)
        service.execute(request)
        service.execute(dict(request, op='close', operation_id='two', args={}))
        after = service.producer.read_cut()
        self.assertEqual([entry['outcome'] for entry in after['journal']], ['ACCEPTED', 'REJECTED'])
        self.assertEqual(list(service.receipts), [entry['operation_id'] for entry in after['journal']])

    def test_capture_then_mutation_uses_only_the_frozen_revision(self):
        port = self.gate()
        offer(port)
        first = port.read_cut()
        frozen, resume = threading.Event(), threading.Event()
        encode = read_cut.encode

        def paused(*args):
            frozen.set()
            if not resume.wait(2):
                raise AssertionError('serialization barrier')
            return encode(*args)

        with ThreadPoolExecutor(1) as pool, patch.object(read_cut, 'encode', paused):
            reading = pool.submit(port.read_cut)
            try:
                self.assertTrue(frozen.wait(1))
                command(port, 'approve')
            finally:
                resume.set()
            self.assertEqual(reading.result(2), first)
        after = port.read_cut()
        self.assertEqual(after['revision'], 2)
        self.assertEqual(after['state']['cases'][0]['phase'], 'APPROVED')
        self.assertEqual(after['journal'][:1], first['journal'])

    def test_capture_waits_for_publication_of_terminal_outcome(self):
        port = self.gate()
        gate = port.gate
        mutation, reader, resume = threading.Event(), threading.Event(), threading.Event()
        record, capture = gate.producer._record_terminal, gate.read_cut

        def paused(row):
            mutation.set()
            if not resume.wait(2):
                raise AssertionError('command barrier')
            record(row)

        def arrived():
            reader.set()
            return capture()

        with ThreadPoolExecutor(2) as pool, patch.object(gate.producer, '_record_terminal', paused), \
                patch.object(gate, 'read_cut', arrived):
            writing = pool.submit(offer, port)
            try:
                self.assertTrue(mutation.wait(1))
                reading = pool.submit(port.read_cut)
                self.assertTrue(reader.wait(1))
                self.assertTrue(gate.lock.locked())
                self.assertFalse(reading.done())
            finally:
                resume.set()
            writing.result(2)
            cut = reading.result(2)
        self.assertEqual(cut['revision'], 1)
        self.assertEqual(cut['journal'][0]['action'], 'offer')
        self.assertEqual(cut['state']['journal'], port.export_journal())

    def test_contention_deadline_no_retry_and_new_read(self):
        port = self.gate()
        offer(port)
        with patch.object(port.gate, 'read_cut', wraps=port.gate.read_cut) as calls:
            with port.gate.lock, self.assertRaisesRegex(ReadCutError, 'READ_UNAVAILABLE'):
                port.read_cut()
            calls.assert_called_once_with()
            with self.assertRaisesRegex(ReadCutError, 'READ_UNAVAILABLE'):
                port.read_cut(deadline=time.monotonic() - 1)
            self.assertEqual(calls.call_count, 1)
            self.assertEqual(port.read_cut()['revision'], 1)
        self.assertEqual(port.post_count('offer'), 1)

    def test_lost_command_is_never_retransmitted_or_resolved_by_a_read(self):
        port = self.gate()
        service = CapitalService(producer=port)
        self.addCleanup(service.observability.close)
        port.gate.arm('lost', 'drop-after')
        receipt = service.execute(dict(op='offer', advance_id='sim-a', operation_id='lost',
                                       instance_id=service.instance_id,
                                       args={'amount': 1000, 'fixture_id': 'sim-committed'}))
        self.assertEqual(receipt['outcome'], 'UNKNOWN')
        self.assertEqual(port.read_cut()['journal'][0]['outcome'], 'ACCEPTED')
        self.assertEqual(service.operation('lost', service.instance_id), receipt)
        self.assertFalse(service.receipts)
        self.assertIsNone(service.storage.load())
        self.assertEqual(port.post_count('lost'), 1)

    def test_restart_same_bytes_and_revision_fences_old_adapter(self):
        port = self.gate()
        offer(port)
        old = port.read_cut()
        replacement = PinnedFsmProducer()
        offer(replacement)
        fresh = replacement.read_cut()
        self.assertNotEqual(fresh['incarnation_id'], old['incarnation_id'])
        for field in ('state', 'revision', 'fixture_digest', 'journal'):
            self.assertEqual(old[field], fresh[field])
        with patch.object(port.gate, 'producer', replacement):
            with self.assertRaisesRegex(ReadCutError, 'INCARNATION_MISMATCH'):
                port.read_cut()
        with patch.object(port.gate, 'read_cut', side_effect=AssertionError('automatic rebaseline')):
            with self.assertRaisesRegex(ReadCutError, 'INCARNATION_MISMATCH'):
                port.read_cut()
        self.assertEqual(port.post_count('offer'), 1)


def hostile(name, cut):
    """Build each wire mutation from a genuine capture. Rehash inner changes independently."""
    raw = canonical(cut)
    row = cut['journal'][0]
    item = cut['fixtures']['sim-committed']
    if name == 'duplicate-key':
        return b'{"revision":1,' + raw[1:]
    if name in ('float', 'integer-overflow'):
        return raw.replace(b'"revision":1', b'"revision":' + (b'1.0' if name == 'float' else b'9223372036854775808'))
    if name == 'invalid-unicode':
        return raw.replace(b'SIMULATED', br'\ud800')
    if name == 'broken-json':
        return b'{"revision":'
    if name == 'extra-field':
        cut['unexpected'] = False
    elif name == 'revision-bool':
        cut['revision'] = True
    elif name == 'journal-gap':
        row['revision'] += 1
    elif name == 'bad-actor':
        row['actor'] = 'invalid actor'
    elif name == 'fixture-hash':
        item['sha256'] = '0' * 64
        cut['fixture_digest'] = digest(cut['fixtures'])
    elif name == 'bundle-hash':
        cut['fixture_digest'] = '0' * 64
    elif name in ('request-hash', 'result-hash'):
        row[name.split('-')[0] + '_digest'] = '0' * 64
    elif name == 'cut-hash':
        cut['cut_id'] = '0' * 64
        del cut['payload_digest']
        cut['payload_digest'] = digest(cut)
        return canonical(cut)
    elif name == 'payload-hash':
        cut['payload_digest'] = '0' * 64
        return canonical(cut)
    elif name in ('bad-incarnation', 'new-incarnation'):
        cut['incarnation_id'] = 'bad' if name == 'bad-incarnation' else '0' * 64
    elif name == 'changed-fixture':
        item['input']['profile'] += '-changed'
        item['sha256'] = digest(item['input'])
        cut['fixture_digest'] = digest(cut['fixtures'])
    elif name == 'rehashed-state':
        cut['state']['cases'][0]['amount'] += 1
    elif name == 'rehashed-journal':
        cut['journal'].clear()
        cut['revision'] = 0
    elif name in ('truncated', 'oversized-header', 'oversized-length', 'oversized-no-length', 'gzip', 'redirect'):
        return raw
    else:
        raise AssertionError(name)
    return seal(cut)


class HostileResponseTests(unittest.TestCase):
    def test_structure_budget_counts_values_and_containers_outside_quoted_strings(self):
        raw = canonical({'key': ['SIMULATED "[]\\",: 한글', False, None, -(1 << 63), (1 << 63) - 1]})
        policy = dict(read_cut.load_policy(), max_json_values=7, max_json_depth=2)
        deadline = time.monotonic() + 1
        read_cut._check_budget(raw, policy, deadline)
        for field, smaller in [('max_json_values', 6), ('max_json_depth', 1)]:
            with self.subTest(field=field), patch.object(read_cut, 'loads', side_effect=AssertionError('tree')), \
                    self.assertRaisesRegex(ReadCutError, 'INVALID_SNAPSHOT'):
                read_cut._parse(raw, {**policy, field: smaller}, deadline)

    def test_command_schema_matches_the_gate_and_replay_does_not_reopen_inputs(self):
        self.assertEqual(read_cut._COMMANDS, GATE.COMMANDS)
        port = PinnedFsmProducer()
        with self.assertRaisesRegex(CreditError, 'UNKNOWN_SETTLEMENT'):
            command(port, 'offer', fixture_id='한글 "[]",', amount=1)
        cut = port.read_cut()
        raw = canonical(cut)
        self.assertIn('한글'.encode(), raw)
        with patch.object(FixtureViews, '__init__', side_effect=AssertionError('live inputs')), \
                patch.object(read_cut, 'load_policy', side_effect=AssertionError('reopened note')):
            self.assertEqual(read_cut.validate(raw, port._cut_policy, port._cut_anchor, time.monotonic() + 1), cut)

    def test_pinned_hostile_responses_over_loopback(self):
        corpus = loads(CORPUS.read_bytes())
        self.assertEqual(corpus['format'], 'KIX_CAPITAL_READ_CUT_FAULTS_V1')
        self.assertEqual((corpus['label'], corpus['binding']), ('SIMULATED', 'NOT_BOUND'))
        self.assertEqual(len(corpus['cases']), 26)
        for name, expected in corpus['cases'].items():
            with self.subTest(name=name):
                self.check_case(name, expected)

    def check_case(self, name, expected):
        port = GateHttpProducer()
        try:
            offer(port)
            cut = port.read_cut()
            raw = hostile(name, copy.deepcopy(cut))
            # Test both sides of the byte boundary with an ordinary small envelope.
            port._cut_policy['max_body_bytes'] = len(raw)
            attempts = []

            def respond(handler):
                attempts.append(handler.path)
                handler.close_connection = True
                handler.send_response(302 if name == 'redirect' else 200)
                handler.send_header('Content-Type', 'application/json')
                if name == 'gzip':
                    handler.send_header('Content-Encoding', 'gzip')
                if name == 'redirect':
                    handler.send_header('Location', '/v1/read-cut')
                if name == 'oversized-header':
                    handler.send_header('Padding', 'x' * port._cut_policy['max_header_bytes'])
                if name != 'oversized-no-length':
                    handler.send_header('Content-Length', str(len(raw) + int(name == 'oversized-length')))
                handler.end_headers()
                body = raw[:-1] if name == 'truncated' else raw
                handler.wfile.write(body + (b' ' if name == 'oversized-no-length' else b''))

            with patch.object(GATE.Handler, '_read_cut', respond):
                with self.assertRaises(ReadCutError) as raised:
                    port.read_cut()
            self.assertEqual(raised.exception.code, expected)
            self.assertEqual(attempts, ['/v1/read-cut'])
            self.assertEqual(port.post_count('offer'), 1)
            self.assertEqual(port.canonical_state().encode(), canonical(cut['state']))
        finally:
            port.close()

    def test_decision_bounds_and_exhausted_validation_deadline(self):
        port = PinnedFsmProducer()
        offer(port)
        command(port, 'approve')
        raw = canonical(port.read_cut())
        policy = port._cut_policy
        for key in ('max_body_bytes', 'max_journal_entries', 'max_fixture_inputs', 'max_fixture_bytes_each',
                    'max_fixture_bytes_total', 'max_json_depth', 'max_json_values'):
            with self.subTest(key=key), self.assertRaisesRegex(ReadCutError, 'INVALID_SNAPSHOT'):
                read_cut.validate(raw, {**policy, key: 1}, port._cut_anchor, time.monotonic() + 1)
        with patch.object(read_cut, '_replay', side_effect=lambda *_: time.sleep(0.1)):
            with self.assertRaisesRegex(ReadCutError, 'READ_UNAVAILABLE'):
                read_cut.validate(raw, policy, port._cut_anchor, time.monotonic() + 0.05)

    def test_history_cannot_rewind_with_valid_hashes(self):
        port = GateHttpProducer()
        self.addCleanup(port.close)
        old = canonical(port.read_cut())
        offer(port)
        port.read_cut()
        with patch.object(port.gate, 'read_cut', return_value=old):
            with self.assertRaisesRegex(ReadCutError, 'UNEXPLAINED_PRODUCER_CHANGE'):
                port.read_cut()
        self.assertEqual(port.post_count('offer'), 1)

    def test_missing_length_reads_to_eof_and_timeouts_never_retry(self):
        port = GateHttpProducer()
        self.addCleanup(port.close)
        offer(port)
        cut = port.read_cut()
        raw = canonical(cut)
        pause = threading.Event()
        delay = False
        calls = []

        def respond(handler):
            handler.close_connection = True
            calls.append(handler.path)
            handler.send_response(200)
            handler.send_header('Content-Type', 'application/json')
            handler.end_headers()
            if delay:
                pause.wait(1)
                return
            handler.wfile.write(raw)

        try:
            with patch.object(GATE.Handler, '_read_cut', respond):
                self.assertEqual(port.read_cut(), cut)
                delay = True
                port._cut_policy['body_read_ms'] = 30
                with self.assertRaisesRegex(ReadCutError, 'READ_UNAVAILABLE'):
                    port.read_cut()
        finally:
            pause.set()
        self.assertEqual(calls, ['/v1/read-cut'] * 2)
        self.assertEqual(port.post_count('offer'), 1)


if __name__ == '__main__':
    unittest.main()
