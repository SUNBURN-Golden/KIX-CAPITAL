"""Offline workspace audit: staged read-only checks over workspace.json bytes.

The auditor never takes the flock, never writes, and never repairs. A live
server holding the lock is not disturbed. Reports stay SIMULATED/LOCAL_ONLY
and stage5_durable_transactions stays NOT_BOUND.
"""
import hashlib
import http.client
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from capital.audit import CHECK_ORDER, audit_workspace, audit_workspace_bytes
from capital.recon import CHECK_IDS
from capital.server import make_server
from capital.service import CapitalService
from capital.store import FILE_NAME, FileWorkspace, WorkspaceError, canonical_bytes, section_checksum
from tests.test_overlay import seed, tick

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / 'scripts' / 'seed_demo.py'
GOLDEN = ROOT / 'tests' / 'golden' / 'demo.json'


def seed_workspace(directory):
    proc = subprocess.run(
        [sys.executable, os.fspath(SEED), '--workspace', os.fspath(directory)],
        cwd=ROOT, capture_output=True, text=True, timeout=120, check=False)
    if proc.returncode != 0:
        raise AssertionError(f'seed_demo failed: {proc.stderr}')
    return directory


def snapshot(directory):
    root = Path(directory)
    return {path.name: path.read_bytes() for path in sorted(root.iterdir()) if path.is_file()}


class AuditCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / 'ws'

    def tearDown(self):
        self.tmp.cleanup()

    def audit(self, directory=None):
        target = self.dir if directory is None else directory
        proc = subprocess.run(
            [sys.executable, '-m', 'capital.verify', '--workspace', os.fspath(target)],
            cwd=ROOT, capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(proc.stderr, '')
        return proc.returncode, json.loads(proc.stdout)

    def test_seeded_workspace_audits_all_matched(self):
        seed_workspace(self.dir)
        before = snapshot(self.dir)
        code, report = self.audit()
        self.assertEqual(code, 0)
        self.assertIs(report['ok'], True)
        self.assertIsNone(report['reason'])
        self.assertIsNone(report['failed_check'])
        self.assertEqual(report['checks'], {name: 'MATCHED' for name in CHECK_ORDER})
        self.assertEqual(report['recon_status'], 'MATCHED')
        self.assertEqual(
            [(row['id'], row['status']) for row in report['recon']['checks']],
            [(check_id, 'MATCHED') for check_id in CHECK_IDS])
        golden = json.loads(GOLDEN.read_text(encoding='utf-8'))
        self.assertEqual(report['state_digest'], golden['state_digest'])
        self.assertEqual(report['recon']['state_digest'], golden['state_digest'])
        self.assertEqual(report['mode'], 'OFFLINE_WORKSPACE_AUDIT')
        self.assertEqual(report['label'], 'SIMULATED')
        self.assertEqual(report['diagnostic'], 'LOCAL_ONLY')
        self.assertIs(report['lock_taken'], False)
        self.assertIs(report['writes'], False)
        self.assertIs(report['workspace_mutated'], False)
        self.assertIs(report['funds_executed'], False)
        self.assertEqual(report['repair'], 'NOT_IMPLEMENTED')
        self.assertEqual(report['stage5_durable_transactions'], 'NOT_BOUND')
        self.assertEqual(snapshot(self.dir), before)

    def test_pre_open_terms_workspace_verifies_and_reopens_without_rewrite(self):
        seed_workspace(self.dir)
        path = self.dir / FILE_NAME
        document = json.loads(path.read_bytes())
        current = document['payload']['state_digest']
        legacy = 'a8609033d8b905c49dd6e5c26b5221a5ad2e5bb67596ef629815c8a230b7ef45'
        self.assertNotEqual(current, legacy)
        document['payload']['state_digest'] = legacy
        document['payload_sha256'] = hashlib.sha256(canonical_bytes(document['payload'])).hexdigest()
        path.write_bytes(canonical_bytes(document))
        before = path.read_bytes()
        code, report = self.audit()
        self.assertEqual(code, 0, report)
        self.assertEqual(report['state_digest'], legacy)
        port = FileWorkspace.open(self.dir)
        try:
            service = CapitalService(port)
            self.assertEqual(service.workspace_status, 'ACTIVE')
            self.assertEqual(service.machine.state_digest(), current)
            self.assertEqual(service.machine.view('sim-unbound')['open_terms']['mock_boundary'], 'UNFILLED')
            snapshot = service.portfolio_snapshot(service.instance_id)
            self.assertEqual(snapshot['completeness']['storage'], 'HEALTHY')
            self.assertEqual(snapshot['cut']['state_digest'], current)
            page = service.export_facts('instance_id=' + service.instance_id)
            self.assertEqual(page['cut']['state_digest'], current)
        finally:
            port.close()
        self.assertEqual(path.read_bytes(), before)

    def test_audit_succeeds_while_the_file_lock_is_held(self):
        seed_workspace(self.dir)
        before = snapshot(self.dir)
        held = FileWorkspace.open(self.dir)
        try:
            code, report = self.audit()
            self.assertEqual(code, 0)
            self.assertTrue(report['ok'])
            self.assertIs(report['lock_taken'], False)
            in_process = audit_workspace(self.dir)
            self.assertTrue(in_process['ok'])
            # The audit did not disturb the lock: a second open still fails.
            with self.assertRaises(WorkspaceError) as caught:
                FileWorkspace.open(self.dir)
            self.assertEqual(caught.exception.code, 'WORKSPACE_LOCKED')
        finally:
            held.close()
        self.assertEqual(snapshot(self.dir), before)

    def test_audit_succeeds_while_a_live_server_holds_the_workspace(self):
        seed_workspace(self.dir)
        before = snapshot(self.dir)
        server = make_server(0, workspace=self.dir)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            client = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
            client.request('GET', '/api/state')
            state = json.loads(client.getresponse().read().decode('utf-8'))
            client.close()
            self.assertEqual(state['workspace']['status'], 'ACTIVE')
            code, report = self.audit()
            self.assertEqual(code, 0)
            self.assertTrue(report['ok'])
            self.assertEqual(state['state_digest'], report['state_digest'])
        finally:
            server.shutdown()
            server.server_close()
            worker.join(5)
        self.assertEqual(snapshot(self.dir), before)

    def test_tampered_file_fails_and_is_never_repaired(self):
        seed_workspace(self.dir)
        path = self.dir / FILE_NAME
        raw = bytearray(path.read_bytes())
        index = bytes(raw).index(b'"amount":') + len(b'"amount":')
        raw[index] = ord('3') if raw[index:index + 1] != b'3' else ord('4')
        path.write_bytes(bytes(raw))
        damaged = path.read_bytes()
        code, report = self.audit()
        self.assertEqual(code, 1)
        self.assertIs(report['ok'], False)
        self.assertEqual(report['reason'], 'WORKSPACE_UNREADABLE')
        self.assertEqual(report['failed_check'], 'payload_sha256')
        self.assertEqual(path.read_bytes(), damaged)
        self.assertEqual(sorted(snapshot(self.dir)), [FILE_NAME, 'workspace.json.lock'])

    def test_missing_empty_and_non_directory_fail_workspace_file(self):
        self.dir.mkdir(parents=True)
        code, report = self.audit()
        self.assertEqual((code, report['reason'], report['failed_check']),
                         (1, 'WORKSPACE_UNREADABLE', 'workspace_file'))
        self.assertEqual(report['checks']['strict_json'], 'NOT_CHECKED')
        absent = Path(self.tmp.name) / 'absent'
        code, report = self.audit(absent)
        self.assertEqual((code, report['failed_check']), (1, 'workspace_file'))
        file_path = Path(self.tmp.name) / 'a-file'
        file_path.write_bytes(b'{}')
        code, report = self.audit(file_path)
        self.assertEqual((code, report['failed_check']), (1, 'workspace_file'))

    def test_first_mismatch_stops_later_checks(self):
        seed_workspace(self.dir)
        path = self.dir / FILE_NAME
        document = json.loads(path.read_text())
        document['payload']['state_digest'] = '0' * 64
        document['payload_sha256'] = hashlib.sha256(canonical_bytes(document['payload'])).hexdigest()
        path.write_bytes(canonical_bytes(document))
        code, report = self.audit()
        self.assertEqual(code, 1)
        self.assertEqual(report['failed_check'], 'state_digest')
        self.assertEqual(report['checks']['journal_replay'], 'MATCHED')
        self.assertEqual(report['checks']['recon'], 'NOT_CHECKED')
        self.assertIsNone(report['recon'])

    def test_intact_envelope_with_a_tampered_receipt_result_is_recon_mismatch(self):
        seed_workspace(self.dir)
        path = self.dir / FILE_NAME
        document = json.loads(path.read_text())
        stored = document['payload']['receipts']['op-closed-offer']
        stored['receipt']['result']['credit']['amount'] = 999
        document['payload_sha256'] = hashlib.sha256(canonical_bytes(document['payload'])).hexdigest()
        path.write_bytes(canonical_bytes(document))
        damaged = path.read_bytes()
        code, report = self.audit()
        self.assertEqual((code, report['reason'], report['failed_check']),
                         (1, 'RECON_MISMATCH', 'recon'))
        self.assertEqual(report['checks']['receipt_journal_fingerprints'], 'MATCHED')
        self.assertEqual(report['recon_status'], 'RECON_MISMATCH')
        self.assertEqual(
            [row['status'] for row in report['recon']['checks']].count('RECON_MISMATCH'), 1)
        self.assertEqual(path.read_bytes(), damaged)


def seed_overlay_workspace(directory):
    port = seed.open_fresh(directory)
    try:
        tick(seed.build_service(port), 'audit-tick-1', 0, 60)
    finally:
        port.close()
    return directory


class AuditOverlayReconTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / 'ws'

    def tearDown(self):
        self.tmp.cleanup()

    def live(self, *paths):
        server = make_server(0, workspace=self.dir)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            bodies = []
            for path in paths:
                client = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
                client.request('GET', path)
                response = client.getresponse()
                self.assertEqual(response.status, 200)
                bodies.append(json.loads(response.read().decode('utf-8')))
                client.close()
            return bodies
        finally:
            server.shutdown()
            server.server_close()
            worker.join(5)

    def assert_parity(self, audit_recon, live):
        self.assertEqual([c['id'] for c in audit_recon['checks']], [c['id'] for c in live['checks']])
        self.assertEqual([c['status'] for c in audit_recon['checks']], [c['status'] for c in live['checks']])
        for key in ('status', 'scope', 'checks', 'entry_count', 'state_digest'):
            if key in live:
                self.assertEqual(audit_recon[key], live[key], key)

    def test_non_empty_overlay_recon_matches_live_get(self):
        seed_overlay_workspace(self.dir)
        before = snapshot(self.dir)
        live, quote = self.live('/api/reconciliation', '/api/overlay')
        report = audit_workspace(self.dir)
        self.assertTrue(report['ok'])
        recon = report['recon']
        self.assertEqual(recon['status'], 'MATCHED')
        ids = [c['id'] for c in recon['checks']]
        self.assertEqual(ids, list(CHECK_IDS) + ['overlay_fold_digest_equals_persisted'])
        self.assertEqual(ids, [c['id'] for c in live['checks']])
        self.assertEqual(recon['scope']['overlay_state_digest'], quote['overlay_state_digest'])
        self.assert_parity(recon, live)
        self.assertEqual(snapshot(self.dir), before)

    def test_empty_overlay_recon_is_unchanged_and_matches_live_get(self):
        seed_workspace(self.dir)
        (live,) = self.live('/api/reconciliation')
        recon = audit_workspace(self.dir)['recon']
        self.assertEqual([c['id'] for c in recon['checks']], list(CHECK_IDS))
        self.assertNotIn('overlay_state_digest', recon['scope'])
        self.assert_parity(recon, live)

    def test_stale_overlay_digest_fails_at_service_restore_not_recon(self):
        seed_overlay_workspace(self.dir)
        path = self.dir / FILE_NAME
        document = json.loads(path.read_text(encoding='utf-8'))
        document['overlay']['overlay_state']['digest'] = '0' * 64
        section = document['overlay']
        section['section_sha256'] = section_checksum(section)
        path.write_bytes(canonical_bytes(document))
        report = audit_workspace(self.dir)
        self.assertFalse(report['ok'])
        self.assertEqual(report['failed_check'], 'service_restore')
        self.assertIsNone(report['recon'])


class AuditArgumentTests(unittest.TestCase):
    def cli(self, *argv):
        return subprocess.run(
            [sys.executable, '-m', 'capital.verify', *argv],
            cwd=ROOT, capture_output=True, text=True, timeout=60, check=False)

    def test_workspace_and_manifest_arguments_are_exclusive(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / 'workspace.json').write_bytes(b'{}')
            proc = self.cli('some-file.json', '--workspace', os.fspath(directory))
            self.assertEqual(proc.returncode, 2)
            proc = self.cli('--workspace', os.fspath(directory), '--key-file', 'k')
            self.assertEqual(proc.returncode, 2)
            proc = self.cli()
            self.assertEqual(proc.returncode, 2)


class AuditBytesTests(unittest.TestCase):
    def test_captured_bytes_match_directory_entry_point_at_every_stage(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            path = directory / FILE_NAME
            self.assertEqual(audit_workspace(directory), audit_workspace_bytes(None, workspace=tmp))
            seed_overlay_workspace(directory / 'source')
            document = json.loads((directory / 'source' / FILE_NAME).read_bytes())
            legacy = json.loads(canonical_bytes(document))
            del legacy['overlay']
            del legacy['envelope_version']
            corrupt = json.loads(canonical_bytes(document))
            corrupt['payload_sha256'] = '0' * 64
            for raw in (canonical_bytes(document), canonical_bytes(legacy), canonical_bytes(corrupt),
                        b'{}', b'{', b'{"x":1,"x":2}', b'\xff'):
                with self.subTest(raw=raw[:50]):
                    path.write_bytes(raw)
                    self.assertEqual(audit_workspace(directory), audit_workspace_bytes(raw, workspace=tmp))
                    self.assertEqual(path.read_bytes(), raw)



def seed_reason_workspace(directory):
    from capital.service import CapitalService
    from tests.test_provider_capture_recon import command, payload
    from tests.test_capital import OperatorReasonTests
    from tests.test_repayment_posting import body
    from tests.test_overlay import draw_book
    port = FileWorkspace.open(directory)
    try:
        service = CapitalService(port)
        service.execute(OperatorReasonTests.command(service, operator_reason='SIMULATED offer context'))
        draw_book(service)
        service.overlay_command(dict(instance_id=service.instance_id, operation_id='reason-clock', op='advance_day',
            from_sim_day=0, to_sim_day=1, reason='SIMULATED tick', operator_reason='SIMULATED clock context'))
        service.overlay_command(body(service, 'reason-payment', 1, operator_reason='SIMULATED payment context'))
        fact = command(service, 'reason-fact',
                       payload(sim_day=1, effective_sim_day=1, captured_sim_day=1), at_sim_day=1)
        service.overlay_command({**fact, 'operator_reason': 'SIMULATED fact context'})
    finally:
        port.close()


class OperatorReasonAuditTests(unittest.TestCase):
    def _assert_restore_and_audit(self, storage, raw, *, oversized):
        from unittest.mock import patch
        from capital.evidence import pack_document

        storage.path.write_bytes(raw)
        status = 'WORKSPACE_UNREADABLE' if oversized else 'ACTIVE'
        self.assertEqual(CapitalService(storage).workspace_status, status)
        with patch('capital.service.overlay.load_bounds', return_value=None):
            self.assertEqual(CapitalService(storage).workspace_status, status)
        report = audit_workspace(storage.directory)
        self.assertEqual(report['failed_check'], 'service_restore' if oversized else None, report)
        self.assertEqual(report['reason'], 'WORKSPACE_UNREADABLE' if oversized else None)
        self.assertEqual(report['recon_status'], 'NOT_CHECKED' if oversized else 'MATCHED')
        pack = pack_document(storage.directory)
        self.assertEqual(pack['status'], 'INCOMPLETE' if oversized else 'COMPLETE')
        self.assertEqual(pack['sections']['workspace_audit']['body']['document'], report)
        self.assertEqual(storage.path.read_bytes(), raw)

    def test_resealed_clock_reason_must_fit_the_canonical_envelope(self):
        from capital import overlay

        service = CapitalService()
        limit = service.overlay_bounds['ENVELOPE_MAX_BYTES']
        self.assertEqual(limit, 4 * 1024 * 1024)
        # Build a full clock journal in one fold. The required Unicode clock
        # reason and printable operator context both expand in canonical JSON.
        service.overlay_command(dict(instance_id=service.instance_id, operation_id='clock-1',
            op='advance_day', from_sim_day=0, to_sim_day=1, reason='\U0001f550' * 120, operator_reason='x'))
        document = service.storage.load()
        terms, clock = document['overlay']['journal']
        clocks = [
            {**clock, 'overlay_id': f'clock-{day}', 'sim_day': day,
             'payload': {**clock['payload'], 'from_sim_day': day - 1, 'to_sim_day': day}}
            for day in range(1, service.overlay_bounds['OVERLAY_MAX_ENTRIES'])
        ]
        section = document['overlay'] = overlay.build_section([terms, *clocks])
        per_clock, remainder = divmod(limit - len(canonical_bytes(document)), len(clocks))
        for index, entry in enumerate(section['journal'][1:]):
            extra = per_clock + (index < remainder)
            entry['payload']['operator_reason'] += '\\' * (extra // 2) + 'x' * (extra % 2)
        last = section['journal'][-1]['payload']
        self.assertLess(len(last['operator_reason']), 200)

        with tempfile.TemporaryDirectory() as directory, FileWorkspace.open(directory) as storage:
            for suffix in ('', 'x'):
                last['operator_reason'] += suffix
                section['section_sha256'] = section_checksum(section)
                canonical = canonical_bytes(document)
                self.assertEqual(len(canonical), limit + len(suffix))
                # Whitespace can put a valid file over the limit on disk. Literal
                # UTF-8 can make an invalid one look small until canonicalized.
                raw = json.dumps(document, ensure_ascii=False).encode() if suffix else canonical + b'\n'
                self.assertEqual(len(raw) < limit, bool(suffix))
                self._assert_restore_and_audit(storage, raw, oversized=bool(suffix))

    def test_receipt_only_restore_counts_the_stored_envelope_metadata(self):
        from capital.store import InMemoryStorage
        from tests.test_capital import OperatorReasonTests

        service = CapitalService()
        service.execute(OperatorReasonTests.command(service, operator_reason='SIMULATED offer'))
        document = service.storage.load()
        document['saved_by_instance'] = 'original-writer'
        limit = len(canonical_bytes(document))
        bounds = {**service.overlay_bounds, 'ENVELOPE_MAX_BYTES': limit}
        for suffix in ('', 'x'):
            document['saved_by_instance'] += suffix
            restored = CapitalService(InMemoryStorage.from_envelope(document), overlay_bounds=bounds)
            self.assertEqual(restored.workspace_status, 'WORKSPACE_UNREADABLE' if suffix else 'ACTIVE')

    def _assert_resealed_entry_limit(self, service, limit):
        document = service.storage.load()
        section = document['overlay']
        entry = section['journal'][-1]
        self.assertEqual(entry['payload']['operator_reason'], 'x')
        available = limit - len(canonical_bytes(entry)) + 1
        reason = '\\' * (available // 2) + 'x' * (available % 2)
        self.assertTrue(1 <= len(reason) < 200)
        with tempfile.TemporaryDirectory() as directory, FileWorkspace.open(directory) as storage:
            for extra in ('', 'x'):
                entry['payload']['operator_reason'] = reason + extra
                self.assertEqual(len(canonical_bytes(entry)), limit + len(extra))
                section['section_sha256'] = section_checksum(section)
                self._assert_restore_and_audit(storage, canonical_bytes(document), oversized=bool(extra))

    def test_resealed_recovery_reason_must_fit_the_global_entry_limit(self):
        from tests.test_overlay import draw_book

        service = CapitalService()
        draw_book(service)
        tick(service, 'reason-setup', 0, 1)
        event = service.recovery_policy['values']['acceleration_interest_rebase']['applies_to_events'][1]
        # A valid, large authority witness puts this entry within one reason of the cap.
        labels = [{'approver_label': f'sim-{n:02d}-' + 'x' * 57} for n in range(14)]
        service.overlay_command(dict(instance_id=service.instance_id, op='record_acceleration',
            operation_id='reason-accelerate', at_sim_day=1, advance_ref='sim-a',
            event=event, approvals=labels, operator_reason='x'))
        self._assert_resealed_entry_limit(service, service.overlay_bounds['OVERLAY_ENTRY_MAX_BYTES'])

    def test_resealed_repayment_reason_must_fit_the_canonical_entry_limit(self):
        from tests.test_repayment_posting import drawn, pay

        for amount in (1, 100):  # interest only, then a payment with a linked F04 repay
            with self.subTest(amount=amount):
                service = drawn(1)
                pay(service, 'reason-pay', amount, evidence_ref='x' * 64, operator_reason='x')
                entry = service.storage.load()['overlay']['journal'][-1]
                self.assertEqual(entry['payload']['f04_operation_id'] is None, amount == 1)
                self._assert_resealed_entry_limit(service, service.repayment_bounds['entry_canonical_bytes_max'])

    def test_resealed_slice_reason_cannot_raise_its_own_string_limit(self):
        from unittest.mock import patch
        from capital import facts, overlay
        from capital.verify import verify_manifest
        from scripts import seed_overlay_slices as seed

        service = CapitalService()
        seed.register(service, 'reason-slice', 100)
        with tempfile.TemporaryDirectory() as directory, FileWorkspace.open(directory) as storage:
            for kind in ('SLICE_PROPOSE', 'SLICE_OPEN'):
                if kind == 'SLICE_OPEN':
                    seed.open_slice(service, 'reason-slice')
                document = service.storage.load()
                entries = document['overlay']['journal']
                self.assertEqual(entries[-1]['kind'], kind)
                for entry in entries:
                    if entry['kind'] in ('SLICE_PROPOSE', 'SLICE_OPEN'):
                        entry['payload']['policy']['bounds']['max_string_bytes'] = 200
                for size in (64, 65):
                    with self.subTest(kind=kind, size=size):
                        entries[-1]['payload']['operator_reason'] = 'x' * size
                        # Rebuild both copies of the stamped policy, the fold digest and checksum.
                        document['overlay'] = overlay.build_section(entries)
                        self.assertLess(overlay.entry_size(entries[-1]), service.overlay_bounds['OVERLAY_ENTRY_MAX_BYTES'])
                        self._assert_restore_and_audit(storage, canonical_bytes(document), oversized=size > 64)
                        # Give the other readers matching live and persisted data, including
                        # freshly computed manifest and facts hashes.
                        with patch.object(service, 'overlay_entries', entries), patch.object(service, 'storage', storage):
                            manifest = service.export_manifest()
                            page = service.export_facts('instance_id=' + service.instance_id)
                        report = manifest['sections']['reconciliation']['body']
                        self.assertEqual(report['status'], 'MATCHED' if size == 64 else 'RECON_MISMATCH')
                        self.assertEqual(verify_manifest(manifest)['reason'],
                                         None if size == 64 else 'OVERLAY_FOLD_MISMATCH')
                        verified = facts.verify_raw_pages([('page-0000.json', canonical_bytes(page))])
                        self.assertEqual(verified['reason'], None if size == 64 else 'OVERLAY_LINK_MISMATCH')

    def test_resealed_external_fact_reason_must_fit_the_string_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            seed_reason_workspace(directory)
            document = json.loads((Path(directory) / FILE_NAME).read_bytes())
            section = document['overlay']
            fact = next(e for e in section['journal'] if e['overlay_id'] == 'reason-fact')
            for size in (64, 65):
                fact['payload']['operator_reason'] = 'x' * size
                section['section_sha256'] = section_checksum(section)
                report = audit_workspace_bytes(canonical_bytes(document), workspace=directory)
                self.assertEqual(report['failed_check'], None if size == 64 else 'service_restore', report)

    def test_reason_digest_restore_validation_and_tamper_limits(self):
        import copy
        from capital.service import digest
        with tempfile.TemporaryDirectory() as directory:
            seed_reason_workspace(directory)
            path = Path(directory) / FILE_NAME
            original = json.loads(path.read_bytes())
            before = path.read_bytes()
            report = audit_workspace(directory)
            self.assertTrue(report['ok'], report)
            self.assertEqual(report['checks']['receipt_journal_fingerprints'], 'MATCHED')
            self.assertEqual(report['recon_status'], 'MATCHED')
            reasons = {'f04': {'reason-offer': 'SIMULATED offer context'},
                       'overlay': {'reason-clock': 'SIMULATED clock context', 'reason-payment': 'SIMULATED payment context',
                                   'reason-fact': 'SIMULATED fact context'}}
            self.assertEqual(report['operator_reasons'], {'count': 4, 'sha256': digest(reasons)})
            self.assertEqual(path.read_bytes(), before)
            for target, invalid, reseal, expected in [
                ('f04', False, False, 'payload_sha256'),
                ('overlay', False, False, 'service_restore'),
                ('f04', True, True, 'service_restore'),
                ('overlay', True, True, 'service_restore'),
                ('f04', False, True, None),
                ('overlay', False, True, None),
                ('external_fact', False, False, 'service_restore'),
                ('external_fact', True, True, 'service_restore'),
                ('external_fact', False, True, None),
            ]:
                with self.subTest(target=target, invalid=invalid, reseal=reseal):
                    doc = copy.deepcopy(original)
                    reason = '\n' if invalid else 'SIMULATED edited context'
                    if target == 'f04':
                        doc['payload']['receipts']['reason-offer']['receipt']['operator_reason'] = reason
                        if reseal: doc['payload_sha256'] = digest(doc['payload'])
                    else:
                        overlay_id = 'reason-fact' if target == 'external_fact' else 'reason-clock'
                        entry = next(e for e in doc['overlay']['journal'] if e['overlay_id'] == overlay_id)
                        entry['payload']['operator_reason'] = reason
                        if reseal: doc['overlay']['section_sha256'] = section_checksum(doc['overlay'])
                    path.write_bytes(canonical_bytes(doc))
                    damaged = path.read_bytes()
                    result = audit_workspace(directory)
                    self.assertEqual(result['failed_check'], expected, result)
                    if expected is None:
                        self.assertTrue(result['ok'])
                        self.assertNotEqual(result['operator_reasons']['sha256'], report['operator_reasons']['sha256'])
                    self.assertEqual(path.read_bytes(), damaged)

if __name__ == '__main__':
    unittest.main()


class CandidateAllowanceAuditTests(unittest.TestCase):
    def test_opt_in_candidate_matches_live_with_empty_overlay_while_lock_held(self):
        with tempfile.TemporaryDirectory() as directory:
            seed_workspace(directory)
            held = FileWorkspace.open(directory)
            try:
                from capital.service import CapitalService
                from capital.recon import COA_CHECK_IDS
                service = CapitalService(held)
                before = snapshot(directory)
                live = service.reconciliation(None, 'coa-candidate')
                report = audit_workspace(directory, mode='coa-candidate')
                self.assertTrue(report['ok'])
                self.assertEqual(report['recon']['checks'], live['checks'])
                self.assertEqual(report['recon']['scope'], live['scope'])
                self.assertEqual(report['recon']['checks'][-1]['allowance']['requirement_krw'], 30750)
                self.assertEqual(report['recon']['checks'][-1]['allowance']['outcome'], 'MATCH')
                plain = audit_workspace(directory)
                self.assertFalse(any(c['id'] in COA_CHECK_IDS for c in plain['recon']['checks']))
                self.assertEqual(snapshot(directory), before)
                with self.assertRaises(WorkspaceError):
                    FileWorkspace.open(directory)
                proc = subprocess.run([sys.executable, '-m', 'capital.verify', '--workspace', directory,
                                       '--mode', 'coa-candidate'], cwd=ROOT, capture_output=True, text=True, timeout=30)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(json.loads(proc.stdout)['recon']['checks'], live['checks'])
            finally:
                held.close()

    def test_nonempty_overlay_parity_and_mismatch_exit_one(self):
        with tempfile.TemporaryDirectory() as directory:
            storage = FileWorkspace.open(directory)
            try:
                from capital.service import CapitalService
                from tests.test_overlay import draw_book, run
                service = CapitalService(storage)
                draw_book(service, amount=66)
                draw_book(service, advance='sim-b', amount=66, prefix='b')
                tick(service, 'one', 0, 1)
                before = snapshot(directory)
                live = service.reconciliation(None, 'coa-candidate')
                report = audit_workspace_bytes((Path(directory) / FILE_NAME).read_bytes(),
                                               workspace=directory, mode='coa-candidate')
                self.assertFalse(report['ok'])
                self.assertEqual(report['failed_check'], 'recon')
                self.assertEqual(report['recon']['checks'], live['checks'])
                self.assertEqual(report['recon']['scope'], live['scope'])
                self.assertEqual(report['recon']['checks'][-1]['allowance']['delta_krw'], 1)
                self.assertTrue(audit_workspace(directory)['ok'])
                proc = subprocess.run([sys.executable, '-m', 'capital.verify', '--workspace', directory,
                                       '--mode', 'coa-candidate'], cwd=ROOT, capture_output=True, text=True, timeout=30)
                self.assertEqual(proc.returncode, 1)
                self.assertEqual(snapshot(directory), before)
            finally:
                storage.close()

    def test_candidate_mode_preserves_staged_file_failure(self):
        report = audit_workspace_bytes(None, workspace='absent', mode='coa-candidate')
        self.assertFalse(report['ok'])
        self.assertEqual(report['failed_check'], 'workspace_file')
        self.assertIsNone(report['recon'])
        with self.assertRaises(ValueError):
            audit_workspace_bytes(None, workspace='absent', mode='unknown')

    def test_cli_mode_is_rejected_outside_workspace_audit(self):
        for args in (['manifest.json'], ['--facts', 'facts']):
            proc = subprocess.run([sys.executable, '-m', 'capital.verify', *args, '--mode', 'coa-candidate'],
                                  cwd=ROOT, capture_output=True, text=True, timeout=30)
            self.assertEqual(proc.returncode, 2)
            self.assertIn('--mode applies only to --workspace', proc.stderr)
