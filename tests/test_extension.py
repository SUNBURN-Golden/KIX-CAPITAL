"""SIMULATED one-time human extension, clock cut, replay, read models and save boundary."""
import copy
import hashlib
import json
import os
import tempfile
import threading
import unittest
from fractions import Fraction
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from capital import extension, overlay
from capital.resources import note_path
from capital.server import make_server
from capital.service import ApiError, CapitalService
from capital.store import FileWorkspace, InMemoryStorage, canonical_bytes
from capital.terms import read_decision_block
from capital.verify import verify_manifest
from tests import facade_schema
from test_allowance import candidate, changes
from test_margin import drawn_then_refunded
from test_overlay import TERMS_NOTE, draw_book, f04_view, row, run, tick
from test_recovery import cmd


def request(service, key='extend', days=20, labels=('human',), **kw):
    return cmd(service, 'extend_maturity', key, extension_days=days,
               approvals=[{'approver_label': label} for label in labels], **kw)


def book(day=0, **kwargs):
    service = CapitalService(**kwargs)
    draw_book(service)
    if day:
        tick(service, 'first', 0, day)
    return service


def cut(service):
    return (f04_view(service), copy.deepcopy(service.receipts), canonical_bytes(service.overlay_entries),
            overlay.state_digest(overlay.fold(service.overlay_entries)), service.storage.load())


class ExtensionTests(unittest.TestCase):
    def refused(self, service, body, code, role='organizer', status=409):
        before = cut(service)
        with self.assertRaises(ApiError) as caught:
            service.overlay_command(body, role=role)
        self.assertEqual((caught.exception.code, caught.exception.status), (code, status))
        self.assertEqual(before, cut(service))
        return caught.exception.detail

    def test_draw_day_one_entry_authority_digest_and_detached_lookup(self):
        service = book()
        before = f04_view(service)
        old_digest = service.export_manifest()['content_digest']
        body = request(service, days=30, labels=('한', 'a', 'a'), proposal_id='sim-proposal')
        receipt = service.overlay_command(body)
        self.assertFalse(receipt['transport_duplicate'])
        self.assertEqual(before, f04_view(service))
        self.assertEqual(len(service.overlay_entries), 1)
        fact, = service.overlay_entries
        self.assertEqual((fact['after_journal_index'], fact['kind'], fact['sim_day']), (4, 'MATURITY_EXTENSION', 0))
        p = fact['payload']
        record = read_decision_block(note_path(extension.NOTE))['entries'][extension.ITEMS[-1]]['value']
        self.assertEqual(set(fact), set(record['entry_fields']))
        self.assertEqual(set(p), set(record['payload_fields']))
        self.assertEqual(p['terms_refs'], {
            'terms_version': 'CAPITAL-TERMS-V1', 'note_sha256': hashlib.sha256(TERMS_NOTE.read_bytes()).hexdigest(),
            'clause_paths': record['terms_refs_schema']['properties']['clause_paths']['const']})
        self.assertEqual(p['authority'], {'role': 'HUMAN_OPERATOR', 'proposal_id': 'sim-proposal',
                                         'approvals': [{'approver_label': 'a'}, {'approver_label': '한'}]})
        self.assertEqual((p['new_maturity_sim_day'], p['fee_krw'], p['tier']), (90, 0, 'T1'))
        receipt['entry']['authority'].clear()
        self.assertEqual(service.overlay_state('extend')['operation']['entry'], p)
        self.assertTrue(p['authority'])
        manifest = service.export_manifest()
        self.assertNotEqual(manifest['content_digest'], old_digest)
        self.assertTrue(verify_manifest(manifest)['ok'])
        tick(service, 'later', 0, 70)
        self.assertEqual(row(service)['default_interest_due_krw'], 0)
        original = cut(service)
        self.assertTrue(service.overlay_command(body)['transport_duplicate'])
        self.assertEqual(cut(service), original)
        self.refused(service, {**body, 'extension_days': 1}, 'IDEMPOTENCY_CONFLICT')
        self.refused(service, body, 'EXTENSION_AGENT_FORBIDDEN', 'agent', 403)
        self.refused(service, request(service, 'new', day=0), 'SIM_CLOCK_STALE')
        self.assertEqual(self.refused(service, request(service, 'new'), 'EXTENSION_LIMIT')['reason'],
                         'EXTENSION_ALREADY_USED')

    def test_no_implicit_human_or_agent_approval_and_strict_threshold(self):
        service = book()
        self.refused(service, request(service, labels=(), proposal_id='sim-ai'), 'HUMAN_APPROVAL_REQUIRED')
        self.refused(service, request(service, days=True), 'INVALID_ARGUMENTS', status=400)
        self.refused(service, request(service, labels=(' ',)), 'INVALID_ARGUMENTS', status=400)
        self.refused(service, request(service, fee_krw=1), 'INVALID_COMMAND', status=400)
        self.refused(service, request(service), 'ROLE_FORBIDDEN', 'auditor', 403)
        # Exercise the strict comparison without increasing any financial cap.
        service.extension_policy['threshold'] = 89999
        self.refused(service, request(service, labels=('one', 'one')), 'TWO_PERSON_REQUIRED')
        service.overlay_command(request(service, labels=('two', 'one')))
        service = book()
        service.extension_policy['threshold'] = 90000
        service.overlay_command(request(service))

    def test_missing_and_deferred_decisions_fail_closed(self):
        service = book(2, extension_policy=None)
        self.assertEqual(service.overlay_state()['extension_options'][0]['reason'], 'NOT_BOUND')
        self.refused(service, request(service), 'NOT_BOUND', status=400)
        for name in extension.ITEMS:
            block = read_decision_block(note_path(extension.NOTE))
            block['entries'][name]['status'] = 'DEFERRED'
            with self.subTest(name=name), patch.object(extension, 'read_decision_block', return_value=block):
                self.assertIsNone(extension.load_policy(service.terms))

    def test_window_last_grace_day_and_settlement_linked_hard_cap_no_clipping(self):
        service = book(70)
        for bad in (-1, 0, 9, 31):
            detail = self.refused(service, request(service, days=bad), 'EXTENSION_CAP_EXCEEDED')
            self.assertEqual((detail['min_admissible_extension_days'], detail['max_admissible_extension_days']), (10, 30))
        service.overlay_command(request(service, days=10))
        tick(service, 'next', 70, 81)
        self.refused(service, request(service, 'second'), 'EXTENSION_DEFAULT_ELIGIBLE')
        self.assertEqual(row(service)['default_interest_due_krw'], 90000 * 21 * 1000 // 3650000)
        service = book()
        # Supply a draw schedule from the real settlement-linked calculator.
        subject = service._overlay_subjects([])[0]
        ledger = service.terms.ledger_terms(subject['case'], subject['claim'], gate=subject['gate'],
                                           draw_day=0, expected_settlement_cash_day=156)
        self.assertEqual(ledger['maturity_day'], 170)
        with patch.object(service, '_ledger_terms', return_value=ledger):
            tick(service, 'linked', 0, 175)
        detail = self.refused(service, request(service, days=11), 'EXTENSION_CAP_EXCEEDED')
        self.assertEqual((detail['min_admissible_extension_days'], detail['max_admissible_extension_days']), (5, 10))
        self.assertEqual(service.overlay_command(request(service, days=10))['maturity_day'], 180)
        self.assertEqual(service.forecast(service.instance_id, expected_settlement_cash_day=4)['advances'][0]['maturity_day'], 180)
        restored = CapitalService(service.storage)
        self.assertEqual(row(restored)['maturity_day'], 180)
        self.assertTrue(verify_manifest(restored.export_manifest())['ok'])

    def test_late_draw_and_later_repayment_do_not_change_the_approved_cut(self):
        service = CapitalService()
        tick(service, 'start', 0, 12)
        draw_book(service)
        before = service.snapshot()
        body = request(service)
        service.overlay_command(body)
        after = service.snapshot()
        for key in ('operation_count', 'state_digest', 'cases'):
            self.assertEqual(before[key], after[key])
        run(service, 'repay', 'sim-a', 'later-payment', amount=10000, sequence=1)
        tick(service, 'next', 12, 15)
        restored = CapitalService(service.storage, extension_policy=None)
        self.assertEqual(restored.workspace_status, 'ACTIVE')
        self.assertEqual(restored.overlay_state()['overlay_state_digest'], service.overlay_state()['overlay_state_digest'])
        self.assertTrue(restored.overlay_command({**body, 'instance_id': restored.instance_id})['transport_duplicate'])
        self.assertEqual(row(restored)['maturity_day'], 92)
        rollup = restored.terms_portfolio(restored.instance_id, draw_day=0, as_of_day=20)['rows'][0]
        self.assertEqual((rollup['draw_day'], rollup['term_days'], rollup['contractual_days']), (12, 80, 8))
        self.assertEqual(rollup['contract_interest_krw'], 80000 * 8 * 700 // 3650000)
        self.assertTrue(verify_manifest(restored.export_manifest())['ok'])

    def test_resealed_false_identity_or_command_principal_is_unreadable(self):
        service = book(5)
        service.overlay_command(request(service))
        for key, forged in (('claim_id', 'sim-other'), ('beneficiary_role', 'other'),
                            ('outstanding_principal_krw_at_command', 1)):
            with self.subTest(key=key):
                entries = copy.deepcopy(service.overlay_entries)
                entries[-1]['payload'][key] = forged
                store = InMemoryStorage.from_envelope({**service.storage.load(), 'overlay': overlay.build_section(entries)})
                before = store.load()
                self.assertEqual(CapitalService(store).workspace_status, 'WORKSPACE_UNREADABLE')
                self.assertEqual(store.load(), before)

    def test_margin_cure_acceleration_default_and_terminal_refusals(self):
        service = book(71)
        self.refused(service, request(service), 'EXTENSION_DEFAULT_ELIGIBLE')
        service = book(1)
        run(service, 'default', 'sim-a', 'def')
        self.refused(service, request(service), 'EXTENSION_DEFAULT_ELIGIBLE')
        service = book(1)
        service.overlay_command(cmd(service, 'record_acceleration', 'event', event='EVIDENCE_FRAUD_FINDING'))
        tick(service, 'default-day', 1, 80)
        self.refused(service, request(service), 'EXTENSION_AFTER_ACCELERATION')
        service = book()
        run(service, 'repay', 'sim-a', 'full', amount=90000, sequence=1)
        self.refused(service, request(service), 'EXTENSION_NOT_LIVE')
        self.refused(service, request(service, ref='sim-missing'), 'EXTENSION_NOT_LIVE')
        _, service = drawn_then_refunded()
        tick(service, 'call', 0, 3)
        self.refused(service, request(service), 'EXTENSION_MARGIN_CALL_OPEN')
        run(service, 'repay', 'sim-a', 'cure', amount=2, sequence=1)
        tick(service, 'cured', 3, 4)
        service.overlay_command(request(service))
        _, service = drawn_then_refunded()
        tick(service, 'call', 0, 3)
        tick(service, 'acceleration', 3, 9)
        self.refused(service, request(service), 'EXTENSION_AFTER_ACCELERATION')

    def test_grace_history_allowance_split_and_followup_acceleration(self):
        service = book(65)
        i = service.instance_id
        prior = service.terms_portfolio(i, as_of_day=65)['rows'][0]
        before = changes(candidate(service))
        receipt = service.overlay_command(request(service))
        self.assertEqual(receipt['entry']['accrued_default_interest_kept_krw'], 90000 * 5 * 1000 // 3650000)
        self.assertEqual(changes(candidate(service)), before + [('sim-a', 65, 'extend', -21150)])
        self.assertEqual(service.terms_portfolio(i, as_of_day=64)['rows'][0]['maturity_day'], 60)
        portfolio = service.terms_portfolio(i, as_of_day=80, expected_settlement_cash_day=1)['rows'][0]
        self.assertEqual(portfolio['cap_check'], prior['cap_check'])
        self.assertEqual((portfolio['contractual_days'], portfolio['default_days']), (75, 5))
        expected = Fraction(90000 * (75 * 700 + 5 * 1000), 3650000)
        self.assertEqual(Fraction(portfolio['exact']), expected)
        snapshot = service.portfolio_snapshot(i)
        self.assertTrue(snapshot['complete'])
        self.assertEqual(snapshot['risk']['reserve']['requirement_krw'], 1350)
        for key in ('forecast', 'covenants'):
            self.assertEqual(snapshot[key]['advances'][0]['maturity_day'], 80)
        self.assertEqual(snapshot['terms_rollup']['rows'][0]['maturity_day'], 80)
        tick(service, 'future', 65, 68)
        service.overlay_command(cmd(service, 'record_acceleration', 'event', event='EVIDENCE_FRAUD_FINDING'))
        tick(service, 'late', 68, 71)
        self.assertEqual(row(service)['maturity_day'], 68)
        self.assertEqual(row(service)['interest_due_krw'], 90000 * 63 * 700 // 3650000)
        self.assertEqual(row(service)['default_interest_due_krw'], 90000 * 8 * 1000 // 3650000)

    def test_grace_payment_is_credited_once_in_all_readers(self):
        service = book(65)
        i = service.instance_id
        paid = row(service)['interest_due_krw'] + row(service)['default_interest_due_krw']
        service.overlay_command(cmd(service, 'post_repayment', 'partial', amount_krw=paid + 10000))
        fact = service.overlay_command(request(service))['entry']
        self.assertEqual(fact['outstanding_principal_krw_at_command'], 80000)
        self.assertEqual(fact['accrued_default_interest_kept_krw'], 123)
        before = cut(service)
        expected = Fraction(90000 * (60 * 700 + 5 * 1000) + 80000 * 15 * 700, 3650000) - paid
        allocation = service.case_allocation('sim-a', i, draw_day=0, as_of_day=80, cash=90000)
        self.assertEqual(allocation['interest']['default_interest_due_krw'], 0)
        self.assertEqual(Fraction(allocation['interest']['exact']), expected)
        self.assertEqual(Fraction(service.terms_portfolio(i, as_of_day=80)['rows'][0]['exact']), expected)
        forecast = service.forecast(i, expected_settlement_cash_day=140)['advances'][0]
        self.assertEqual([leg['day'] for leg in forecast['legs']], [140, 80, 80])
        self.assertEqual(Fraction(forecast['legs'][1]['exact']), expected)
        self.assertEqual(cut(service), before)
        tick(service, 'at-maturity', 65, 80)
        self.assertEqual(row(service)['interest_due_krw'], allocation['interest']['interest_due_krw'])

    def test_restore_and_crash_on_both_sides_of_atomic_replace(self):
        replace = os.replace
        for after in (False, True, None):
            with self.subTest(after=after), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / 'workspace.json'
                port = FileWorkspace.open(tmp)
                try:
                    service = book(65, storage=port)
                    old = path.read_bytes()
                    old_digest = service.overlay_state()['overlay_state_digest']
                    body = request(service)

                    def interrupt(src, dest):
                        if after:
                            replace(src, dest)
                        raise OSError('injected response loss')

                    if after is None:
                        service.overlay_command(body)
                        expected = service.overlay_state()['overlay_state_digest']
                    else:
                        with patch('capital.store.os.replace', side_effect=interrupt), self.assertRaises(ApiError) as exc:
                            service.overlay_command(body)
                        self.assertEqual(exc.exception.code, 'WORKSPACE_WRITE_FAILED')
                        self.assertEqual(service.overlay_state()['overlay_state_digest'], old_digest)
                        if not after:
                            self.assertEqual(path.read_bytes(), old)
                        expected = json.loads(path.read_bytes())['overlay']['overlay_state']['digest']
                    recorded = path.read_bytes()
                finally:
                    port.close()
                port = FileWorkspace.open(tmp)
                try:
                    restored = CapitalService(port)
                    self.assertEqual(restored.workspace_status, 'ACTIVE')
                    view = restored.overlay_state('extend')
                    self.assertEqual(view['overlay_state_digest'], expected)
                    self.assertEqual(view['operation']['outcome'], 'UNKNOWN' if after is False else 'APPLIED')
                    if after is False:
                        self.assertFalse(view['operation']['retry_authorized'])
                    self.assertEqual(path.read_bytes(), recorded)
                finally:
                    port.close()

    def test_two_requests_compete_for_one_decision_record(self):
        service = book(10)
        start = threading.Barrier(2)
        outcomes = []

        def attempt(key):
            body = request(service, key)
            start.wait(timeout=5)
            try:
                outcomes.append(service.overlay_command(body)['outcome'])
            except ApiError as exc:
                outcomes.append(exc.code)

        workers = [threading.Thread(target=attempt, args=(key,)) for key in ('first-extension', 'second-extension')]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=5)
        self.assertCountEqual(outcomes, ['APPLIED', 'EXTENSION_LIMIT'])
        self.assertEqual(service.overlay_state()['capacity']['decision_records']['current'], 2)
        limits = {**overlay.load_bounds(), 'DECISION_RECORDS_MAX': 1}
        service = book(1, overlay_bounds=limits)
        self.assertEqual(self.refused(service, request(service), 'SIMULATION_CAPACITY')['bound'], 'DECISION_RECORDS_MAX')

    def test_dossier_extension_fields_match_evaluated_terms(self):
        definitions = facade_schema.load_contract()['definitions']
        line = definitions['dossier_terms_line']
        self.assertIs(line['additionalProperties'], False)
        for field in ('maturity_extended', 'maturity_day', 'original_maturity_sim_day', 'extension_days'):
            with self.subTest(field=field):
                self.assertNotIn(field, line['required'])
                self.assertEqual(line['properties'][field], definitions['terms_case_evaluated']['properties'][field])

    def test_loopback_command_and_readers_match_closed_facade(self):
        contract = facade_schema.load_contract()
        server = make_server(0)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(worker.join, 5)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        service = server.service
        draw_book(service)
        tick(service, 'first', 0, 60)
        i = service.instance_id

        def call(path, body=None):
            method = 'POST' if body else 'GET'
            client = HTTPConnection('127.0.0.1', server.server_port, timeout=5)
            try:
                client.request(method, path, body=json.dumps(body) if body else None,
                               headers={'Content-Type': 'application/json', 'X-Capital-Token': token} if token else {})
                response = client.getresponse()
                value = json.loads(response.read())
            finally:
                client.close()
            self.assertEqual(response.status, 200, value)
            route = path.split('?')[0].replace('sim-a', '{advance_id}')
            spec = next(r for r in contract['routes'] if r['method'] == method and r['path'] == route)
            if body:
                facade_schema.validate(body, spec['request'], contract)
            facade_schema.validate(value, spec['response'], contract)
            return value

        token = ''
        token = call('/api/state')['local_token']
        dossier_path = f'/api/cases/sim-a/dossier?instance_id={i}'
        original_line = call(dossier_path)['terms_line']
        self.assertNotIn('maturity_extended', original_line)
        body = request(service)
        receipt = call('/api/overlay/commands', body)
        self.assertEqual(receipt['maturity_day'], 80)
        before = cut(service)
        lookup = call('/api/overlay?operation_id=extend')
        self.assertEqual(lookup['operation']['entry'], receipt['entry'])
        self.assertFalse(lookup['extension_options'][0]['eligible'])
        self.assertEqual(lookup['extension_options'][0]['reason'], 'EXTENSION_ALREADY_USED')
        unknown = call('/api/overlay?operation_id=lost')['operation']
        self.assertEqual(unknown, {'outcome': 'UNKNOWN', 'operation_id': 'lost', 'retry_authorized': False})
        case = call(f'/api/terms/sim-a?instance_id={i}&draw_day=0&as_of_day=80')
        extended_line = call(dossier_path)['terms_line']
        allocation = call(f'/api/terms/sim-a/allocation?instance_id={i}&as_of_day=80&cash=90000')
        portfolio = call(f'/api/terms/portfolio?instance_id={i}&as_of_day=80')
        forecast = call(f'/api/terms/portfolio/forecast?instance_id={i}')
        for item in (case, case['schedule'], extended_line, extended_line['schedule'],
                     allocation, allocation['interest'], portfolio['rows'][0], forecast['advances'][0]):
            self.assertTrue(item['maturity_extended'])
            self.assertEqual((item['original_maturity_sim_day'], item['maturity_day'], item['extension_days']),
                             (60, 80, 20))
        self.assertEqual(case['schedule']['default_eligible_day'], 91)
        self.assertEqual(before, cut(service))
