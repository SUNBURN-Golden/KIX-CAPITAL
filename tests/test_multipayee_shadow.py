"""SIMULATED single-cut allocation, policy overrides and read-only facade."""
import ast
from copy import deepcopy
import hashlib
from http.client import HTTPConnection
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import threading
import unittest

from capital.multipayee_shadow import compare_allocations
from capital.resources import note_path, read_note
from capital.server import make_server
from capital.service import CapitalService
from capital.shadow import DecisionNoteShadow, FALSE_FLAGS
from scripts import multipayee_shadow_vectors as vectors
from tests.facade_schema import load_contract, validate, SchemaError
from tests.test_overlay import draw_book, tick

ROOT = Path(__file__).resolve().parents[1]
NOTES = dict(path='CAPITAL_SETTLEMENT_POLICY.md', shadow_path='CAPITAL_SHADOW_POLICY.md',
             multipayee_path='CAPITAL_MULTIPAYEE_SHADOW.md')
MULTI = read_note(note_path(NOTES['multipayee_path']))['block']['entries']
ORDER = read_note(note_path(NOTES['path']))['block']['entries']['allocation_order']['value']
CLASSES = [row['id'] for row in ORDER['class_table_ordered']]
LIMITS = MULTI['fixture_capacity_bounds']['value']
CASES = json.loads(vectors.VECTORS.read_bytes())['cases']
CASH = 'shadow_cash_krw'
DUE = 'shadow_remaining_obligation_krw'


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def row(label='fx-a', group=CLASSES[0], due=1):
    return dict(payee_label=label, class_id=group, shadow_remaining_obligation_krw=due)


def cut(*rows, cash=1):
    return dict(schema='CAPITAL-MULTIPAYEE-SHADOW-INPUT-V1', fixture_id='fx-a',
                snapshot_id='fx-b', shadow_cash_krw=cash, payees=list(rows))


class AllocationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = DecisionNoteShadow()
        cls.contract = load_contract()

    def evaluate(self, data, port=None):
        raw = data if isinstance(data, bytes) else encode(data)
        saved = bytes(bytearray(raw))
        result = (port or self.port).multipayee_allocation(raw)
        self.assertEqual(raw, saved)
        self.assertEqual(result['input_digest'], digest(raw if result['snapshot'] is None else encode(result['snapshot'])))
        self.assertEqual(result['result_digest'], digest(encode({k: v for k, v in result.items() if k != 'result_digest'})))
        if result['adapter_outcome'] != 'NOT_BOUND':
            rule = {k: result[k] for k in ('unit', 'algorithm_id', 'currency', 'shadow_rules_version', 'policy_version')}
            rule['policies'] = {r['decision_id']: r['note_sha256'] for r in result['policy_refs'].values()}
            self.assertEqual(result['rule_digest'], digest(encode(rule)))
        for flag in (*FALSE_FLAGS, 'effects_applied', 'fsm_expressible'):
            self.assertIs(result[flag], False)
        self.assertEqual(result['reconciliation'], 'NOT_COMPARABLE')
        self.assertEqual(result['mode'], 'SHADOW_NOT_APPLIED')
        validate(result, {'$ref': '#/definitions/multipayee_result'}, self.contract)
        return result

    def refused(self, data, reason, port=None):
        result = self.evaluate(data, port)
        self.assertEqual(result['reason'], reason)
        if reason == 'POLICY_LOAD_FAILURE':
            expected = 'NOT_BOUND', 'SHADOW_NOT_BOUND'
            self.assertIsNone(result['rule_digest'])
        elif reason in LIMITS:
            inconsistent = reason in ('shadow_cash_limit_krw', 'shadow_row_obligation_limit_krw')
            expected = 'SIMULATION_CAPACITY', 'SHADOW_INCONSISTENT' if inconsistent else 'SHADOW_DEFERRED'
        else:
            unknown = reason in ('UNKNOWN_CLASS', 'INVALID_CLASS', 'MISSING_FIELD')
            expected = 'INVALID_INPUT', 'SHADOW_INPUT_UNKNOWN' if unknown else 'SHADOW_INCONSISTENT'
        self.assertEqual((result['adapter_outcome'], result['shadow_status']), expected)
        self.assertEqual(result['rows'], [])
        for key in ('snapshot', 'shadow_total_allocated_krw', 'shadow_unallocated_cash_krw'):
            self.assertIsNone(result[key])
        return result

    def override(self, keyword, change):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        block = read_note(note_path(NOTES[keyword]))['block']
        change(block)
        path = Path(tmp.name) / 'override.md'
        path.write_bytes(b'```capital-decision-v1\n' + encode(block) + b'\n```\n')
        return DecisionNoteShadow(**{keyword: path}), path

    def test_hand_cases_and_read_only_checker_diagnostics(self):
        self.assertEqual(vectors.check(vectors.VECTORS), 7)
        catalog = CapitalService().policy_shadow()['multipayee_allocation']
        for case in CASES:
            data = vectors.snapshot(case)
            result = self.evaluate(data)
            self.assertEqual(result['adapter_outcome'], 'COMPUTED')
            if case['fixture_id'] in catalog:
                self.assertEqual(catalog[case['fixture_id']], result)
            data['payees'].reverse()
            self.assertEqual(self.evaluate(data), result)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'corrupt.json'
            modified = json.loads(vectors.VECTORS.read_bytes())
            modified['cases'][0]['lines'][0][3] = 0
            path.write_bytes(encode(modified))
            run = subprocess.run([sys.executable, str(vectors.__file__), '--check', '--file', str(path)],
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, 1)
            self.assertIn('fx-shortfall.rows[2].shadow_allocation_krw', run.stderr)
            self.assertEqual(path.read_bytes(), encode(modified))

    def test_seeded_permutations_priority_conservation_and_caps(self):
        rng = random.Random(1027)
        for _ in range(80):
            rows = [row(f'fx-{i}', rng.choice(CLASSES), rng.randrange(12)) for i in range(rng.randrange(1, 45))]
            cash = rng.randrange(sum(r[DUE] for r in rows) + 10)
            data = cut(*rows, cash=cash)
            result = self.evaluate(data)
            self.assertEqual(result['adapter_outcome'], 'COMPUTED')
            original = sorted(rows, key=lambda r: r['payee_label'])
            self.assertEqual(result['snapshot']['payees'], original)
            self.assertEqual(len(result['rows']), len(original))
            totals = dict.fromkeys(CLASSES, 0)
            for src, out in zip(original, result['rows']):
                self.assertEqual(out['payee_label'], src['payee_label'])
                self.assertEqual(out['class_id'], src['class_id'])
                paid = out['shadow_allocation_krw']
                self.assertTrue(0 <= paid <= src[DUE])
                self.assertEqual(out['shadow_remaining_after_krw'], src[DUE] - paid)
                totals[src['class_id']] += paid
            for group in CLASSES:
                due = sum(line[DUE] for line in rows if line['class_id'] == group)
                self.assertEqual(totals[group], min(cash, due))
                cash -= totals[group]
            self.assertEqual(result['shadow_total_allocated_krw'], sum(totals.values()))
            self.assertEqual(result['shadow_unallocated_cash_krw'], cash)
            for _ in range(4):
                rng.shuffle(data['payees'])
                self.assertEqual(self.port.multipayee_allocation(encode(data)), result)
        ties = self.evaluate(cut(row('fx-a_'), row('fx-a0'), row('fx-a-'), cash=2))
        self.assertEqual([(r['payee_label'], r['shadow_allocation_krw']) for r in ties['rows']],
                         [('fx-a-', 1), ('fx-a0', 1), ('fx-a_', 0)])

    def test_schema_parse_and_amount_rejections(self):
        for raw in (b'\xff', b'{', b'NaN', b'Infinity', b'\xef\xbb\xbf{}', b'[' * 2000):
            self.refused(raw, 'INVALID_JSON')
        for raw in (b'{"x":0,"x":1}', b'{"payees":[{"x":1,"x":0}]}'):
            self.refused(raw, 'DUPLICATE_KEY')
        for obj in ([], None, dict(cut(), schema='V2'), dict(cut(), payees={}), cut(0)):
            self.refused(obj, 'SCHEMA_MISMATCH')
        for key in cut():
            obj = cut()
            del obj[key]
            self.refused(obj, 'MISSING_FIELD')
        for key in row():
            obj = row()
            del obj[key]
            self.refused(cut(obj), 'MISSING_FIELD')
        for obj in (dict(cut(), extra=1), cut(dict(row(), account='fake'))):
            self.refused(obj, 'UNKNOWN_FIELD')
        for bad in (False, True, None, 3.0, -1, '1', [], {}):
            self.refused(cut(cash=bad), 'INVALID_AMOUNT')
            self.refused(cut(row(due=bad)), 'INVALID_AMOUNT')
        for literal in (b'1e0', b'1e9999', b'0.0'):
            self.refused(encode(cut(cash=99)).replace(b'99', literal), 'INVALID_AMOUNT')
        self.refused(encode(cut(cash=99)).replace(b'99', b'9' * 5000), 'shadow_cash_limit_krw')
        for label in ('Fx-a', 'fx-', 'fx-x\n', 'fx-한', 'fx-_', ' fx-x', 1, None):
            self.refused(cut(row(label)), 'INVALID_IDENTIFIER')
            self.refused(dict(cut(), fixture_id=label), 'INVALID_IDENTIFIER')
            self.refused(dict(cut(), snapshot_id=label), 'INVALID_IDENTIFIER')
        for invalid in (False, None, '', '한', []):
            self.refused(cut(row(group=invalid)), 'INVALID_CLASS')
        self.refused(cut(row(), row()), 'DUPLICATE_LABEL')
        self.refused(cut(row(), row(group=CLASSES[1], due=0)), 'DUPLICATE_LABEL')
        self.refused(cut(row(group='UNKNOWN', due=0)), 'UNKNOWN_CLASS')

    def test_inclusive_limits_and_precedence(self):
        size = LIMITS['max_payload_bytes']
        self.assertEqual(self.evaluate(encode(cut()).ljust(size))['adapter_outcome'], 'COMPUTED')
        self.refused(b'!' * (size + 1), 'max_payload_bytes')
        count = LIMITS['max_payee_rows']
        rows = [row(f'fx-{i}') for i in range(count + 1)]
        self.assertEqual(len(self.evaluate(cut(*rows[:-1]))['rows']), count)
        self.refused(cut(*rows), 'max_payee_rows')
        self.refused(cut(*rows, {}), 'MISSING_FIELD')
        label = 'fx-' + 'x' * (LIMITS['max_identifier_bytes'] - 3)
        self.assertEqual(self.evaluate(dict(cut(row(label)), fixture_id=label, snapshot_id=label))['adapter_outcome'], 'COMPUTED')
        for obj in (cut(row(label + 'x')), dict(cut(), snapshot_id=label + 'x'), dict(cut(), fixture_id=label + 'x')):
            self.refused(obj, 'max_identifier_bytes')
        group = 'X' * LIMITS['max_class_identifier_bytes']
        self.refused(cut(row(group=group)), 'UNKNOWN_CLASS')
        self.refused(cut(row(group=group + 'X')), 'max_class_identifier_bytes')
        bound = LIMITS['shadow_total_obligation_limit_krw']
        self.assertEqual(self.evaluate(cut(row(due=bound), cash=bound))['shadow_total_allocated_krw'], bound)
        self.refused(cut(row(group='X'), cash=bound + 1), 'shadow_cash_limit_krw')
        self.refused(cut(row(due=bound), row('fx-b', due=bound + 1)), 'shadow_row_obligation_limit_krw')
        self.refused(cut(row(due=bound), row('fx-b', group='X')), 'shadow_total_obligation_limit_krw')

    def test_policy_dependencies_fail_closed_and_are_frozen(self):
        for keyword in NOTES:
            port, path = self.override(keyword, lambda b: None)
            result = self.evaluate(cut(), port)
            self.assertEqual(result['adapter_outcome'], 'COMPUTED')
            for raw in (b'broken', None):
                if raw is None:
                    path.unlink()
                else:
                    path.write_bytes(raw)
                self.assertEqual(self.evaluate(cut(), port), result)
                broken = DecisionNoteShadow(**{keyword: path})
                self.refused(b'invalid JSON', 'POLICY_LOAD_FAILURE', broken)
            for change in (dict(decision_id='other'), dict(provisional=1), dict(status='DEFERRED')):
                broken, _ = self.override(keyword, lambda b: b.update(change))
                self.refused(cut(), 'POLICY_LOAD_FAILURE', broken)
        for keyword, names in [('multipayee_path', MULTI), ('path', ['allocation_order']),
                               ('shadow_path', ['shadow_label_vocabulary', 'rounding_and_tiebreak_rules'])]:
            for name in names:
                with self.subTest(name=name):
                    port, _ = self.override(keyword, lambda b: b['entries'][name].update(status='UNDETERMINED'))
                    self.refused(cut(), 'POLICY_LOAD_FAILURE', port)
        self.assertEqual(self.evaluate(cut(), DecisionNoteShadow(terms_path=path))['adapter_outcome'], 'COMPUTED')
        port, _ = self.override('path', lambda b: b['entries'].pop('refund_bearer'))
        self.assertEqual(self.evaluate(cut(), port)['adapter_outcome'], 'COMPUTED')

    def test_policy_semantics_and_dynamic_limits(self):
        for key, value in [('max_payee_rows', True), ('max_payload_bytes', -1), ('shadow_cash_limit_krw', 0.5),
                           ('max_class_identifier_bytes', None), ('shadow_total_obligation_limit_krw', '9')]:
            port, _ = self.override('multipayee_path', lambda b: b['entries']['fixture_capacity_bounds']['value'].update({key: value}))
            self.refused(cut(), 'POLICY_LOAD_FAILURE', port)
        for change in (dict(method='SEQUENTIAL'), dict(class_table_ordered=[]),
                       dict(class_table_ordered=[{'id': 'X'}, {'id': 'X'}]), dict(within_class='reverse')):
            port, _ = self.override('path', lambda b: b['entries']['allocation_order']['value'].update(change))
            self.refused(cut(), 'POLICY_LOAD_FAILURE', port)
        for key, data in [('max_payee_rows', cut(row(), row('fx-b'))), ('shadow_cash_limit_krw', cut(cash=2)),
                          ('shadow_row_obligation_limit_krw', cut(row(due=2))),
                          ('shadow_total_obligation_limit_krw', cut(row(), row('fx-b')))]:
            port, path = self.override('multipayee_path', lambda b: b['entries']['fixture_capacity_bounds']['value'].update({key: 1}))
            changed = self.refused(data, key, port)
            self.assertEqual(changed['policy_refs']['multipayee']['note_sha256'], digest(path.read_bytes()))
            self.assertNotEqual(changed['rule_digest'], self.evaluate(data)['rule_digest'])

    def test_compare_payload_order_and_different_policies(self):
        data = vectors.snapshot(CASES[0])
        baseline = self.evaluate(data)
        port, path = self.override('path', lambda b: b['entries']['allocation_order']['value']['class_table_ordered'].reverse())
        candidate = self.evaluate(data, port)
        self.assertNotEqual(baseline['rule_digest'], candidate['rule_digest'])
        self.assertEqual(baseline['input_digest'], candidate['input_digest'])
        candidate['snapshot']['payees'].reverse()
        candidate['rows'].reverse()
        saved = deepcopy((baseline, candidate))
        diff = compare_allocations(baseline, candidate)
        self.assertEqual(diff['comparison_state'], 'COMPARABLE')
        self.assertEqual(diff['reconciliation'], 'NOT_COMPARABLE')
        self.assertEqual([r['shadow_allocation_delta_krw'] for r in diff['rows']], [5, -3, -2])
        self.assertEqual([r['shadow_remaining_after_delta_krw'] for r in diff['rows']], [-5, 3, 2])
        self.assertEqual(diff['shadow_total_allocated_delta_krw'], 0)
        self.assertEqual(diff['shadow_unallocated_cash_delta_krw'], 0)
        self.assertEqual(diff['candidate']['policy_refs']['settlement']['note_sha256'], digest(path.read_bytes()))
        self.assertEqual(diff['baseline']['policy_refs'], baseline['policy_refs'])
        diff['baseline']['policy_refs'].clear()
        self.assertEqual((baseline, candidate), saved)

    def test_comparison_signed_total_and_cash_deltas(self):
        baseline = self.evaluate(cut(row()))
        # Synthetic comparison with a different policy that left the unit unallocated.
        candidate = deepcopy(baseline)
        candidate.update(algorithm_id='SIMULATED-ALTERNATIVE', shadow_total_allocated_krw=0,
                         shadow_unallocated_cash_krw=1)
        candidate['rows'][0].update(shadow_allocation_krw=0, shadow_remaining_after_krw=1)
        diff = compare_allocations(baseline, candidate)
        self.assertEqual(diff['comparison_state'], 'COMPARABLE')
        self.assertEqual(diff['shadow_total_allocated_delta_krw'], -1)
        self.assertEqual(diff['shadow_unallocated_cash_delta_krw'], 1)
        for flag in (*FALSE_FLAGS, 'effects_applied'):
            self.assertIs(diff[flag], False)

    def test_class_vocabulary_and_inherited_rules(self):
        def rename(block):
            block['entries']['allocation_order']['value']['class_table_ordered'][0]['id'] = 'NEW_GROUP'

        port, _ = self.override('path', rename)
        self.refused(cut(row()), 'UNKNOWN_CLASS', port)
        result = self.evaluate(cut(row(group='NEW_GROUP')), port)
        self.assertEqual(result['shadow_total_allocated_krw'], 1)
        for entry, change in [('shadow_label_vocabulary', dict(constant_false_flags=[])),
                              ('rounding_and_tiebreak_rules', dict(primitives={})),
                              ('rounding_and_tiebreak_rules', dict(rules_version='UNKNOWN'))]:
            port, _ = self.override('shadow_path', lambda b: b['entries'][entry]['value'].update(change))
            self.refused(cut(), 'POLICY_LOAD_FAILURE', port)
        for role in ('settlement', 'shadow', 'multipayee'):
            result = self.evaluate(cut())
            result['policy_refs'][role].clear()
            self.assertTrue(self.evaluate(cut())['policy_refs'][role]['note_sha256'])

    def test_comparison_requires_frozen_inputs_and_provenance(self):
        baseline = self.evaluate(cut(row()))
        for path, value in [('snapshot.fixture_id', 'fx-other'), ('snapshot.snapshot_id', 'fx-other'),
                            ('snapshot.shadow_cash_krw', 2), ('currency', 'USD'), ('unit', 'other'),
                            ('snapshot.payees.0.payee_label', 'fx-x'), ('snapshot.payees.0.class_id', CLASSES[-1]),
                            ('snapshot.payees.0.shadow_remaining_obligation_krw', 0),
                            ('policy_refs.shadow.note_sha256', None), ('policy_refs.multipayee.decision_id', ''),
                            ('algorithm_id', None), ('rule_digest', None), ('rows', [])]:
            other = deepcopy(baseline)
            keys = path.split('.')
            dest = other
            for key in keys[:-1]:
                dest = dest[int(key) if key.isdigit() else key]
            dest[keys[-1]] = value
            with self.subTest(path=path):
                self.incompatible(baseline, other)
        self.incompatible(self.evaluate(b'!'), baseline)

    def incompatible(self, left, right):
        diff = compare_allocations(left, right)
        self.assertEqual(diff['comparison_state'], 'NOT_COMPARABLE')
        self.assertTrue(diff['reason'])
        for key in ('rows', 'shadow_total_allocated_delta_krw', 'shadow_unallocated_cash_delta_krw'):
            self.assertIsNone(diff[key])

    def test_no_fsm_dependency_or_copied_priority_or_capacity(self):
        tree = ast.parse((ROOT / 'capital/multipayee_shadow.py').read_text())
        forbidden = set(CLASSES) | {v for v in LIMITS.values() if type(v) is int}
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant):
                self.assertNotIn(node.value, forbidden)
            if isinstance(node, ast.ImportFrom):
                self.assertIn(node.module, {'__future__', 'capital.resources', 'copy'})
            if isinstance(node, ast.Import):
                self.assertTrue(all(a.name in sys.stdlib_module_names for a in node.names))


class FacadeTests(unittest.TestCase):
    def test_catalog_is_closed_on_success_and_failure(self):
        contract = load_contract()
        schema = {'$ref': '#/definitions/policy_shadow'}
        with tempfile.TemporaryDirectory() as tmp:
            good = CapitalService().policy_shadow()
            bad = CapitalService(shadow=DecisionNoteShadow(multipayee_path=Path(tmp) / 'missing')).policy_shadow()
        self.assertEqual(len(good['items']), 5)
        self.assertEqual(good['items'], bad['items'])
        for body in (good, bad):
            validate(body, schema, contract)
            catalog = body['multipayee_allocation']
            self.assertEqual(set(catalog), {'fx-shortfall', 'fx-tie', 'fx-surplus'})
            result = catalog['fx-shortfall']
            for target in (catalog, result, result['policy_refs'], result['policy_refs']['shadow'],
                           *result['rows'], *([result['snapshot'], *result['snapshot']['payees']] if result['snapshot'] else [])):
                target['unknown'] = 0
                with self.assertRaises(SchemaError):
                    validate(body, schema, contract)
                del target['unknown']
            for key, invalid in [('effects_applied', True), ('input_digest', 'x'), ('funds_executed', 0),
                                 ('shadow_total_allocated_krw', None if body is good else 0)]:
                previous = result[key]
                result[key] = invalid
                with self.assertRaises(SchemaError):
                    validate(body, schema, contract)
                result[key] = previous

    def test_get_only_roles_and_populated_workspace_isolation(self):
        with tempfile.TemporaryDirectory() as tmp, make_server(0, workspace=tmp) as server:
            service = server.service
            draw_book(service)
            tick(service, 'allocation-clock', 0, 3)

            def state():
                return (service.storage.path.read_bytes(), encode(service.receipts),
                        service.snapshot()['operation_count'], service.machine.state_digest(),
                        deepcopy(service.machine.canonical_state()), encode(service.scenario_results),
                        service.overlay_state()['overlay_state_digest'], encode(service.overlay_entries),
                        service.policy_simulation())

            def request(role, method='GET', query=''):
                conn = HTTPConnection('127.0.0.1', server.server_port, timeout=5)
                try:
                    token = server.authorizer.bind_role(role)
                    conn.request(method, '/api/policy/shadow' + query, headers={'X-Capital-Token': token})
                    response = conn.getresponse()
                    return response.status, json.loads(response.read())
                finally:
                    conn.close()

            before = state()
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                for role in ('organizer', 'auditor'):
                    code, body = request(role)
                    self.assertEqual(code, 200)
                    self.assertEqual(body, service.policy_shadow())
                    self.assertEqual(body['observed_state_digest'], before[3])
                    self.assertIs(body['write_authorized'], False)
                    self.assertEqual(body['multipayee_allocation']['fx-tie']['shadow_total_allocated_krw'], 2)
                for role in ('observer', 'agent'):
                    code, body = request(role)
                    self.assertEqual((code, body['error']), (403, 'ROLE_FORBIDDEN'))
                self.assertNotEqual(request('organizer', 'POST')[0], 200)
                code, body = request('organizer', query='?shadow_cash_krw=999')
                if code == 200:
                    self.assertEqual(body, service.policy_shadow())
                else:
                    self.assertIn(code, (400, 404))
            finally:
                server.shutdown()
                worker.join()
            self.assertEqual(state(), before)
