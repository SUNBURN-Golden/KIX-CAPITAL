"""Direct, local ProjectionPort behavior and tests of the replacement checks themselves."""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from capital.coa import CoaCandidateProjection
from capital.projection import ProjectionError, SimulationProjection
from projection_conformance import (DEFAULT_CORPUS, MAX_BYTES, V1, V2,
                                    load_projection_vectors, run_projection_vectors)

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / 'scripts' / 'projection_vectors.py'
FACTORIES = {V1: SimulationProjection, V2: CoaCandidateProjection}


class Forwarder:
    def __init__(self, factory=SimulationProjection):
        self.delegate = factory()

    def project(self, journal, evidence, /):
        return self.delegate.project(journal, evidence)


class ProjectionVectorsTests(unittest.TestCase):
    def test_factories_and_structural_adapters(self):
        for profile, factory in FACTORIES.items():
            with self.subTest(profile=profile):
                report = run_projection_vectors(factory, profile=profile)
                self.assertEqual(report, dict(scope='LOCAL_PORT_CONFORMANCE', profile=profile,
                                              cases=40, accepted=8, rejected=32, label='SIMULATED',
                                              mode='READ_ONLY_FIXTURE', semantic_conformance=False,
                                              adoption='NOT_BOUND'))
                self.assertEqual(run_projection_vectors(lambda: Forwarder(factory), profile=profile), report)

    def test_profile_and_calling_convention(self):
        class KeywordOnly:
            def project(self, *, journal, evidence):
                return {}

        with self.assertRaises(TypeError):
            run_projection_vectors(Forwarder)
        with self.assertRaises(ValueError):
            run_projection_vectors(Forwarder, profile='automatic')
        with self.assertRaisesRegex(AssertionError, 'empty.*TypeError'):
            run_projection_vectors(KeywordOnly, profile=V1)
        with self.assertRaisesRegex(AssertionError, 'empty.*fresh'):
            singleton = Forwarder()
            run_projection_vectors(lambda: singleton, profile=V1)
        for profile, wrong in [(V1, CoaCandidateProjection), (V2, SimulationProjection)]:
            with self.assertRaisesRegex(AssertionError, f'{profile} empty'):
                run_projection_vectors(wrong, profile=profile)

    def test_lifecycle_facts_and_chart_distinctions(self):
        cases = {c['id']: c for c in load_projection_vectors()}
        for name, remaining in [('empty', 0), ('evidence-only', 0), ('offered-undrawn', 0),
                                ('multiple-advances', 100000), ('partial-repayment', 85000),
                                ('close', 40000), ('default', 40000), ('refund-evidence', 60000)]:
            case = cases[name]
            self.assertEqual(sum(row['outstanding'] for row in case['principal'].values()), remaining)
            v1, coa = (case['expected'][p] for p in FACTORIES)
            self.assertEqual(len(v1['entries']), len(case['journal']) + len(case['evidence']))
            self.assertEqual(len(coa['entries']), sum(bool(e['lines']) for e in v1['entries']))
            self.assertEqual(coa['memo_balances']['9150'], remaining)
        self.assertEqual(cases['close']['expected'][V2], cases['default']['expected'][V2])
        for profile in FACTORIES:
            refund = cases['refund-evidence']['expected'][profile]['entries']
            self.assertEqual(refund[0], cases['evidence-only']['expected'][profile]['entries'][0])
            self.assertEqual([e['txn_id'] for e in refund if e['lines']], ['evidence:C', 'draw-A'])

    def test_empty_overlay_preimage_and_unbound_status(self):
        preimage = dict(domain='KIX_CAPITAL_OVERLAY_STATE_DIGEST_V1', overlay_schema=1, state=dict(
            sim_day=0, clock_source='SIM_LOGICAL_CLOCK', terms_binding=None, advances={},
            sections=dict(clock=[], interest_ledger=[], recovery_ledger=[], decision_records=[], agent_proposals=[]),
            entry_count=0, last_after_journal_index=0))
        digest = hashlib.sha256(json.dumps(preimage, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        for case in load_projection_vectors():
            if 'expected' in case:
                book = case['expected'][V2]
                self.assertEqual(book['overlay_state_digest'], digest)
                self.assertEqual(len(book['chart_status']), 26)
                self.assertEqual(len(book['conservation']), 8)
                for key in ('allowance', 'reserve_pool'):
                    self.assertEqual(book[key]['status'], 'NOT_BOUND')


class FaultyPortTests(unittest.TestCase):
    def reject(self, factory, pattern, profile=V1):
        with self.assertRaisesRegex(AssertionError, pattern):
            run_projection_vectors(factory, profile=profile)

    def test_journal_and_evidence_mutations_including_error_path(self):
        class Mutator(Forwarder):
            def project(self, journal, evidence):
                try:
                    return super().project(journal, evidence)
                finally:
                    if target == 'body' and journal:
                        journal[0]['body']['amount'] += 1
                    elif target == 'replace' and journal:
                        journal[0]['body'] = journal[0]['body'].copy()
                    elif target == 'evidence' and evidence:
                        evidence[0]['claim']['obligations'][0]['face'] = 1
                    elif target == 'failure' and journal is None:
                        evidence.append({})

        for target, case in [('body', 'offered-undrawn'), ('replace', 'offered-undrawn'),
                             ('evidence', 'evidence-only'), ('failure', 'null-journal')]:
            with self.subTest(target=target):
                self.reject(Mutator, f'{case}.*inputs mutated')

    def test_aliased_input_and_results(self):
        class Alias(Forwarder):
            def project(self, journal, evidence):
                result = super().project(journal, evidence)
                if evidence:
                    result['read_model']['claims'][-1]['obligations'] = evidence[0]['claim']['obligations']
                return result

        class Shared(Forwarder):
            def project(self, journal, evidence):
                result = super().project(journal, evidence)
                result['conservation'] = self.rows = getattr(self, 'rows', result['conservation'])
                return result

        class Retroactive(Forwarder):
            def project(self, journal, evidence):
                if hasattr(self, 'previous'):
                    self.previous['conservation'][0]['matched'] = False
                self.previous = super().project(journal, evidence)
                return self.previous

        self.reject(Alias, 'evidence-only.*shares')
        self.reject(Shared, 'empty.*shares')
        self.reject(Retroactive, 'earlier inputs or result mutated')

    def test_stale_or_accumulated_book(self):
        class Cached(Forwarder):
            def project(self, journal, evidence):
                if not hasattr(self, 'first'):
                    self.first = super().project(journal, evidence)
                return copy.deepcopy(self.first)

        class Accumulating(Forwarder):
            def __init__(self):
                super().__init__()
                self.entries = []

            def project(self, journal, evidence):
                result = super().project(journal, evidence)
                self.entries.extend(result['entries'])
                return dict(result, entries=copy.deepcopy(self.entries))

        for factory in (Cached, Accumulating):
            self.reject(factory, 'evidence-only.*entry count')

    def test_bad_lines_and_totals_on_both_charts(self):
        class Broken(Forwarder):
            def project(self, journal, evidence):
                result = super().project(journal, evidence)
                if result['accounts']:
                    if field == 'total':
                        result['accounts'][0]['debit_total'] += 1
                    else:
                        result['entries'][0]['lines'][0][field] = value
                return result

        for profile, factory in FACTORIES.items():
            for field, value, check in [('amount', -1, 'amount'), ('amount', True, 'amount'),
                                        ('amount', 1.5, 'amount'), ('amount', 1, 'unbalanced entry'),
                                        ('side', 'other', 'side'), ('total', None, 'account')]:
                with self.subTest(profile=profile, field=field, value=value):
                    self.reject(lambda: Broken(factory), f'evidence-only.*{check}', profile)

    def test_balanced_but_false_principal_with_true_flags(self):
        class Misstated(Forwarder):
            def project(self, journal, evidence):
                result = super().project(journal, evidence)
                if journal and journal[-1]['op'] == 'repay':
                    if 'read_model' in result:
                        first, second = result['read_model']['advances']
                        # Preserve each equation and the book totals while moving one unit.
                        first['outstanding'] += 1
                        first['repaid'] -= 1
                        second['outstanding'] -= 1
                        second['repaid'] += 1
                    else:
                        # Move the repayment to B in both entries and subledger.
                        # All global account balances and the memo totals still tie.
                        result['entries'][-1]['dimensions'].update(advance_id='B', claim_id=None)
                        for row in result['subledger']:
                            key = 'credit_total' if row['code'] == '1100' else 'debit_total'
                            row[key] = 15000 if row['advance_id'] == 'B' else 0
                return result

        for profile, factory in FACTORIES.items():
            self.reject(lambda: Misstated(factory), 'partial-repayment.*principal', profile)

    def test_coa_subledger_group_dimensions_and_exact_values(self):
        class Drift(Forwarder):
            def project(self, journal, evidence):
                result = super().project(journal, evidence)
                if result['entries']:
                    change(result)
                return result

        for check, change in [
            ('memo_balances', lambda b: b['memo_balances'].update({'9150': 1})),
            ('subledger', lambda b: b['subledger'][0].update(debit_total=1)),
            ('balance_groups', lambda b: b['balance_groups'][0].update(credit=1)),
            ('dimensions', lambda b: b['entries'][0]['dimensions'].update(terms_version='OTHER')),
            ('chart_status', lambda b: b['chart_status'][0].update(status='OTHER')),
            ('conservation', lambda b: b['conservation'][0].update(matched=1)),
            ('sim_day', lambda b: b.update(sim_day=False)),
        ]:
            with self.subTest(check=check):
                self.reject(lambda: Drift(CoaCandidateProjection), f'evidence-only.*{check}', V2)

    def test_rejection_type_code_and_recovery(self):
        class Derived(ProjectionError):
            pass

        class Fault(Forwarder):
            def project(self, journal, evidence):
                if getattr(self, 'poison', False) and journal:
                    raise RuntimeError('poisoned')
                try:
                    return super().project(journal, evidence)
                except ProjectionError:
                    if behavior == 'accept':
                        return {}
                    if behavior == 'wrong-code':
                        raise ProjectionError('OTHER')
                    if behavior == 'subclass':
                        raise Derived()
                    self.poison = True
                    raise

        for behavior, message in [('accept', 'expected ProjectionError'), ('wrong-code', 'ProjectionError.code'),
                                  ('subclass', 'unexpected Derived'), ('poison', 'poisoned')]:
            with self.subTest(behavior=behavior):
                self.reject(Fault, f'null-journal.*{message}')


class CorpusAndCommandTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'vectors.json'
        self.raw = DEFAULT_CORPUS.read_bytes()

    def cli(self, *args, code=0):
        result = subprocess.run([sys.executable, '-I', str(CHECKER), *args], cwd=self.path.parent,
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertNotIn('Traceback', result.stderr)
        return result.stdout if code == 0 else result.stderr

    def test_isolated_cli_and_byte_identical_copy(self):
        self.path.write_bytes(self.raw)
        result = self.cli('--check')
        self.assertEqual(self.cli('--check', '--file', self.path), result)
        self.assertEqual(self.path.read_bytes(), self.raw)
        self.assertEqual(len(result.splitlines()), 2)
        for line, profile in zip(result.splitlines(), FACTORIES):
            for label in (profile, 'LOCAL_PORT_CONFORMANCE', 'SIMULATED', 'READ_ONLY_FIXTURE',
                          'semantic_conformance=false', 'adoption=NOT_BOUND'):
                self.assertIn(label, line)
            self.assertNotIn('SEMANTIC_CONFORMANCE', line)

    def test_structural_checks_precede_integrity_and_no_write_mode(self):
        args = ('--check', '--file', self.path)
        self.cli(*args, code=1)
        self.assertFalse(self.path.exists())
        self.cli(code=2)
        self.cli('--write', code=2)
        self.path.write_bytes(b'{"inner":{"x":true,"x":true}}')
        self.assertIn('duplicate JSON key', self.cli(*args, code=1))
        self.path.write_bytes(self.raw + b' ')
        self.assertIn('byte drift', self.cli(*args, code=1))
        data = json.loads(self.raw)
        data['cases'] = data['cases'][:1]
        data['cases'][0]['id'] = 'alternate'
        self.path.write_text(json.dumps(data))
        self.assertEqual(run_projection_vectors(Forwarder, profile=V1, corpus_path=self.path)['cases'], 1)
        self.assertIn('byte drift', self.cli(*args, code=1))

    def test_invalid_bytes_and_numbers(self):
        for raw in (b'\xff', b'{', b' ' * (MAX_BYTES + 1), b'NaN', b'Infinity', b'1e999', b'[' * 1500):
            self.path.write_bytes(raw)
            with self.assertRaises(ValueError):
                load_projection_vectors(self.path)

    def test_bad_schema_labels_profiles_bounds_and_facts(self):
        for change in [
            lambda d, c: d.update(semantic_conformance=0),
            lambda d, c: d.update(adoption='ADOPTED'),
            lambda d, c: d.update(format='OTHER'),
            lambda d, c: d.update(cases=[]),
            lambda d, c: c.append(dict(c[-1], id='overflow')),
            lambda d, c: c[1].update(id=c[0]['id']),
            lambda d, c: c[0].update(id=' '),
            lambda d, c: c[0].update(expected_error=c[-1]['expected_error']),
            lambda d, c: c[0].pop('expected'),
            lambda d, c: c[0]['expected'].pop(V2),
            lambda d, c: c[0]['expected'][V1].pop('accounts'),
            lambda d, c: c[0]['expected'][V2].update(chart_status={}),
            lambda d, c: c[-1]['expected_error'].update({V2: 'OTHER'}),
            lambda d, c: c[2]['journal'][0].update(extra=True),
            lambda d, c: c[2].update(journal=c[2]['journal'] * 33),
            lambda d, c: c[1].update(evidence=c[1]['evidence'] * 3),
            lambda d, c: c[2]['principal']['A'].update(outstanding=False),
            lambda d, c: c[4]['principal']['A'].update(outstanding=45001),
        ]:
            with self.subTest(line=change.__code__.co_firstlineno):
                data = json.loads(self.raw)
                change(data, data['cases'])
                self.path.write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    load_projection_vectors(self.path)

    def test_documentation_scope(self):
        def doc(name):
            return (ROOT / 'docs' / name).read_text(encoding='utf-8')

        handbook = doc('OPERATOR_HANDBOOK_KO.md').split('<!-- handbook-section:projection-port-vectors -->')[1]
        for section in (handbook.split('<!-- /handbook-section -->')[0],
                        doc('SEAMS.md').split('### ProjectionPort replacement gate')[1]):
            for needle in ('project(journal, evidence)', 'run_projection_vectors(factory', 'factory()', V1, V2,
                           'PROJECTION_INVARIANT', 'LOCAL_PORT_CONFORMANCE', 'NOT_BOUND'):
                self.assertIn(needle, section)
        validation = doc('VALIDATION.md').split('## projection-port-vectors\n')[1].split('\n## ')[0]
        for needle in ('LOCAL_PORT_CONFORMANCE', 'not SEMANTIC_CONFORMANCE', 'completes no upstream node'):
            self.assertIn(needle, validation)
        self.assertIn('SEAMS.md#projectionport-replacement-gate', doc('INTEGRATION.md'))
